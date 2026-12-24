import Foundation

// What the reports mean: is it night, what plays, which light is it. No clock and no network here; the time comes in.

/// What plays, whoever has started it.
struct NowPlaying: Equatable, Sendable {
    enum Kind: Equatable, Sendable { case sound, online, card, other }

    var kind: Kind
    var name: String

    /// The Hatch's own text: "loop|Water", "card|path|start|tag", "stream|playing", "idle"; any
    /// other first word is an online source's, with "Title - Artist".
    init?(report: String) {
        let parts = report.split(separator: "|", maxSplits: 1, omittingEmptySubsequences: false).map(String.init)
        guard parts.count == 2, !parts[0].isEmpty, parts[0] != "loop" else { return nil }
        switch parts[0] {
        case "card": self.init(kind: .card, name: Self.story(parts[1]))
        case "stream": self.init(kind: .other, name: "Music or a story")
        default: self.init(kind: .online, name: parts[1].isEmpty ? "Music" : parts[1])
        }
    }

    init(kind: Kind, name: String) {
        self.kind = kind
        self.name = name
    }

    /// "Title - Artist" in its two parts; anything else has only the first.
    var parts: (title: String, by: String) {
        guard kind == .online, let dash = name.range(of: " - ", options: .backwards) else { return (name, "") }
        return (String(name[..<dash.lowerBound]), String(name[dash.upperBound...]))
    }

    /// "RestMini_Sounds/FiveLittleMonkeys_20210218.mp3|0.0|" is "Five Little Monkeys".
    static func story(_ path: String) -> String {
        var name = String(path.prefix { $0 != "|" })
        name = name.split(separator: "/").last.map(String.init) ?? name
        if let dot = name.lastIndex(of: "."), dot != name.startIndex { name = String(name[..<dot]) }
        name = name.replacingOccurrences(of: "[_ ][0-9]{8}$", with: "", options: .regularExpression)
            .replacingOccurrences(of: "_", with: " ")
            .replacingOccurrences(of: "([a-z])([A-Z])", with: "$1 $2", options: .regularExpression)
        return name.asSentence
    }
}

enum ZoneQuestion: Equatable, Sendable {
    case none       // the Hatch has this phone's time zone, or cannot be given one
    case never      // nobody has given it one yet
    case other      // it was given another one
}

extension HatchState {
    func has(_ id: String) -> Bool { self[id] != nil }

    func value(_ id: String, or other: String = "") -> String { self[id]?.value ?? other }

    func number(_ id: String) -> Double? { self[id].flatMap { Double($0.value) } }

    func isOn(_ id: String) -> Bool { self[id]?.state == "ON" }

    /// What the Hatch allows, and never more than this app would offer.
    func limits(_ id: String, within widest: ClosedRange<Double> = 0...100) -> ClosedRange<Double> {
        guard let own = self[id]?.limits else { return widest }
        return own.clamped(to: widest)
    }

    // MARK: Light and sound

    var light: LampLight { self[ID.light]?.light ?? LampLight() }

    func isLit(as preset: LightPreset) -> Bool {
        light.isOn && preset.matches(light.colour, isWhite: light.isWhite)
    }

    /// The sound list wins over the text, which lags behind while a sound fades out.
    var nowPlaying: NowPlaying? {
        let sound = value(ID.sound)
        if !sound.isEmpty, sound != "Off" { return NowPlaying(kind: .sound, name: sound) }
        return NowPlaying(report: value(ID.nowPlaying))
    }

    var isFading: Bool { value(ID.sound) == "Off" && value(ID.nowPlaying).hasPrefix("loop|") }

    /// Firmware without the button "Stop Sound" can stop only its own sounds and the memory card's.
    func canStop(_ playing: NowPlaying) -> Bool {
        has(ID.stopSound) || playing.kind == .sound || playing.kind == .card
    }

    var sounds: [String] { self[ID.sound]?.options ?? [] }

    // MARK: Clock and night

    /// The clock is off: it is night or a nap, and somebody may be asleep beside it.
    var isDark: Bool { has(ID.clock) && !isOn(ID.clock) }

    /// "19:30:00" as minutes of the day.
    func minutes(_ id: String) -> Int? {
        let parts = value(id).split(separator: ":").compactMap { Int($0) }
        guard parts.count >= 2, (0..<24).contains(parts[0]), (0..<60).contains(parts[1]) else { return nil }
        return parts[0] * 60 + parts[1]
    }

    /// Between bedtime and wake-up time, whether or not the schedule runs.
    func isNight(at minute: Int) -> Bool {
        guard let bed = minutes(ID.bedtime), let up = minutes(ID.wakeTime) else { return false }
        return bed > up ? minute >= bed || minute < up : minute >= bed && minute < up
    }

    /// What starts from silence at night is not louder than the bedtime volume, whatever the afternoon was. The volume to
    /// set first, or nil.
    func quieterVolume(at minute: Int) -> Double? {
        guard isDark, isNight(at: minute), nowPlaying == nil, let most = number(ID.bedtimeVolume), let now = number(ID.volume),
              now > most else { return nil }
        return most
    }

    func zoneQuestion(phone rule: String) -> ZoneQuestion {
        guard let zone = self[ID.zone]?.value, zone != rule else { return .none }
        return zone.isEmpty ? .never : .other
    }

    // MARK: Timer and schedule

    var hasTimer: Bool { has(ID.timer) }
    var minutesLeft: Int { max(0, Int((number(ID.timer) ?? 0).rounded())) }
    var timerTakesLight: Bool { light.isOn && isOn(ID.timerLight) }

    var bedtimeLight: HatchScene.Light {
        HatchScene.Light(kept: value(ID.bedtimeLight)) ?? HatchScene.Light(on: true, brightness: 15, white: false, r: 255, g: 77, b: 140)
    }

    var wakeLight: HatchScene.Light {
        var light = HatchScene.Light(kept: value(ID.wakeLight)) ?? HatchScene.Light(on: true, brightness: 30, white: true)
        light.on = isOn(ID.morningLight)
        return light
    }

    var hasUpdate: Bool { self[ID.update]?.state == "UPDATE AVAILABLE" }

    // MARK: Scenes

    /// The built-in ones first, each in the version the family has saved.
    func scenes(with own: [HatchScene]) -> [HatchScene] {
        HatchScene.builtIn.map { scene in own.first { $0.name == scene.name } ?? asScheduled(scene) }
            + own.filter { !HatchScene.isBuiltIn($0.name) }
    }

    /// Bedtime takes the schedule's own light, sound and volume: one bedtime, not two.
    private func asScheduled(_ scene: HatchScene) -> HatchScene {
        guard scene.name == HatchScene.bedtime.name else { return scene }
        var bedtime = scene
        if has(ID.bedtimeLight) {
            bedtime.light = bedtimeLight
            bedtime.light?.effect = "None"
        }
        if has(ID.bedtimeSound) { bedtime.sound = value(ID.bedtimeSound) }
        if let volume = number(ID.bedtimeVolume) { bedtime.volume = volume }
        return bedtime
    }

    /// What the Hatch does now, as a scene. Music and stories cannot be started again by a scene, so the sound stays out.
    var asScene: HatchScene {
        let playing = nowPlaying
        var scene = HatchScene(name: "")
        if playing == nil { scene.sound = "Off" }
        if let playing, playing.kind == .sound {
            scene.sound = playing.name
            scene.volume = (number(ID.volume) ?? 40).rounded()
        }
        scene.light = HatchScene.Light(light)
        if has(ID.clock) {
            scene.clockDisplay = isOn(ID.clock)
            if isOn(ID.clock) { scene.display = value(ID.face, or: "Clock") }
        }
        return scene
    }

    /// Is this what the Hatch does? What the scene leaves alone does not count.
    func runs(_ scene: HatchScene) -> Bool {
        if let sound = scene.sound {
            guard sound == (nowPlaying?.name ?? "Off") else { return false }
            if sound != "Off", let volume = scene.volume, abs((number(ID.volume) ?? 0) - volume) > 2 { return false }
        }
        if let display = scene.display, value(ID.face) != display { return false }
        if let clock = scene.clockDisplay, isOn(ID.clock) != clock { return false }
        guard let want = scene.light else { return true }
        let light = self.light
        guard want.isOn == light.isOn else { return false }
        guard want.isOn else { return true }
        return abs(Double(want.percent) - light.level * 100) <= 3 && want.isWhite == light.isWhite
            && (want.isWhite || want.colour.looksLike(light.colour))
    }

    /// With the clock off, what would light the room asks twice.
    func rouses(_ scene: HatchScene) -> Bool {
        guard isDark else { return false }
        if scene.clockDisplay == true { return true }
        return scene.light.map { $0.isOn && $0.percent > 30 } ?? false
    }
}

/// Times of the day, as people read them.
enum DayTime {
    static func minutes(of date: Date) -> Int {
        let parts = Calendar.current.dateComponents([.hour, .minute], from: date)
        return (parts.hour ?? 0) * 60 + (parts.minute ?? 0)
    }

    /// A day without a clock change, for the pickers and the texts.
    static func date(_ minutes: Int) -> Date {
        Calendar.current.date(from: DateComponents(year: 2000, month: 1, day: 1, hour: minutes / 60, minute: minutes % 60)) ?? .now
    }

    /// "7:42 PM", or "19:42" where people write it so.
    static func text(_ minutes: Int) -> String { date(minutes).formatted(date: .omitted, time: .shortened) }

    static func text(_ minutes: Int?) -> String { minutes.map { text($0) } ?? "" }
}
