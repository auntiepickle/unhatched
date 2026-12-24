import SwiftUI

/// Its name, its version, updates, Wi-Fi.
struct HatchScreen: View {
    let device: Device
    @Environment(\.openURL) private var openURL
    /// The update that was asked for here, until it is known what became of it.
    @State private var run: UpdateRun? = nil
    @State private var result = ""

    private var state: HatchState { device.state }
    private var isInstalling: Bool { run != nil || state[ID.update]?.state == "INSTALLING" }

    var body: some View {
        List {
            facts
            if !device.isDemo { software }
            if state.has(ID.restart), !isInstalling { restarting }
            if !device.isDemo { page }
        }
        .task(id: run?.since) { await follow() }
    }

    private var facts: some View {
        Section {
            if !device.name.isEmpty { FactRow(name: "Name", value: device.name) }
            if !state.version.isEmpty { FactRow(name: "Version", value: state.version) }
            if state.has(ID.signal) { FactRow(name: "Wi-Fi", value: state.signalWord) }
            FactRow(name: "Address", value: device.isDemo ? "Only in this iPhone" : device.client.address.text)
        }
        .asRows()
    }

    // MARK: - Updates

    private var software: some View {
        Section {
            if !result.isEmpty { Text(result).foregroundStyle(Color.bright) }
            if isInstalling {
                Text("Installing. The light breathes blue and the clock counts up. Keep the Hatch plugged in. This page comes back by itself.")
                    .foregroundStyle(Color.bright)
            } else if state.hasUpdate {
                offer
            } else {
                Text(state.updateWords).foregroundStyle(Color.bright)
            }
        } header: {
            Text("Updates").textCase(nil)
        } footer: {
            if state.hasUpdate, !isInstalling {
                Text("It takes a minute or two. The light breathes blue and the clock lights up. Best when nobody is asleep next to it.")
            }
        }
        .asRows()
    }

    @ViewBuilder
    private var offer: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("Version \(state.value(ID.update)) is ready").foregroundStyle(Color.bright)
            if let summary = state[ID.update]?.summary, !summary.isEmpty { Text(summary).asFootnote() }
        }
        if let reason = hurdle(at: device.minute) {
            Text(reason.words(wakeTime: state.minutes(ID.wakeTime))).foregroundStyle(Color.dim)
        } else {
            TwiceButton { install() } label: { isAsking in
                Text(isAsking ? "Tap again to install" : "Install it now")
            }
        }
    }

    private func hurdle(at now: Date) -> UpdateHurdle? {
        state.updateHurdle(at: DayTime.minutes(of: now), zone: device.zoneQuestion)
    }

    /// Looks once more: bedtime can have come, or a sound, since the button was drawn.
    private func install() {
        guard !isInstalling, state.hasUpdate, hurdle(at: device.now) == nil else { return }
        result = ""
        let new = UpdateRun(version: state.value(ID.update), since: device.now)
        let sent = device.send(ID.update, "install")
        run = new
        Task {
            let isSent = await sent.value
            if !isSent, run?.since == new.since { run = nil }
        }
    }

    private func follow() async {
        while !Task.isCancelled {
            guard var watched = run else { return }
            let outcome = watched.look(installed: state.version, state: state[ID.update]?.state ?? "", isCurrent: device.isCurrent, at: device.now)
            if let words = outcome.words(version: watched.version, installed: state.version) {
                result = words
                run = nil
                device.speak(words)
                return
            }
            if watched != run { run = watched }
            try? await Task.sleep(for: .seconds(1))
        }
    }

    // MARK: - Restart, and its page

    private var restarting: some View {
        Section {
            TwiceButton { restart() } label: { isAsking in
                ActionLabel(isAsking ? "Tap again to restart" : "Restart the Hatch", "arrow.clockwise")
            }
        } footer: {
            Text("The sound stops, and the Hatch is away for half a minute. A story or an online playlist doesn't come back by itself.")
        }
        .asRows()
    }

    private func restart() {
        let sent = device.send(ID.restart, "press")
        Task {
            if await sent.value { device.say("The Hatch restarts now. It comes back by itself in about half a minute.") }
        }
    }

    private var page: some View {
        Section {
            Button { openURL(device.client.address.url("/")) } label: {
                HStack {
                    Text("Name and password").foregroundStyle(Color.bright)
                    Spacer()
                    Image(systemName: "arrow.up.right").foregroundStyle(Color.dim).accessibilityHidden(true)
                }
                .contentShape(Rectangle())
            }
            .accessibilityHint("Opens the Hatch's own page in Safari")
            .accessibilityIdentifier("hatch-page")
        } footer: {
            Points(verbatim: ["You set, change or remove them on the Hatch's own page, which opens in Safari: Settings, then Password.",
                              "After that this app asks for the new ones."], isSmall: true)
        }
        .asRows()
    }
}

/// Something to read, with its name.
struct FactRow: View {
    let name: String
    let value: String

    var body: some View {
        LabeledContent {
            Text(value).foregroundStyle(Color.dim)
        } label: {
            Text(name).foregroundStyle(Color.bright)
        }
    }
}

// MARK: - The rules

/// Why an update has to wait: it makes light, stops the sound, and the Hatch is away for some minutes.
enum UpdateHurdle: Equatable, Sendable {
    case elsewhere          // this phone's time is not the Hatch's: it cannot tell whether it is night there
    case night
    case playing

    func words(wakeTime: Int?) -> String {
        switch self {
        case .elsewhere:
            return "This iPhone is in another time zone than the Hatch, so it can't tell whether somebody sleeps there. You can install it when both have the same time zone."
        case .night:
            let until = wakeTime.map { " You can install it after wake-up time, \(DayTime.text($0))." } ?? " You can install it in the morning."
            return "Not at bedtime and not at night: the light and the clock come on." + until
        case .playing:
            return "Something is playing. Stop it first, then you can install the update."
        }
    }
}

extension HatchState {
    /// The Hatch starts bedtime only at its exact minute, so it must not be away then: an update begins ten minutes before
    /// that at the latest.
    static let updateLead = 10

    /// Never between bedtime and wake-up time, whether or not the schedule runs, and not while something plays. nil: it may be
    /// installed now.
    func updateHurdle(at minute: Int, zone: ZoneQuestion) -> UpdateHurdle? {
        if zone == .other { return .elsewhere }
        if isNight(at: minute) || isNight(at: (minute + Self.updateLead) % 1440) { return .night }
        let knowsNight = minutes(ID.bedtime) != nil && minutes(ID.wakeTime) != nil
        if !knowsNight, isDark { return .night }
        if nowPlaying != nil || isFading { return .playing }
        return nil
    }

    /// The version that runs on the Hatch.
    var version: String {
        let own = value(ID.version)
        return own.isEmpty ? (self[ID.update]?.installed ?? "") : own
    }

    /// When there is no update to install.
    var updateWords: String {
        guard let update = self[ID.update] else { return "Updates for this Hatch come from the person who installed its software." }
        if update.state == "NO UPDATE" { return "No newer version. The Hatch looks once a day." }
        return "No answer about updates yet. The Hatch looks once a day. To look again now, restart it."
    }

    var signalWord: String {
        guard let signal = number(ID.signal), signal.isFinite else { return "Not measured yet" }
        if signal > -60 { return "Strong" }
        if signal > -72 { return "Good" }
        return signal > -80 ? "Weak" : "Very weak"
    }
}

/// An update that was asked for on this phone. The Hatch has no word for "failed", so what became of it is read from what it
/// reports: the version that was asked for, or the same offer again.
struct UpdateRun: Equatable, Sendable {
    enum Outcome: Equatable, Sendable {
        case underWay, done, failed, away

        /// nil: there is nothing to say yet.
        func words(version: String, installed: String) -> String? {
            switch self {
            case .underWay:
                return nil
            case .done:
                return "Updated to version \(version). Keep the Hatch plugged in for two more minutes, or it may go back to the old version."
            case .failed:
                return "The update didn't go through. The Hatch still runs version \(installed). Try again."
            case .away:
                return "The Hatch hasn't come back yet. Give it two more minutes. If it stays away, unplug it, count to ten and plug it in again."
            }
        }
    }

    let version: String
    let since: Date
    private var hasBegun = false
    private var offeredAt: Date?

    /// The download takes about half a minute, the restart less than one.
    static let patience: TimeInterval = 300

    init(version: String, since: Date) {
        self.version = version
        self.since = since
    }

    /// Once a second. `isCurrent`: the Hatch reports, so `installed` and `state` are true.
    mutating func look(installed: String, state: String, isCurrent: Bool, at now: Date) -> Outcome {
        if isCurrent, installed == version { return .done }
        if isCurrent, state == "INSTALLING" { hasBegun = true }
        if isCurrent, hasBegun, state == "UPDATE AVAILABLE" {
            // After the restart the version may be reported a moment later than this.
            let first = offeredAt ?? now
            offeredAt = first
            if now.timeIntervalSince(first) >= 3 { return .failed }
        } else {
            offeredAt = nil
        }
        if now.timeIntervalSince(since) > Self.patience { return isCurrent ? .failed : .away }
        return .underWay
    }
}
