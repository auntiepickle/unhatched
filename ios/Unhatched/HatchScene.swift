import Foundation

/// One thing to ask of the Hatch, by the control's exact name, as its web server takes it.
struct Command: Equatable, Sendable {
    let path: String

    private init(_ control: String, _ name: String, _ action: String, _ values: [(String, String)] = []) {
        let query = values.map { "\($0)=\(Self.encode($1))" }.joined(separator: "&")
        path = "/\(control)/\(Self.encode(name))/\(action)" + (query.isEmpty ? "" : "?\(query)")
    }

    static let lightOn = Command("light", "Light", "turn_on")
    static let lightOff = Command("light", "Light", "turn_off")
    static let soundOff = sound("Off")
    /// Stops whatever plays, Spotify and playlists too. Older firmware has no such button.
    static let stop = Command("button", "Stop Sound", "press")
    /// Bedtime as it is set under Schedule. Older firmware has no such button.
    static let startBedtime = Command("button", "Start Bedtime", "press")

    static func sound(_ name: String) -> Command { Command("select", "Sound", "set", [("option", name)]) }
    static func volume(_ percent: Int) -> Command { Command("number", "Volume", "set", [("value", "\(percent)")]) }
    static func display(_ name: String) -> Command { Command("select", "Display", "set", [("option", name)]) }
    static func clock(_ on: Bool) -> Command { Command("switch", "Clock Display", on ? "turn_on" : "turn_off") }

    static func light(_ light: HatchScene.Light) -> Command {
        guard light.on else { return lightOff }
        func whole(_ number: Double?) -> String { String(Int((number ?? 255).rounded())) }
        var values = [("brightness", String(max(1, Int(((light.brightness ?? 100) * 2.55).rounded()))))]
        if light.white == true {
            values.append(("white_value", "255"))
        } else {
            values += [("r", whole(light.r)), ("g", whole(light.g)), ("b", whole(light.b))]
        }
        values.append(("effect", light.effect ?? "None"))
        return Command("light", "Light", "turn_on", values)
    }

    private static func encode(_ text: String) -> String {
        let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        return text.addingPercentEncoding(withAllowedCharacters: plain) ?? text
    }
}

/// A scene as the page stores it (`captureCurrentState` in hatch-config.js). What is missing is left alone.
struct HatchScene: Codable, Equatable, Sendable {
    struct Light: Codable, Equatable, Sendable {
        var on: Bool
        var brightness: Double?     // percent
        var white: Bool?
        var r: Double?
        var g: Double?
        var b: Double?
        var effect: String?
    }

    /// A Spotify playlist. Only the page can start it.
    struct List: Codable, Equatable, Sendable { var id: String }

    var name: String
    var volume: Double?
    var sound: String?
    var display: String?
    var clockDisplay: Bool?
    var light: Light?
    var list: List?

    /// Bedtime for firmware without the button "Start Bedtime": pink, dim, white noise, the clock dark.
    static let bedtime = HatchScene(name: "Bedtime", volume: 25, sound: "White Noise", clockDisplay: false,
                                    light: Light(on: true, brightness: 15, r: 255, g: 77, b: 140, effect: "None"))

    /// The same commands in the same order as the page's `applyScene`.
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

/// A copy of what the page has put into its `localStorage`. The page's own storage belongs to one address; with the copy
/// the scenes come along when the Hatch gets another one, and Siri can use the owner's scenes and last sound.
struct KeptByPage: Codable, Equatable, Sendable {
    var origin: String
    var items: [String: String]

    /// The sound the page's play button would start.
    var lastSound: String? { decode([String].self, "unhatched_recents")?.first }

    /// The owner's own version of a scene. It takes the place of the one the page brings.
    func scene(named name: String) -> HatchScene? {
        decode([HatchScene].self, "unhatched_scenes")?.first { $0.name == name }
    }

    private func decode<T: Decodable>(_ type: T.Type, _ key: String) -> T? {
        items[key].flatMap { try? JSONDecoder().decode(type, from: Data($0.utf8)) }
    }
}
