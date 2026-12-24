import Foundation

/// One thing to ask of the Hatch, by the control's exact name, as its web server takes it.
struct Command: Equatable, Sendable {
    let path: String

    private init(_ control: String, _ name: String, _ action: String, _ values: [(String, String)] = []) {
        let query = values.map { "\($0)=\(Self.encode($1))" }.joined(separator: "&")
        path = "/\(control)/\(Self.encode(name))/\(action)" + (query.isEmpty ? "" : "?\(query)")
    }

    /// By the name that the Hatch gives with every report: "select/Bedtime Sound".
    init?(nameID: String, _ action: String, _ values: [(String, String)] = []) {
        let parts = nameID.split(separator: "/", maxSplits: 1)
        guard parts.count == 2 else { return nil }
        self.init(String(parts[0]), String(parts[1]), action, values)
    }

    static let lightOn = Command("light", "Light", "turn_on")
    static let lightOff = Command("light", "Light", "turn_off")
    static let soundOff = sound("Off")
    /// Stops whatever plays, online music and playlists too. Older firmware has no such button.
    static let stop = Command("button", "Stop Sound", "press")
    /// Bedtime as it is set under Schedule. Older firmware has no such button.
    static let startBedtime = Command("button", "Start Bedtime", "press")

    static func sound(_ name: String) -> Command { Command("select", "Sound", "set", [("option", name)]) }
    static func volume(_ percent: Int) -> Command { Command("number", "Volume", "set", [("value", "\(percent)")]) }
    static func display(_ name: String) -> Command { Command("select", "Display", "set", [("option", name)]) }
    static func clock(_ on: Bool) -> Command { Command("switch", "Clock Display", on ? "turn_on" : "turn_off") }

    static func light(_ light: HatchScene.Light) -> Command {
        light.isOn ? Command("light", "Light", "turn_on", light.values) : lightOff
    }

    private static func encode(_ text: String) -> String {
        let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        return text.addingPercentEncoding(withAllowedCharacters: plain) ?? text
    }
}

/// A scene, in the form in which the Hatch's web page stores its own (`captureCurrentState` in hatch-config.js); the ones
/// from this app's first version, which showed that page, are read as they are. What is missing is left alone.
struct HatchScene: Codable, Hashable, Sendable {
    struct Light: Codable, Hashable, Sendable {
        var on: Bool
        var brightness: Double?     // percent
        var white: Bool?
        var r: Double?
        var g: Double?
        var b: Double?
        var effect: String?
    }

    /// A playlist of either kind, online or of the Hatch's own sounds. It stands in the place of `sound`; `name` is for reading.
    struct List: Codable, Hashable, Sendable {
        var id: String
        var name: String?
    }

    var name: String
    var volume: Double?
    var sound: String?
    var display: String?
    var clockDisplay: Bool?
    var light: Light?
    var list: List?
    var fade: Double?               // seconds; 3 when it does not say

    /// The same commands in the same order as the page's `applyScene`, for Siri. The screens start scenes with
    /// `Device.start`, which also shows what is going to happen.
    var commands: [Command] {
        var steps: [Command] = []
        if let sound, sound != "Off", let volume { steps.append(.volume(Int(volume.rounded()))) }
        if let light { steps.append(.light(light)) }
        if let sound { steps.append(.sound(sound)) }
        if let display { steps.append(.display(display)) }
        if let clockDisplay { steps.append(.clock(clockDisplay)) }
        return steps
    }
}

extension HatchScene {
    /// Never red or orange: these run at night. Bedtime is what the schedule does at bedtime; for firmware without the
    /// button "Start Bedtime" it stands here. What a scene does not name, it leaves alone: Night Light must not stop the
    /// white noise.
    static let builtIn = [
        bedtime,
        HatchScene(name: "Night Light", light: Light(on: true, brightness: 5, white: true, effect: "None")),
        HatchScene(name: "All Off", sound: "Off", light: Light(on: false)),
        HatchScene(name: "Nap", volume: 20, sound: "Rain", clockDisplay: false,
                   light: Light(on: true, brightness: 8, r: 180, g: 130, b: 255, effect: "None")),
        HatchScene(name: "Wake Up", sound: "Off", display: "Clock", clockDisplay: true,
                   light: Light(on: true, brightness: 60, white: true, effect: "None"), fade: 10),
    ]

    static let bedtime = HatchScene(name: "Bedtime", volume: 25, sound: "White Noise", clockDisplay: false,
                                    light: Light(on: true, brightness: 15, r: 255, g: 77, b: 140, effect: "None"))

    static func isBuiltIn(_ name: String) -> Bool { builtIn.contains { $0.name == name } }

    /// Something is going to play, so there is a volume to it.
    var plays: Bool { list != nil || (sound ?? "Off") != "Off" }

    /// nil leaves the sound as it is, "Off" stops it.
    mutating func use(sound new: String?) {
        list = nil
        sound = new
        if new == nil { volume = nil } else if new != "Off", volume == nil { volume = Self.usualVolume }
    }

    mutating func use(list new: List) {
        list = new
        sound = nil
        if volume == nil { volume = Self.usualVolume }
    }

    private static let usualVolume: Double = 25

    /// "Water at 25%, light 15%, clock dark"
    var summary: String {
        var parts: [String] = []
        let at = volume.map { " at \(Int($0.rounded()))%" } ?? ""
        if let list {
            parts.append((list.name ?? "a playlist") + at)
        } else if let sound {
            parts.append(sound == "Off" ? "sound off" : sound + at)
        }
        if let light { parts.append(light.isOn ? "light \(light.percent)%" : "light off") }
        if sound == nil, list == nil { parts.append("sound stays as it is") }
        if light == nil { parts.append("light stays as it is") }
        if let clockDisplay { parts.append(clockDisplay ? "clock on" : "clock dark") }
        return parts.joined(separator: ", ").asSentence
    }
}

extension String {
    /// With a capital letter at the beginning; the rest stays as it is.
    var asSentence: String { prefix(1).uppercased() + String(dropFirst()) }
}

/// What is missing in a stored light is the usual: pink, at 30 percent.
extension HatchScene.Light {
    var isOn: Bool { on }
    var isWhite: Bool { white == true }
    var percent: Int { min(100, max(1, Int((brightness ?? 30).rounded()))) }
    var colour: RGB { isWhite ? .warmWhite : RGB(r: r ?? 255, g: g ?? 77, b: b ?? 140) }

    init(_ light: LampLight) {
        self.init(on: light.isOn, brightness: Double(light.percent), white: light.isWhite,
                  r: light.colour.r, g: light.colour.g, b: light.colour.b, effect: light.effect)
    }

    mutating func use(_ preset: LightPreset) {
        white = preset.isWhite
        guard !preset.isWhite else { return }
        r = preset.colour.r
        g = preset.colour.g
        b = preset.colour.b
    }

    /// For the command that turns it on. White or a colour, never both.
    var values: [(String, String)] {
        var values = [("brightness", String(max(1, Int((Double(percent) * 2.55).rounded()))))]
        if isWhite {
            values.append(("white_value", "255"))
        } else {
            for (name, part) in [("r", colour.r), ("g", colour.g), ("b", colour.b)] { values.append((name, String(Int(part.rounded())))) }
        }
        values.append(("effect", effect ?? "None"))
        return values
    }

    var patch: Patch {
        isOn ? Patch(isOn: true, level: Double(percent) / 100, colour: colour, isWhite: isWhite, effect: effect ?? "None") : .on(false)
    }

    // The schedule's lights as the Hatch keeps them (hatch_evening.h): "15 ff4d8c", "30 white", "off 15 ff4d8c".

    init?(kept text: String) {
        var parts = text.split(separator: " ").map(String.init)
        let isOff = parts.first == "off"
        if isOff { parts.removeFirst() }
        guard parts.count == 2, let percent = Int(parts[0]) else { return nil }
        self.init(on: !isOff, brightness: Double(min(100, max(1, percent))))
        if parts[1].lowercased() == "white" {
            white = true
        } else {
            guard let colour = RGB(hex: parts[1]) else { return nil }
            white = false
            r = colour.r
            g = colour.g
            b = colour.b
        }
    }

    var kept: String { "\(isOn ? "" : "off ")\(percent) \(isWhite ? "white" : colour.hex)" }
}

/// What this phone keeps for a Hatch: scenes, favorites, sounds played last. In the form of the web page's `localStorage`,
/// because the app's first version kept a copy of that: the owner's scenes come along from there.
struct KeptOnPhone: Codable, Equatable, Sendable {
    var items: [String: String] = [:]

    var scenes: [HatchScene] {
        get { read([HatchScene].self, "unhatched_scenes") ?? [] }
        set { write(newValue, "unhatched_scenes") }
    }

    /// The one that was played last comes first.
    var recentSounds: [String] {
        get { read([String].self, "unhatched_recents") ?? [] }
        set { write(newValue, "unhatched_recents") }
    }

    var favourites: [String] {
        get { read([String].self, "unhatched_favs") ?? [] }
        set { write(newValue, "unhatched_favs") }
    }

    var lastSound: String? { recentSounds.first }

    /// The playlist that was on last, unless a single sound has played since.
    var lastList: HatchScene.List? {
        get { read(HatchScene.List.self, "unhatched_last_list") }
        set { if let newValue { write(newValue, "unhatched_last_list") } else { items["unhatched_last_list"] = nil } }
    }

    /// Where this phone looks for sound packs, besides our own collection.
    var packLinks: [String] {
        get { read([String].self, "unhatched_pack_links") ?? [] }
        set { write(newValue, "unhatched_pack_links") }
    }

    mutating func remember(_ sound: String) {
        recentSounds = Array(([sound] + recentSounds.filter { $0 != sound }).prefix(8))
    }

    /// The owner's own version of a scene. It takes the place of the built-in one.
    func scene(named name: String) -> HatchScene? { scenes.first { $0.name == name } }

    private func read<T: Decodable>(_ type: T.Type, _ key: String) -> T? {
        items[key].flatMap { try? JSONDecoder().decode(type, from: Data($0.utf8)) }
    }

    private mutating func write<T: Encodable>(_ value: T, _ key: String) {
        if let data = try? JSONEncoder().encode(value) { items[key] = String(decoding: data, as: UTF8.self) }
    }
}
