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

struct SoundGroup: Hashable, Identifiable, Sendable {
    let name: String
    let sounds: [String]

    var id: String { name }

    static let all = [
        SoundGroup(name: "Basics", sounds: ["Water", "White Noise", "Ocean", "Rain", "Wind", "Crickets", "Heartbeat", "Dryer", "Birds",
            "Brahms", "Twinkle", "Rock-a-bye"]),
        SoundGroup(name: "Noise", sounds: ["White Noise", "Brown Noise", "Brown Noise 2", "Pink Noise", "Pink Noise 2",
            "Pink Noise 2 (2021)", "Soft White Noise", "White Noise (2019)"]),
        SoundGroup(name: "Nature", sounds: ["Beach", "Beach Ambience", "Calm Ocean", "Calm Sea", "Campfire", "Campfire Lake 2",
            "Cascading Waterfalls", "Crashing Ocean Waves", "Forest Ambience", "Forest Lake", "Forest Lake (2022)", "Forest Rain",
            "Forest Song", "Forest Waterfall", "Frozen Rain", "Lazy River", "Mid Distance Waves", "Mighty River", "Morning River",
            "Mountain Alps", "Mountain Stream", "Mountain Waterfall", "Raging Sea", "River Creek", "Sea Waves", "Sea Wind",
            "Small Waterfall", "Sunny Beach", "Swamp", "Water Seawaves", "Wide River", "Wild River"]),
        SoundGroup(name: "Rain", sounds: ["Heavy Rain", "Light Rain", "Rain Canvas", "Rain Car", "Rain Lake", "Rain Leaves",
            "Rain On Metal Roof", "Rain Roof", "Rainstorm", "Spring Rain", "Steady Rain", "Tropical Rain", "Urban Rain"]),
        SoundGroup(name: "Wind and storms", sounds: ["Arctic Wind", "Blizzard", "Isolated Thunder", "Sand Storm", "Snowstorm",
            "Thunderstorm", "Thunderstorm Wind", "Wind City Park", "Wind Tent"]),
        SoundGroup(name: "Birds and night", sounds: ["Birds Chirping", "Birds City Park", "Cartoon Bird", "Morning Birds", "Owl",
            "Sparrows Tweeting", "Summer Night", "Summer Night 2", "Village Birds", "Warm Winter Night", "Woodland Birds",
            "Night Tranquility"]),
        SoundGroup(name: "Fans and machines", sounds: ["AC Fan", "Airplane", "Airplane Cabin", "Crowd", "Dishwasher", "Fan",
            "Fan Noise", "Hair Dryer", "Hair Dryer 2", "Highway", "Industrial Vacuum Cleaner", "Inside Train", "Loud Fan Noise",
            "Shower", "Vacuum", "Vacuum Cleaner", "Washer", "Water Sprinkler"]),
        SoundGroup(name: "Music and bells", sounds: ["Bamboo Wind Chimes", "Bells", "Big Singing Bowl", "Big Singing Bowl (2020)",
            "Chinese Bell", "Chimes A", "Chimes B", "Forged Singing Bowl", "Large Bamboo Wind Chimes", "Low Singing Bowl",
            "Medium Singing Bowl", "Old Clock Chimes", "Quiet Singing Bowl", "Thin Singing Bowl", "Tibetan Bells",
            "Tibetan Singing Bowl", "Wind Chimes", "Wooden Wind Chimes", "Zen Alarm"]),
        SoundGroup(name: "Meditation", sounds: ["Breathe With Light Exhale", "Breathe With Light Inhale", "Breathe With Light Pause",
            "Breathing With Light Count", "Breathing With Light No Count", "Eternal Space", "Ethnic Atmosphere",
            "Meditation Background", "Meditative Flute"]),
        SoundGroup(name: "Alarms", sounds: ["Alarm Beep", "Alarm Ring", "Alarm Signal"]),
        SoundGroup(name: "Heartbeats", sounds: ["Heartbeat 75", "Heartbeat 90", "Heartbeat 105", "Heartbeat Blood Pumping",
            "Mom Heartbeat"]),
        SoundGroup(name: "Fireplace", sounds: ["Fireplace", "Fireplace (2020)"]),
    ]

    /// Offered over the lamp until the family has favorites of its own.
    static let usual = ["Water", "White Noise", "Rain", "Ocean", "Heartbeat", "Brown Noise"]

    /// The groups with only the sounds that this Hatch has, and what none of them names at the end.
    static func offered(_ options: [String]) -> [SoundGroup] {
        let known = Set(options)
        var groups = all.map { SoundGroup(name: $0.name, sounds: $0.sounds.filter(known.contains)) }
        let named = Set(all.flatMap(\.sounds))
        groups.append(SoundGroup(name: "More", sounds: options.filter { $0 != "Off" && !named.contains($0) }))
        return groups.filter { !$0.sounds.isEmpty }
    }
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
