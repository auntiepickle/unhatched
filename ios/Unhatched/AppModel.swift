import Foundation
import Observation

/// What the app knows and does; the views only show it.
@MainActor
@Observable
final class AppModel {
    static let shared = AppModel()

    /// What stands between the owner and the page of the current Hatch.
    enum Link: Equatable {
        case connecting         // asked, no answer yet
        case shown              // nothing: the page is on the screen
        case unreachable        // no answer; the app keeps asking by itself
        case loginNeeded        // it wants a name and a password
    }

    enum Sheet: String, Identifiable {
        case login, settings, addHatch
        var id: String { rawValue }
    }

    enum Attempt: Equatable {
        case done, wrongLogin, noAnswer, notAHatch
    }

    private(set) var hatches: [Hatch] = []
    private(set) var current: Hatch?
    private(set) var link = Link.connecting
    /// The Hatch has refused the login that was kept: the sheet says so.
    private(set) var loginWasRefused = false
    private(set) var hasLogin = false
    /// False for the first moment, until the app has read what it knows.
    private(set) var isStarted = false
    var sheet: Sheet?

    let finder = Finder()
    let page = Page()

    @ObservationIgnored private let store = HatchStore()
    @ObservationIgnored private var login: Login? { didSet { hasLogin = login != nil } }
    @ObservationIgnored private var asking: Task<Void, Never>?      // keeps asking until the Hatch answers
    @ObservationIgnored private var patience: Task<Void, Never>?    // gives the page time to do something by itself
    @ObservationIgnored private var leftAt: Date?

    private init() {
        page.onEvent = { [weak self] event in self?.pageSays(event) }
    }

    func start() async {
        guard !isStarted else { return }
        if TestArguments.reset {
            store.hatches.forEach { store.keep(nil, for: $0.id) }
            store.hatches = []
            store.currentID = nil
            await Page.eraseStorage()
        }
        if store.hatches.isEmpty { Keychain.removeAll() }
        if let address = TestArguments.host {
            let hatch = Hatch(name: "Hatch", address: address)
            store.hatches = [hatch]
            if let login = TestArguments.login { Keychain.save(login, for: hatch.id) }
        }
        hatches = store.hatches
        isStarted = true
        if let hatch = store.current { choose(hatch) }
    }

    // MARK: - Which Hatch

    func choose(_ hatch: Hatch) {
        page.close()
        current = hatch
        store.currentID = hatch.id
        login = Keychain.login(for: hatch.id)
        loginWasRefused = false
        link = .connecting
        connect()
    }

    /// One that was found on the network. It has said who it is, so it is taken as it is.
    func add(_ found: FoundHatch) {
        if var known = hatches.first(where: { $0.mac != nil && $0.mac == found.mac }) ?? hatches.first(where: { $0.address == found.address }) {
            known.address = found.address
            known.mac = found.mac
            update(known)
            sheet = nil
            choose(known)
        } else {
            add(Hatch(name: found.name, address: found.address, mac: found.mac))
        }
    }

    /// One whose address was typed: it is taken when a Hatch answers there.
    func add(_ address: HatchAddress) async -> Attempt {
        if let known = hatches.first(where: { $0.address == address }) {
            sheet = nil
            choose(known)
            return .done
        }
        let answer = await ask(address, login: nil)
        guard answer == .done || answer == .wrongLogin else { return answer }
        // The network may know it too: then it is found again by its hardware address when this one changes.
        let announced = finder.found.first { $0.address == address }
        add(Hatch(name: announced?.name ?? address.text, address: address, mac: announced?.mac))
        return .done
    }

    private func add(_ hatch: Hatch) {
        hatches.append(hatch)
        store.hatches = hatches
        sheet = nil
        choose(hatch)
    }

    func forget(_ hatch: Hatch) {
        Keychain.remove(for: hatch.id)
        store.keep(nil, for: hatch.id)
        hatches.removeAll { $0.id == hatch.id }
        store.hatches = hatches
        Task { await Page.eraseStorage(of: hatch.address) }
        guard hatch.id == current?.id else { return }
        sheet = nil
        if let next = hatches.first {
            choose(next)
        } else {
            rest()
            page.close()
            current = nil
            store.currentID = nil
            login = nil
        }
    }

    private func update(_ hatch: Hatch) {
        guard let at = hatches.firstIndex(where: { $0.id == hatch.id }), hatches[at] != hatch else { return }
        hatches[at] = hatch
        store.hatches = hatches
        if current?.id == hatch.id { current = hatch }
    }

    // MARK: - Login

    func logIn(user: String, password: String) async -> Attempt {
        guard let hatch = current else { return .noAnswer }
        let new = Login(user: user, password: password)
        let answer = await ask(hatch.address, login: new)
        guard answer == .done, hatch.id == current?.id else { return answer }
        Keychain.save(new, for: hatch.id)
        login = new             // also when the Keychain would not take it: then the app asks again next time
        loginWasRefused = false
        sheet = nil
        connect()
        return .done
    }

    func signOut() {
        guard let hatch = current else { return }
        Keychain.remove(for: hatch.id)
        sheet = nil
        // WebKit may hold on to the old login until the app is closed. The page is not opened with it: the app asks the
        // Hatch itself first, without a login, and opens the page only when that is enough.
        choose(hatch)
    }

    private func askForLogin(wasRefused: Bool) {
        rest()
        page.close()            // or it would try again every few seconds, and the app would ask every time
        stopFinding()
        loginWasRefused = wasRefused
        link = .loginNeeded
        Task {                  // a sheet that is still on its way down would swallow this one
            try? await Task.sleep(for: .milliseconds(600))
            if link == .loginNeeded, sheet == nil { sheet = .login }
        }
    }

    // MARK: - Reaching the Hatch

    /// Asks the Hatch until it answers, then shows its page. A Hatch that has moved to another address is found again.
    func connect() {
        rest()
        guard current != nil else { return }
        asking = Task { await keepAsking() }
    }

    private func keepAsking() async {
        var misses = 0
        while !Task.isCancelled, let hatch = current {
            let answer = await ask(hatch.address, login: login)
            if Task.isCancelled { return }
            switch answer {
            case .done:
                return arrived(at: hatch)
            case .wrongLogin:
                return askForLogin(wasRefused: login != nil)
            case .noAnswer, .notAHatch:         // away, or its address now belongs to something else
                misses += 1
                // One miss is nothing, for a phone whose Wi-Fi is only just waking up.
                if misses > 1 { link = .unreachable }
                finder.start()
                if await hasMoved(hatch) { continue }
                try? await Task.sleep(for: .seconds(misses > 1 ? 3 : 1))
            }
        }
    }

    /// The network knows this Hatch at another address, and it answers there.
    private func hasMoved(_ hatch: Hatch) async -> Bool {
        guard let found = finder.find(hatch), found.address != hatch.address else { return false }
        let answer = await ask(found.address, login: login)
        guard !Task.isCancelled, answer == .done || answer == .wrongLogin else { return false }
        var moved = hatch
        moved.address = found.address
        update(moved)
        return true
    }

    /// Not while the owner looks for one more Hatch.
    private func stopFinding() {
        if sheet != .addHatch { finder.stop() }
    }

    private func arrived(at hatch: Hatch) {
        stopFinding()
        // A page that worked and has gone deaf is loaded again. For one that has never heard anything that is no help:
        // it stays, with its own message.
        if page.address == hatch.address, page.isHearing || !page.hasHeard {
            link = .shown
            if !page.isHearing { waitForPage() }
        } else {
            page.open(hatch.address, login: login, kept: store.kept(for: hatch.id))
        }
    }

    /// The page may have lost the Hatch. Does the Hatch answer the app?
    private func lookAgain(andReload reload: Bool) {
        asking?.cancel()
        asking = Task {
            guard let hatch = current else { return }
            let answer = await ask(hatch.address, login: login)
            if Task.isCancelled { return }
            if answer == .done {
                if reload { arrived(at: hatch) } else if !page.isHearing { waitForPage() }
            } else {
                if answer != .wrongLogin { link = .unreachable }
                connect()
            }
        }
    }

    private func ask(_ address: HatchAddress, login: Login?) async -> Attempt {
        do {
            try await HatchClient(address: address, login: login).check()
            return .done
        } catch HatchError.loginNeeded {
            return .wrongLogin
        } catch HatchError.notAHatch {
            return .notAHatch
        } catch {
            return .noAnswer
        }
    }

    // MARK: - The page

    private func pageSays(_ event: Page.Event) {
        guard var hatch = current else { return }
        switch event {
        case .heard:
            rest()
            stopFinding()
            link = .shown
        case .ready:
            // Any firmware's page draws itself half a second after it is loaded, and hears the Hatch soon after.
            guard !page.isHearing else { return }
            leaveAlone(for: .seconds(2)) { model in
                model.link = .shown
                model.waitForPage()
            }
        case .lost:
            // The page comes back to this every 3 seconds, so only the first time counts.
            if link == .shown, patience == nil { waitForPage() }
        case .failed:
            link = .connecting
            leaveAlone(for: .seconds(1)) { $0.connect() }
        case .loginRefused:
            askForLogin(wasRefused: login != nil)
        case .openSettings:
            sheet = .settings
        case .name(let name):
            hatch.name = name
            update(hatch)
        case .kept(let kept):
            store.keep(kept, for: hatch.id)
        }
    }

    /// The page connects again by itself and says so. A restart of the Hatch is over in about this time; an update takes
    /// longer, and the page tells about that better than the app can.
    private func waitForPage() {
        leaveAlone(for: page.isUpdating ? .seconds(300) : .seconds(12)) { $0.lookAgain(andReload: true) }
    }

    private func leaveAlone(for time: Duration, then act: @escaping @MainActor (AppModel) -> Void) {
        patience?.cancel()
        patience = Task {
            try? await Task.sleep(for: time)
            if Task.isCancelled { return }
            patience = nil
            act(self)
        }
    }

    private func rest() {
        asking?.cancel()
        asking = nil
        patience?.cancel()
        patience = nil
    }

    // MARK: - To the background and back

    func left() {
        leftAt = .now
        rest()
    }

    func cameBack() {
        if finder.isRefused || leftAt != nil { finder.restart() }       // the answer in Settings may be another one now
        guard let away = leftAt else { return }
        leftAt = nil
        guard current != nil, link != .loginNeeded else { return }
        guard link == .shown else { return connect() }
        // The page checks its connection and mends it. If the phone is not at home any more, the app finds out first.
        page.wake()
        if Date.now.timeIntervalSince(away) > 10 { lookAgain(andReload: false) }
    }
}
