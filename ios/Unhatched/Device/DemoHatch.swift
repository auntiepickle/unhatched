import Foundation

extension HatchAddress {
    /// The Hatch that is only in this iPhone. Nobody can type it: a name without a dot gets ".local".
    static let demo = HatchAddress(host: "demo", port: 1)
}

extension Hatch {
    static var demo: Hatch { Hatch(name: "Demo Hatch", address: .demo) }
    var isDemo: Bool { address == .demo }
}

/// A Hatch to try the app with, for whoever has none at hand: it reports and obeys like a real one, and makes no sound. It
/// forgets everything when the app is closed. The tests' own stand-in (tests/webui/standin.py) is the longer one of the two.
final class DemoHatch: Transport, ShelfWay, @unchecked Sendable {
    private struct Own {
        let id: String
        var name: String
        var end: String
        var rows: [(minutes: Int, sound: String)]
    }

    static let sounds = ["Water", "White noise", "Ocean", "Rain", "Wind", "Crickets", "Heartbeat", "Fan", "Campfire", "Forest", "Birds",
                         "Lullaby", "Singing bowl", "Wind chimes", "Thunder and rain", "Train"]

    private let lock = NSLock()
    private let clock: @Sendable () -> Date
    private var reports: [String: [String: Any]] = [:]
    private var order: [String] = []
    private var listeners: [Int: AsyncStream<StreamSignal>.Continuation] = [:]
    private var count = 0

    private var lists: [Own] = [
        Own(id: "own-demo1", name: "Falling asleep", end: "last", rows: [(10, "Lullaby"), (30, "Rain"), (60, "White noise")]),
        Own(id: "own-demo2", name: "Afternoon nap", end: "stop", rows: [(15, "Ocean"), (45, "Fan")]),
    ]
    private var now = "", row = 0, isLast = false, bedtime = "", minutes = 30
    private var until: Date?                // nil: the row goes on
    private var left: TimeInterval?         // of the row, while paused
    private var isPaused = false

    init(clock: @escaping @Sendable () -> Date = { .now }) {
        self.clock = clock
        begin()
    }

    // MARK: - Transport

    func events() -> AsyncStream<StreamSignal> {
        AsyncStream { continuation in
            let id = lock.withLock { () -> Int in
                count += 1
                listeners[count] = continuation
                continuation.yield(.opened)
                continuation.yield(.events([ping] + order.compactMap { id in reports[id].map(event) }))
                return count
            }
            let breath = Task { [weak self] in
                while !Task.isCancelled {
                    try? await Task.sleep(for: .seconds(5))
                    self?.breathe(id)
                }
            }
            continuation.onTermination = { [weak self] _ in
                breath.cancel()
                self?.leave(id)
            }
        }
    }

    func post(_ path: String) async throws {
        try? await Task.sleep(for: .milliseconds(80))           // as long as the home network needs
        try lock.withLock { try obey(path) }
    }

    private func breathe(_ id: Int) {
        lock.withLock {
            moveOn()
            _ = listeners[id]?.yield(.events([ping]))
        }
    }

    private func leave(_ id: Int) { lock.withLock { listeners[id] = nil } }

    private var ping: ServerEvent { ServerEvent(name: "ping", data: #"{"title":"Demo Hatch"}"#) }

    private func event(_ report: [String: Any]) -> ServerEvent {
        let data = (try? JSONSerialization.data(withJSONObject: report)) ?? Data()
        return ServerEvent(name: "state", data: String(decoding: data, as: UTF8.self))
    }

    // MARK: - What it has

    private func begin() {
        add("light/Light", ["state": "ON", "effect": "None", "effects": LightEffect.all, "color_mode": "rgb", "brightness": 90,
                            "color": ["r": 255, "g": 77, "b": 140]])
        choice("Sound", "Off", ["Off"] + Self.sounds)
        choice("Display", "Clock", FaceGroup.all.flatMap(\.faces))
        choice("Face", "Talk", ["Talk", "Surprised", "Happy", "Wink"])
        choice("Bedtime Sound", "Rain", Self.sounds)
        let numbers: [(String, Int, ClosedRange<Int>)] = [
            ("Volume", 30, 0...100), ("Bedtime Volume", 20, 1...100), ("Sleep Timer", 0, 0...480), ("Clock Brightness", 50, 1...100),
            ("Reactive Smoothing", 80, 0...100), ("Reactive Depth", 35, 0...100), ("Story Light Depth", 40, 0...60),
            ("Ticker Speed", 350, 100...1000), ("Beat Sensitivity", 50, 0...100), ("Beat Decay", 150, 40...600),
        ]
        for (name, value, limits) in numbers {
            add("number/\(name)", ["value": "\(value)", "state": "\(value)", "min_value": "\(limits.lowerBound)", "max_value": "\(limits.upperBound)"])
        }
        let switches: [(String, Bool)] = [("Clock Display", true), ("Schedule", true), ("Story Light", true), ("Morning Light", true),
                                          ("Sleep Timer Light", true), ("Ring At Night", false)]
        for (name, isOn) in switches {
            add("switch/\(name)", ["value": isOn, "state": isOn ? "ON" : "OFF"])
        }
        for (name, value) in [("Bedtime", "19:30:00"), ("Wake Time", "06:30:00")] { add("time/\(name)", ["value": value, "state": value]) }
        let texts: [(String, String)] = [
            ("Bedtime Light", "15 ff4d8c"), ("Wake Light", "30 white"), ("Display Text", "HELLO"), ("Display Message", ""),
            ("Display Art", "7E000000/400;007E0000/400;0000007E/400"), ("Time Zone", ZoneRule.text(for: .current, now: clock())),
        ]
        for (name, value) in texts {
            add("text/\(name)", ["value": value, "state": value])
        }
        for name in ["Stop Sound", "Start Bedtime"] { add("button/\(name)", [:]) }
        add("text_sensor/Now Playing", ["value": "idle", "state": "idle"])
        add("text_sensor/Firmware Version", ["value": "Demo", "state": "Demo"])
    }

    private func choice(_ name: String, _ value: String, _ options: [String]) {
        add("select/\(name)", ["value": value, "state": value, "option": options])
    }

    private func add(_ nameID: String, _ facts: [String: Any]) {
        let id = Self.id(nameID)
        reports[id] = facts.merging(["id": id, "name_id": nameID]) { $1 }
        order.append(id)
    }

    /// "select/Bedtime Sound" is "select-bedtime_sound".
    private static func id(_ nameID: String) -> String {
        nameID.lowercased().replacingOccurrences(of: "/", with: "-").replacingOccurrences(of: " ", with: "_")
    }

    // MARK: - What it does

    private func obey(_ path: String) throws {
        let parts = path.split(separator: "?", maxSplits: 1).map(String.init)
        let words = parts[0].split(separator: "/").map { String($0).removingPercentEncoding ?? "" }
        guard words.count == 3, let known = reports[Self.id("\(words[0])/\(words[1])")], let id = known["id"] as? String else { throw HatchError.refused }
        let given = Self.values(parts.count > 1 ? parts[1] : "")
        switch (words[0], words[2]) {
        case ("light", "turn_on"): light(on: true, given)
        case ("light", "turn_off"): light(on: false, [:])
        case ("switch", "turn_on"): set(id, true)
        case ("switch", "turn_off"): set(id, false)
        case ("button", "press") where id == ID.stopSound:
            stopList()
            play("Off")
        case ("button", "press"): goToBed()
        case ("select", "set"):
            guard let option = given["option"], (known["option"] as? [String])?.contains(option) == true else { return }
            if id == ID.sound {
                stopList()
                play(option)
            } else {
                set(id, option)
            }
        case ("number", "set"), ("text", "set"):
            if let value = given["value"] { set(id, value) }
        case ("time", "set"):
            if let value = given["value"] { set(id, value.count == 5 ? value + ":00" : value) }
        default: throw HatchError.refused
        }
    }

    /// "option=White%20noise&value=3", also as a form writes it, with "+" for a space.
    private static func values(_ text: String) -> [String: String] {
        var values: [String: String] = [:]
        for part in text.split(separator: "&") {
            let pair = part.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false).map(String.init)
            values[pair[0]] = pair.count > 1 ? pair[1].replacingOccurrences(of: "+", with: " ").removingPercentEncoding : ""
        }
        return values
    }

    private func tell(_ id: String, _ changes: [String: Any]) {
        guard let old = reports[id] else { return }
        let new = old.merging(changes) { $1 }
        reports[id] = new
        for listener in listeners.values { listener.yield(.events([event(new)])) }
    }

    private func set(_ id: String, _ value: String) { tell(id, ["value": value, "state": value]) }
    private func set(_ id: String, _ isOn: Bool) { tell(id, ["value": isOn, "state": isOn ? "ON" : "OFF"]) }
    private func value(_ id: String) -> String { reports[id]?["value"] as? String ?? "" }

    private func light(on: Bool, _ given: [String: String]) {
        var changes: [String: Any] = ["state": on ? "ON" : "OFF"]
        if let level = given["brightness"].flatMap(Double.init) { changes["brightness"] = level }
        if let r = given["r"].flatMap(Double.init), let g = given["g"].flatMap(Double.init), let b = given["b"].flatMap(Double.init) {
            changes["color_mode"] = "rgb"
            changes["color"] = ["r": r, "g": g, "b": b]
        } else if given["white_value"] != nil {
            changes["color_mode"] = "white"
        }
        if let effect = given["effect"] { changes["effect"] = effect }
        if !on { changes["effect"] = "None" }
        tell(ID.light, changes)
    }

    private func play(_ sound: String) {
        set(ID.sound, sound)
        set(ID.nowPlaying, sound == "Off" ? "idle" : "loop|\(sound)")
    }

    private func goToBed() {
        let words = value(ID.bedtimeLight).split(separator: " ").map(String.init)
        if words.count == 2, let percent = Double(words[0]) {
            var given = ["brightness": "\(percent * 2.55)"]
            if let colour = RGB(hex: words[1]) {
                given.merge(["r": "\(colour.r)", "g": "\(colour.g)", "b": "\(colour.b)"]) { $1 }
            } else {
                given["white_value"] = "255"
            }
            light(on: true, given)
        }
        set(ID.volume, value(ID.bedtimeVolume))
        stopList()
        if bedtime.isEmpty { play(value(ID.bedtimeSound)) } else { start(bedtime, 0) }
    }

    // MARK: - Playlists

    func ask(_ method: String, _ path: String, form: [(String, String)]) async throws -> HatchAnswer {
        try? await Task.sleep(for: .milliseconds(80))
        return lock.withLock { () -> HatchAnswer in
            moveOn()
            if method == "POST" {
                let code = change(Dictionary(form) { $1 })
                if code != 200 { return HatchAnswer(code: code, data: Data()) }
            }
            let which = path.split(separator: "?").dropFirst().first.map { Self.values(String($0))["tracks"] ?? "" } ?? ""
            let answer = which.isEmpty ? all : rows(which)
            return HatchAnswer(code: 200, data: (try? JSONSerialization.data(withJSONObject: answer)) ?? Data())
        }
    }

    private var current: Own? { lists.first { $0.id == now } }

    private var all: [String: Any] {
        var answer: [String: Any] = ["login": false, "state": "", "now": now, "bedtime": bedtime, "minutes": minutes, "max": 24, "lists": [Any](),
                                     "paused": isPaused, "last": isLast, "ownMax": 12,
                                     "own": lists.map { ["id": $0.id, "name": $0.name, "n": $0.rows.count, "end": $0.end] as [String: Any] }]
        if let current {
            var at: [String: Any] = ["n": row, "id": current.rows[row].sound]
            if let rest = isPaused ? left : until?.timeIntervalSince(clock()) { at["left"] = max(0, Int(rest)) }
            answer["at"] = at
        }
        return answer
    }

    private func rows(_ id: String) -> [String: Any] {
        guard let list = lists.first(where: { $0.id == id }) else { return ["id": id, "state": "gone", "tracks": [Any]()] }
        return ["id": id, "state": "ready", "tracks": list.rows.map { ["name": $0.sound, "min": $0.minutes] as [String: Any] }]
    }

    private func change(_ form: [String: String]) -> Int {
        let id = form["id"] ?? ""
        switch form["do"] {
        case "play":
            guard let list = lists.first(where: { $0.id == id }), !list.rows.isEmpty else { return 400 }
            start(id, min(max(0, Int(form["n"] ?? "") ?? 0), list.rows.count - 1))
        case "next", "back":
            guard let current else { return 200 }
            isLast = false
            start(now, (row + (form["do"] == "next" ? 1 : current.rows.count - 1)) % current.rows.count)
        case "pause":
            guard current != nil, !isPaused else { return 200 }
            left = until?.timeIntervalSince(clock())
            isPaused = true
            play("Off")
        case "resume":
            if current != nil, isPaused { start(now, row, for: left) }
        case "last": isLast = form["on"] == "1" && current != nil
        case "bedtime":
            bedtime = id
            minutes = Int(form["minutes"] ?? "") ?? 0
        case "remove":
            if now == id {
                stopList()
                play("Off")
            }
            if bedtime == id { bedtime = "" }
            lists.removeAll { $0.id == id }
        case "save": return save(id, form)
        case "refresh": break
        default: return 400
        }
        return 200
    }

    private func save(_ id: String, _ form: [String: String]) -> Int {
        let rows = (form["list"] ?? "").split(separator: "*").compactMap { part -> (minutes: Int, sound: String)? in
            let words = part.split(separator: "~").map(String.init)
            guard words.count == 3, let minutes = Int(words[0]) else { return nil }
            return (minutes, words[2])
        }
        guard let name = form["name"], !name.isEmpty, !rows.isEmpty else { return 400 }
        count += 1
        let new = Own(id: id.isEmpty ? "own-demo-new\(count)" : id, name: name, end: form["end"] ?? "last", rows: rows)
        if let at = lists.firstIndex(where: { $0.id == new.id }) {
            lists[at] = new
            if now == new.id { row = min(row, rows.count - 1) }
        } else if lists.count < 12 {
            lists.append(new)
        } else {
            return 409
        }
        return 200
    }

    private func start(_ id: String, _ at: Int, for rest: TimeInterval? = nil) {
        if now != id { isLast = false }
        now = id
        row = at
        isPaused = false
        left = nil
        guard let current else { return }
        let goesOn = current.end == "last" && at == current.rows.count - 1
        // 0 minutes: once, which is a melody of about a minute.
        until = goesOn ? nil : clock().addingTimeInterval(rest ?? (current.rows[at].minutes == 0 ? 60 : Double(current.rows[at].minutes) * 60))
        play(current.rows[at].sound)
    }

    private func stopList() {
        now = ""
        row = 0
        isLast = false
        isPaused = false
        until = nil
        left = nil
    }

    /// The row's time is over: the next one, or silence.
    private func moveOn() {
        guard let current, !isPaused, let until, until <= clock() else { return }
        if !isLast, row + 1 < current.rows.count || current.end == "again" {
            start(now, (row + 1) % current.rows.count)
        } else {
            stopList()
            play("Off")
        }
    }
}
