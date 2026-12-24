import AppIntents
import Foundation

// What Siri, the Shortcuts app and the Action button can do. No app extension: iOS starts the app itself in the
// background for it, so these use the same Keychain and the same permission for the home network. They act on the Hatch
// that is chosen in the app, and say so honestly when it did not answer.

struct TurnLightOn: AppIntent {
    static let title: LocalizedStringResource = "Turn the Light On"
    static let description = IntentDescription("Turns the Hatch's light on, as it was before.")

    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await CurrentHatch().run([.lightOn])
        return .result(dialog: "The light is on.")
    }
}

struct TurnLightOff: AppIntent {
    static let title: LocalizedStringResource = "Turn the Light Off"
    static let description = IntentDescription("Turns the Hatch's light off.")

    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await CurrentHatch().run([.lightOff])
        return .result(dialog: "The light is off.")
    }
}

struct PlaySound: AppIntent {
    static let title: LocalizedStringResource = "Play a Sound"
    static let description = IntentDescription("Plays a sound on the Hatch until you stop it.")

    @Parameter(title: "Sound", default: .last)
    var sound: SoundChoice

    static var parameterSummary: some ParameterSummary {
        Summary("Play \(\.$sound)")
    }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let hatch = try CurrentHatch()
        // With nothing played yet: the sound that the app's play button starts then.
        let name = sound == .last ? hatch.kept?.lastSound ?? "Water" : sound.rawValue
        try await hatch.play(name)
        return .result(dialog: "Playing \(name).")
    }
}

struct StopSound: AppIntent {
    static let title: LocalizedStringResource = "Stop the Sound"
    static let description = IntentDescription("Stops whatever plays on the Hatch.")

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let hatch = try CurrentHatch()
        do { try await hatch.run([.stop]) } catch HatchError.refused { try await hatch.run([.soundOff]) }
        return .result(dialog: "The sound is off.")
    }
}

struct StartBedtime: AppIntent {
    static let title: LocalizedStringResource = "Start Bedtime"
    static let description = IntentDescription("Starts bedtime as it is set under Schedule: its light, its volume, its sound or playlist, and the clock goes dark. If you have saved your own Bedtime scene in the app, it starts that one.")

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let hatch = try CurrentHatch()
        if let own = hatch.kept?.scene(named: "Bedtime") {
            try await hatch.run(own.commands)
            if own.list != nil { return .result(dialog: "Bedtime has started, without the playlist. Start the playlist in the app.") }
        } else {
            do { try await hatch.run([.startBedtime]) } catch HatchError.refused { try await hatch.run(HatchScene.bedtime.commands) }
        }
        return .result(dialog: "Bedtime has started.")
    }
}

/// A short list. The raw values are the names of the Hatch's own sound list.
enum SoundChoice: String, AppEnum {
    case last = "last"
    case whiteNoise = "White Noise"
    case brownNoise = "Brown Noise"
    case rain = "Rain"
    case ocean = "Ocean"
    case water = "Water"
    case wind = "Wind"
    case crickets = "Crickets"
    case heartbeat = "Heartbeat"
    case fan = "Fan"
    case brahms = "Brahms"
    case twinkle = "Twinkle"

    static let typeDisplayRepresentation: TypeDisplayRepresentation = "Sound"
    static let caseDisplayRepresentations: [SoundChoice: DisplayRepresentation] = [
        .last: "The Last Sound",
        .whiteNoise: "White Noise",
        .brownNoise: "Brown Noise",
        .rain: "Rain",
        .ocean: "Ocean",
        .water: "Water",
        .wind: "Wind",
        .crickets: "Crickets",
        .heartbeat: "Heartbeat",
        .fan: "Fan",
        .brahms: "Brahms",
        .twinkle: "Twinkle",
    ]
}

struct HatchShortcuts: AppShortcutsProvider {
    static let shortcutTileColor: ShortcutTileColor = .pink

    @AppShortcutsBuilder
    static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: TurnLightOn(),
            phrases: ["Turn on the \(.applicationName) light", "Turn the \(.applicationName) light on", "Turn on the light on \(.applicationName)"],
            shortTitle: "Light On",
            systemImageName: "lightbulb.fill"
        )
        AppShortcut(
            intent: TurnLightOff(),
            phrases: ["Turn off the \(.applicationName) light", "Turn the \(.applicationName) light off", "Turn off the light on \(.applicationName)"],
            shortTitle: "Light Off",
            systemImageName: "lightbulb.slash"
        )
        AppShortcut(
            intent: PlaySound(),
            phrases: ["Play \(\.$sound) on \(.applicationName)", "Play a sound on \(.applicationName)", "Start the \(.applicationName) sound"],
            shortTitle: "Play a Sound",
            systemImageName: "speaker.wave.2.fill"
        )
        AppShortcut(
            intent: StopSound(),
            phrases: ["Stop the \(.applicationName) sound", "Stop the sound on \(.applicationName)", "Turn off the \(.applicationName) sound"],
            shortTitle: "Stop the Sound",
            systemImageName: "stop.fill"
        )
        AppShortcut(
            intent: StartBedtime(),
            phrases: ["Start bedtime on \(.applicationName)", "Start \(.applicationName) bedtime", "It's bedtime, \(.applicationName)"],
            shortTitle: "Start Bedtime",
            systemImageName: "moon.stars.fill"
        )
    }
}

/// The Hatch that is chosen in the app, with what the app keeps for it.
private struct CurrentHatch {
    let kept: KeptOnPhone?
    private let client: HatchClient

    init() throws {
        let store = HatchStore()
        guard let hatch = store.current, !hatch.isDemo else { throw HatchError.notSetUp }
        kept = store.kept(for: hatch.id)
        client = HatchClient(address: hatch.address, login: Keychain.login(for: hatch.id))
    }

    func run(_ commands: [Command]) async throws { try await client.run(commands) }

    /// As in the app: at night, with the clock dark, a sound does not start louder than the bedtime volume. When the volume
    /// does not arrive, the sound does not start either.
    func play(_ sound: String) async throws {
        let state = await reports()
        var commands: [Command] = []
        if let volume = state.quieterVolume(at: DayTime.minutes(of: .now)) { commands.append(.volume(Int(volume.rounded()))) }
        commands.append(.sound(SoundKind.nearest(to: sound, in: state.sounds)))
        try await run(commands)
    }

    /// What the Hatch says as soon as somebody listens. Older firmware has not all of it, so it is not waited for long.
    private func reports() async -> HatchState {
        let needed = [ID.clock, ID.sound, ID.nowPlaying, ID.volume, ID.bedtimeVolume, ID.bedtime, ID.wakeTime]
        let signals = client.events()
        let listening = Task { () -> HatchState in
            var state = HatchState()
            for await signal in signals {
                if case .ended = signal { return state }
                guard case .events(let events) = signal else { continue }
                for event in events where event.name == "state" { _ = state.take(event.data) }
                if needed.allSatisfy({ state.has($0) }) { return state }
            }
            return state
        }
        let limit = Task {
            try? await Task.sleep(for: .seconds(3))
            listening.cancel()
        }
        let state = await listening.value
        limit.cancel()
        return state
    }
}

/// What Siri says when it did not work.
extension HatchError: CustomLocalizedStringResourceConvertible {
    var localizedStringResource: LocalizedStringResource {
        switch self {
        case .notSetUp: "Open Unhatched first, so that it can find your Hatch."
        case .unreachable: "The Hatch did not answer. Is it plugged in, and is this iPhone on your home Wi-Fi?"
        case .loginNeeded: "The Hatch wants its password. Open Unhatched and log in."
        case .notAHatch: "Something else answered in place of the Hatch. Open Unhatched, and it will look for it."
        case .refused: "The Hatch answered, but it did not do that."
        }
    }
}
