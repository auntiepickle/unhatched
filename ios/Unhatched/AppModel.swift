import Foundation
import Observation

/// The quick controls beside the lamp.
enum Panel: String, CaseIterable, Identifiable, Sendable {
    case light, sound, clock, scenes

    var id: String { rawValue }
    var title: String { rawValue.asSentence }

    /// Each of them has a filled version, for the one that is open.
    var symbol: String {
        switch self {
        case .light: "lightbulb"
        case .sound: "speaker.wave.2"
        case .clock: "clock"
        case .scenes: "moon.stars"
        }
    }
}

/// What the app knows and does; the views only show it.
@MainActor
@Observable
final class AppModel {
    static let shared = AppModel()

    /// What stands between the owner and the current Hatch.
    enum Link: Equatable {
        case connecting         // asked, no answer yet
        case shown              // nothing: its lamp is on the screen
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
    /// The quick controls that are open. nil: the lamp alone.
    private(set) var panel: Panel?
    /// The one that "Controls" brings back.
    private(set) var lastPanel = Panel.light
    private(set) var isUnfolded = false
    /// Counts the taps on tools, also on the same one again: the page goes there each time.
    private(set) var jumps = 0
    /// The panel goes away when nobody has touched the phone for a while. (App settings: "Full screen after 20 seconds".)
    var restsByItself: Bool = UserDefaults.standard.object(forKey: "restsByItself") as? Bool ?? true {
        didSet { UserDefaults.standard.set(restsByItself, forKey: "restsByItself") }
    }
    /// Stop was tapped a moment ago, so the button does not become Play yet.
    private(set) var isStopping = false
    /// The screens that lie over the home, the one in front last.
    var screens: [Screen] = []
    /// The current Hatch was added a moment ago: if it has no time zone, that is the last thing to ask for.
    private(set) var isNew = false
    /// The Hatch on the screen.
    private(set) var device: Device?
    /// Its playlists; there as long as `device` is.
    private(set) var shelf: Shelf?
    private(set) var packs: Packs?

    let finder = Finder()
    @ObservationIgnored let lamp = Lamp()

    @ObservationIgnored private let store = HatchStore()
    @ObservationIgnored private let network = HomeNetwork()
    @ObservationIgnored private var login: Login? { didSet { hasLogin = login != nil } }
    @ObservationIgnored private var asking: Task<Void, Never>?      // keeps asking until the Hatch answers
    @ObservationIgnored private var patience: Task<Void, Never>?    // gives the connection time to mend itself
    @ObservationIgnored private var stopping: Task<Void, Never>?
    @ObservationIgnored private var leftAt: Date?
    @ObservationIgnored private var hasOpenedForTest = false

    private init() {}

    func start() async {
        guard !isStarted else { return }
        if TestArguments.reset {
            UserDefaults.standard.removeObject(forKey: Safety.key)
            store.hatches.forEach { store.keep(nil, for: $0.id) }
            store.hatches = []
            store.currentID = nil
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
        dropDevice()
        current = hatch
        store.currentID = hatch.id
        login = Keychain.login(for: hatch.id)
        loginWasRefused = false
        isNew = false
        link = .connecting
        connect()
    }

    /// One that was found on the network. It has said who it is, so it is taken as it is.
    func add(_ found: FoundHatch) {
        if var known = hatches.first(where: { $0.mac != nil && $0.mac == found.mac }) ?? hatches.first(where: { $0.address == found.address })
            ?? hatches.first(where: { $0.mac == nil && finder.find($0) == found }) {
            known = known.moved(to: found.address)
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
        for demo in hatches where demo.isDemo { store.keep(nil, for: demo.id) }     // over as soon as there is a real one
        hatches.removeAll { $0.isDemo }
        hatches.append(hatch)
        store.hatches = hatches
        sheet = nil
        choose(hatch)
        isNew = true
    }

    /// A look around without a Hatch.
    func startDemo() { add(.demo) }

    /// The time zone is set, or it can wait: the notice over the lamp stays until it is.
    func finishSetup() { isNew = false }

    func forget(_ hatch: Hatch) {
        Keychain.remove(for: hatch.id)
        store.keep(nil, for: hatch.id)
        hatches.removeAll { $0.id == hatch.id }
        store.hatches = hatches
        guard hatch.id == current?.id else { return }
        sheet = nil
        if let next = hatches.first {
            choose(next)
        } else {
            rest()
            dropDevice()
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
        choose(hatch)
    }

    private func askForLogin(wasRefused: Bool) {
        rest()
        dropDevice()            // or it would try again every few seconds, and the app would ask every time
        stopFinding()
        loginWasRefused = wasRefused
        link = .loginNeeded
        Task {                  // a sheet that is still on its way down would swallow this one
            try? await Task.sleep(for: .milliseconds(600))
            if link == .loginNeeded, sheet == nil { sheet = .login }
        }
    }

    // MARK: - Reaching the Hatch

    /// Asks the Hatch until it answers, then listens to it. A Hatch that has moved to another address is found again.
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

    /// It answers at another address: at the one that the network announces, or at the one that was right before.
    private func hasMoved(_ hatch: Hatch) async -> Bool {
        let found = finder.find(hatch)
        for address in [found?.address, hatch.other].compactMap({ $0 }) where address != hatch.address {
            let answer = await ask(address, login: login)
            if Task.isCancelled { return false }
            guard answer == .done || answer == .wrongLogin else { continue }
            var moved = hatch.moved(to: address)
            if let found, found.address == address { moved.mac = found.mac }
            update(moved)
            return true
        }
        return false
    }

    /// The owner says where it is, over a VPN for example. The address it had before is kept, too.
    func reach(at address: HatchAddress) async -> Attempt {
        guard let hatch = current else { return .noAnswer }
        let answer = await ask(address, login: login)
        guard answer == .done || answer == .wrongLogin else { return answer }
        update(hatch.moved(to: address))
        connect()
        return .done
    }

    /// Not while the owner looks for one more Hatch.
    private func stopFinding() {
        if sheet != .addHatch { finder.stop() }
    }

    private func arrived(at hatch: Hatch) {
        stopFinding()
        let client = HatchClient(address: hatch.address, login: login)
        if device?.client != client {
            dropDevice()
            let demo = hatch.isDemo ? DemoHatch() : nil
            let new = Device(client: client, transport: demo, kept: store.kept(for: hatch.id) ?? KeptOnPhone())
            new.onEvent = { [weak self] event in self?.deviceSays(event) }
            device = new
            shelf = Shelf(device: new, way: demo)
            packs = Packs(device: new, way: demo)
        }
        device?.start()             // its first reports change `link`
        waitForDevice()
    }

    private func dropDevice() {
        device?.onEvent = { _ in }
        device?.stop()
        device = nil
        shelf = nil
        packs = nil
        toLamp()
    }

    // MARK: - What is open

    /// The open iPhone Duo has room for both: the lamp on one half, all tools on the other. "Full screen" still puts them away.
    func unfolded(_ isOpen: Bool) {
        if isUnfolded != isOpen { isUnfolded = isOpen }
        if isOpen, panel == nil { panel = lastPanel }
    }

    /// The same tool again puts it away. Where all tools are open the page goes to this one.
    func open(_ new: Panel) {
        panel = new == panel && !isUnfolded ? nil : new
        jumps += 1
        lastPanel = new
    }

    func open(_ screen: Screen) {
        if screens.last != screen { screens.append(screen) }
    }

    /// "Full screen": from anywhere back to the lamp alone.
    func toLamp() {
        screens = []
        panel = nil
    }

    // MARK: - Stop

    /// The button stays Stop until two seconds after the last tap: a second tap must not start the sound again.
    func stopSound() {
        guard let device else { return }
        device.once("play") { if device.state.nowPlaying != nil || shelf?.isStarting == true { device.stopSound() } }
        isStopping = true
        stopping?.cancel()
        stopping = Task {
            try? await Task.sleep(for: .seconds(2))
            if !Task.isCancelled { isStopping = false }
        }
    }

    /// The tests' way in, for pictures of a screen that nobody can tap (`simctl`).
    private func openForTest() {
        guard !hasOpenedForTest, let name = TestArguments.open else { return }
        hasOpenedForTest = true
        Task {
            try? await Task.sleep(for: .seconds(1))         // the home has to be there first: it says where the lamp has room
            switch name {
            case "settings": open(Screen.settings)
            case "packs": open(Screen.packs)
            default: if let panel = Panel(rawValue: name) { open(panel) }
            }
        }
    }

    /// The reports have stopped for longer than the connection needs to mend itself. Does the Hatch answer at all?
    private func lookAgain() {
        asking?.cancel()
        asking = Task {
            guard let hatch = current else { return }
            let answer = await ask(hatch.address, login: login)
            if Task.isCancelled { return }
            if answer == .done {
                arrived(at: hatch)
            } else {
                if answer != .wrongLogin { link = .unreachable }
                connect()
            }
        }
    }

    private func ask(_ address: HatchAddress, login: Login?) async -> Attempt {
        if address == .demo { return .done }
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

    // MARK: - The Hatch on the screen

    private func deviceSays(_ event: Device.Event) {
        guard var hatch = current else { return }
        switch event {
        case .known:
            rest()
            stopFinding()
            link = .shown
            shelf?.refresh()
            if let packs { Task { await packs.refresh() } }
            openForTest()
        case .lost:
            // It comes back to this every few seconds, so only the first time counts.
            if link == .shown, patience == nil { waitForDevice() }
        case .loginRefused:
            askForLogin(wasRefused: login != nil)
        case .name(let name):
            hatch.name = name
            update(hatch)
        case .kept(let kept):
            store.keep(kept, for: hatch.id)
        }
    }

    /// It connects again by itself. A restart of the Hatch is over in about this time. Away from Wi-Fi it is more likely that the
    /// way to it is missing, and that is worth saying sooner.
    private func waitForDevice() {
        leaveAlone(for: network.isAway ? .seconds(4) : .seconds(12)) { $0.lookAgain() }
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
        device?.stop()
    }

    func cameBack() {
        if finder.isRefused || leftAt != nil { finder.restart() }       // the answer in Settings may be another one now
        guard leftAt != nil else { return }
        leftAt = nil
        guard current != nil, link != .loginNeeded else { return }
        guard link == .shown, let device else { return connect() }
        // What is shown stays, marked as old, until it is reported again. If the phone is not at home any more, that is
        // found out as at any other time.
        device.start()
        waitForDevice()
    }
}
