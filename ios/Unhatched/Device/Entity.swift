import Foundation

/// A colour as the Hatch counts it: 0 to 255 for each part.
struct RGB: Codable, Hashable, Sendable {
    var r: Double
    var g: Double
    var b: Double

    /// What the lamp looks like with its white light, which comes without a colour.
    static let warmWhite = RGB(r: 255, g: 236, b: 210)

    init(r: Double, g: Double, b: Double) {
        self.r = r
        self.g = g
        self.b = b
    }

    /// "ff4d8c"
    init?(hex: String) {
        guard hex.count == 6, let number = Int(hex, radix: 16) else { return nil }
        self.init(r: Double(number >> 16), g: Double(number >> 8 & 255), b: Double(number & 255))
    }

    var hex: String {
        [r, g, b].map { part in
            let text = String(Int(min(255, max(0, part)).rounded()), radix: 16)
            return text.count < 2 ? "0" + text : text
        }.joined()
    }

    /// The Hatch reports a colour with its brightest part at full, so two colours are compared that way.
    func looksLike(_ other: RGB) -> Bool {
        let one = atFull, two = other.atFull
        return abs(one.r - two.r) < 8 && abs(one.g - two.g) < 8 && abs(one.b - two.b) < 8
    }

    private var atFull: RGB {
        let most = max(r, g, b, 1)
        return RGB(r: r * 255 / most, g: g * 255 / most, b: b * 255 / most)
    }
}

struct LampLight: Equatable, Sendable {
    var isOn = false
    var level = 0.0             // 0 to 1
    var colour = RGB.warmWhite
    var isWhite = false
    var effect = "None"

    /// As a slider shows it: a light that is on is never at 0.
    var percent: Int { max(1, Int((level * 100).rounded())) }
}

/// One control of the Hatch, as it was last reported. The first report is complete, later ones carry only what changed.
struct Entity: Equatable, Sendable {
    let id: String                          // "select-sound"
    private(set) var nameID = ""            // "select/Sound", as its commands want it
    private(set) var value = ""
    private(set) var state = ""
    private(set) var options: [String] = []
    private(set) var limits: ClosedRange<Double>?
    private(set) var light: LampLight?
    /// Only of the update: the version that is installed, and what is new in the other one. `value` is that one's number.
    private(set) var installed = ""
    private(set) var summary = ""

    init?(_ report: [String: Any]) {
        guard let id = report["id"] as? String, !id.isEmpty else { return nil }
        self.id = id
        if id.hasPrefix("light-") { light = LampLight() }
        merge(report)
    }

    mutating func merge(_ report: [String: Any]) {
        if let name = report["name_id"] as? String { nameID = name }
        if let new = Self.text(report["value"]) { value = new }
        if let new = Self.text(report["state"]) { state = new }
        // "option" is a select's list, "effects" a light's.
        if let list = (report["option"] ?? report["effects"]) as? [String] { options = list }
        if let least = Self.number(report["min_value"]), let most = Self.number(report["max_value"]), least <= most {
            limits = least...most
        }
        if let version = report["current_version"] as? String { installed = version }
        if let text = report["summary"] as? String { summary = text }
        if light != nil { mergeLight(report) }
    }

    private mutating func mergeLight(_ report: [String: Any]) {
        guard var light else { return }
        light.isOn = state == "ON"
        if let level = Self.number(report["brightness"]) { light.level = min(1, max(0, level / 255)) }
        if let mode = report["color_mode"] as? String { light.isWhite = mode == "white" }
        if let effect = report["effect"] as? String { light.effect = effect }
        if light.isWhite {
            light.colour = .warmWhite
        } else if let colour = report["color"] as? [String: Any], let r = Self.number(colour["r"]),
                  let g = Self.number(colour["g"]), let b = Self.number(colour["b"]) {
            light.colour = RGB(r: r, g: g, b: b)
        }
        self.light = light
    }

    /// The same control, as it will be when the Hatch has done what was asked of it.
    func with(_ patch: Patch) -> Entity {
        var new = self
        if let value = patch.value { new.value = value }
        if let isOn = patch.isOn {
            new.state = isOn ? "ON" : "OFF"
            new.light?.isOn = isOn
        }
        if let level = patch.level { new.light?.level = level }
        if let isWhite = patch.isWhite { new.light?.isWhite = isWhite }
        if let colour = patch.colour { new.light?.colour = colour }
        if let effect = patch.effect { new.light?.effect = effect }
        return new
    }

    private static func text(_ given: Any?) -> String? {
        if let text = given as? String { return text }
        return (given as? NSNumber)?.stringValue
    }

    /// Limits come as text, a brightness as a number. "nan" is what a sensor says that knows nothing.
    private static func number(_ given: Any?) -> Double? {
        let number = (given as? NSNumber)?.doubleValue ?? (given as? String).flatMap(Double.init)
        return number.flatMap { $0.isFinite ? $0 : nil }
    }
}

/// What a command is going to change in one control.
struct Patch: Equatable, Sendable {
    var value: String?
    var isOn: Bool?
    var level: Double?
    var colour: RGB?
    var isWhite: Bool?
    var effect: String?

    static func value(_ value: String) -> Patch { Patch(value: value) }
    static func on(_ isOn: Bool) -> Patch { Patch(isOn: isOn) }
}

/// The controls this app uses, by the id the Hatch gives them.
enum ID {
    static let light = "light-light"
    static let sound = "select-sound"
    static let volume = "number-volume"
    static let nowPlaying = "text_sensor-now_playing"
    static let stopSound = "button-stop_sound"

    static let clock = "switch-clock_display"
    static let clockBrightness = "number-clock_brightness"
    static let face = "select-display"
    static let expression = "select-face"
    static let faceText = "text-display_text"
    static let faceArt = "text-display_art"
    static let message = "text-display_message"
    static let tickerSpeed = "number-ticker_speed"

    static let softness = "number-reactive_smoothing"
    static let depth = "number-reactive_depth"
    static let beatOften = "number-beat_sensitivity"
    static let beatLong = "number-beat_decay"

    static let schedule = "switch-schedule"
    static let bedtime = "time-bedtime"
    static let wakeTime = "time-wake_time"
    static let bedtimeLight = "text-bedtime_light"
    static let wakeLight = "text-wake_light"
    static let morningLight = "switch-morning_light"
    static let bedtimeSound = "select-bedtime_sound"
    static let bedtimeVolume = "number-bedtime_volume"
    static let startBedtime = "button-start_bedtime"
    static let storyLight = "switch-story_light"
    static let storyLightDepth = "number-story_light_depth"

    static let timer = "number-sleep_timer"
    static let timerLight = "switch-sleep_timer_light"
    static let zone = "text-time_zone"

    static let ringAtNight = "switch-ring_at_night"

    static let receiver = "text_sensor-spotify_connect"
    static let cardCopy = "button-card_sync"
    static let cardCopyStatus = "text_sensor-card_sync_status"

    static let update = "update-firmware"
    static let version = "text_sensor-firmware_version"
    static let restart = "button-restart"
    static let signal = "sensor-wifi_signal"
}
