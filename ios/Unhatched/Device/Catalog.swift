import Foundation

// What the Hatch offers, in the words and the order of its web page (hatch-config.js).

struct LightPreset: Hashable, Identifiable, Sendable {
    let name: String
    let colour: RGB
    var isWhite = false

    var id: String { name }

    /// Never red or orange: these are chosen next to a sleeping child.
    static let all = [
        LightPreset(name: "Warm White", colour: .warmWhite, isWhite: true),
        LightPreset(name: "Soft Pink", colour: RGB(r: 255, g: 120, b: 160)),
        LightPreset(name: "Lavender", colour: RGB(r: 180, g: 130, b: 255)),
        LightPreset(name: "Sky Blue", colour: RGB(r: 100, g: 180, b: 255)),
        LightPreset(name: "Seafoam", colour: RGB(r: 100, g: 220, b: 180)),
        LightPreset(name: "Bedtime Pink", colour: RGB(r: 255, g: 77, b: 140)),
        LightPreset(name: "Lilac", colour: RGB(r: 200, g: 160, b: 255)),
        LightPreset(name: "Mint", colour: RGB(r: 150, g: 255, b: 200)),
    ]

    /// The "you may get up" light belongs to the morning only.
    static let morning = all + [LightPreset(name: "Green", colour: RGB(r: 60, g: 255, b: 80))]

    /// The ones over the lamp.
    static let home = ["Bedtime Pink", "Lavender", "Sky Blue", "Seafoam", "Mint", "Warm White"].compactMap { name in
        all.first { $0.name == name }
    }

    func matches(_ colour: RGB, isWhite white: Bool) -> Bool {
        isWhite ? white : !white && self.colour.looksLike(colour)
    }
}

/// Sounds that belong together. The app has no list of its own: what the Hatch offers is sorted by the words in the names, so
/// the sounds of a pack find their place, too.
struct SoundGroup: Hashable, Identifiable, Sendable {
    let name: String
    let sounds: [String]

    var id: String { name }

    static let first = "Basics"
    static let alarms = "Alarms"

    private static let kinds: [(name: String, kinds: Set<SoundKind>)] = [
        ("Noise", [.noise]),
        ("Rain and storms", [.rain, .thunder]),
        ("Water", [.water, .ocean, .beach, .river, .waterfall]),
        ("Wind and snow", [.wind, .snow]),
        ("Forest and fire", [.forest, .mountain, .fire]),
        ("Birds and night", [.birds, .owl, .night]),
        ("Fans and machines", [.fan, .laundry, .hairdryer, .vacuum, .spray, .plane, .train, .road, .crowd]),
        ("Heartbeats", [.heart]),
        ("Music and bells", [.lullaby, .chimes, .bell, .bowl, .clock]),
        ("Breathing and meditation", [.breathing, .meditation, .space]),
    ]
    /// One of each comes first in the list, and over the lamp until the family has favorites of its own.
    private static let usualKinds: [SoundKind] = [.water, .noise, .rain, .ocean, .heart, .fan, .wind, .night, .birds, .lullaby]
    /// So few need no groups.
    private static let few = 16

    static func usual(_ options: [String]) -> [String] {
        var firsts: [SoundKind: String] = [:]
        for sound in options where sound != "Off" && !isAlarm(sound) {
            let kind = SoundKind(of: sound)
            if firsts[kind] == nil { firsts[kind] = sound }
        }
        return usualKinds.compactMap { firsts[$0] }
    }

    /// The groups that this Hatch has sounds for. A sound of the first one is in its own group as well.
    static func offered(_ options: [String]) -> [SoundGroup] {
        let sounds = options.filter { $0 != "Off" }
        guard sounds.count > few else { return sounds.isEmpty ? [] : [SoundGroup(name: first, sounds: sounds)] }
        var groups: [String: [String]] = [:]
        for sound in sounds {
            let kind = SoundKind(of: sound)
            let name = isAlarm(sound) ? alarms : kinds.first { $0.kinds.contains(kind) }?.name ?? "More"
            groups[name, default: []].append(sound)
        }
        let names = kinds.map(\.name) + [alarms, "More"]
        return [SoundGroup(name: first, sounds: usual(options))] + names.compactMap { name in groups[name].map { SoundGroup(name: name, sounds: $0) } }
    }

    static func isAlarm(_ sound: String) -> Bool { sound.localizedCaseInsensitiveContains("alarm") }
}

/// What the clock can show instead of the time.
struct FaceGroup: Identifiable, Sendable {
    let name: String
    let faces: [String]

    var id: String { name }

    static let all = [
        FaceGroup(name: "Time and words", faces: ["Clock", "Ticker", "Text"]),
        FaceGroup(name: "Quiet pictures", faces: ["Zzz", "Moon", "Twinkle", "Bunny", "Sunrise", "Rain", "Waves", "Fish", "Heartbeat"]),
        FaceGroup(name: "Lively pictures", faces: ["Talk", "Peekaboo", "Snake", "Pac-Man", "Fireworks", "Dance", "Equalizer", "Custom"]),
    ]

    /// Faces that show something one has to write, or that follow a voice: not offered over the lamp.
    static let needWords = ["Ticker", "Text", "Talk", "Custom"]

    static func label(_ face: String) -> String {
        switch face {
        case "Clock": "Time"
        case "Pac-Man": "Dot eater"
        case "Zzz": "Sleepy"
        case "Text": "Still text"
        case "Ticker": "Moving text"
        case "Talk": "Talking face"
        case "Equalizer": "Bouncing bars"
        case "Custom": "Your own"
        default: face
        }
    }
}

enum LightEffect {
    static let sound = "Audio Reactive"
    static let beat = "Beat"
    static let all = ["None", sound, beat]

    static func label(_ effect: String) -> String {
        switch effect {
        case "None": "Steady"
        case sound: "Moves with sound"
        case beat: "Pulses with music"
        default: effect
        }
    }
}
