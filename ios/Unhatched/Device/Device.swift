import Accessibility
import Foundation
import OSLog
import Observation

/// The Hatch on the screen: listens to it, sends what is asked for, and says how much of what it knows is true. The screens
/// read `state`; it changes only by the Hatch's reports and by wishes that are still open (`HatchState`).
@MainActor
@Observable
final class Device {
    enum Event: Equatable {
        case known                  // its reports arrive: what is shown is true
        case lost                   // they have stopped; it connects again by itself
        case loginRefused
        case name(String)           // what the Hatch calls itself
        case kept(KeptOnPhone)      // something to store on this phone
    }

    private(set) var state = HatchState()
    private(set) var listening = Listening()
    private(set) var name = ""
    /// One line for the owner, for a few seconds.
    private(set) var note: String?
    /// To the minute, for the clock on the lamp and for "until 6:30".
    private(set) var minute: Date
    private(set) var isLongGone = false
    /// Where a finger has a slider, by the control's id. The Hatch gets the value when the finger lets go.
    private(set) var drafts: [String: Double] = [:]
    private(set) var kept: KeptOnPhone
    /// The scene that was tapped, until all of it has been sent.
    private(set) var startingScene = ""
    private var activeScene: HatchScene?
    /// For a moment after it was sent the Hatch is still on its way there.
    private var isSceneFresh = false
    private(set) var isShowingLight = false
    private(set) var zoneRule: String

    @ObservationIgnored let client: HatchClient
    @ObservationIgnored var onEvent: @MainActor (Event) -> Void = { _ in }

    // `Shelf` puts itself in here: this class knows sounds, and no playlists.
    /// What plays has changed, or is about to; the time says when it is worth asking about.
    @ObservationIgnored var onPlaying: @MainActor (Duration) -> Void = { _ in }
    @ObservationIgnored var startList: (@MainActor (HatchScene.List) -> Void)?
    /// Returns false when there is no paused playlist.
    @ObservationIgnored var resumeList: (@MainActor () -> Bool)?

    @ObservationIgnored private let transport: any Transport
    @ObservationIgnored private let clock: @Sendable () -> Date
    @ObservationIgnored private var stream: Task<Void, Never>?
    @ObservationIgnored private var ticking: Task<Void, Never>?
    @ObservationIgnored private var lastPost: Task<String?, Never>?
    @ObservationIgnored private var noteTimer: Task<Void, Never>?
    @ObservationIgnored private var stepTimers: [String: Task<Void, Never>] = [:]
    @ObservationIgnored private var showing: CheckedContinuation<Void, Never>?
    @ObservationIgnored private var tappedAt: [String: Date] = [:]
    @ObservationIgnored private var zoneRuleAt: Date
    @ObservationIgnored private var hasToldKnown = false
    /// The sound that was chosen here a moment ago.
    @ObservationIgnored private var tried: Tried?
    /// Counts what is chosen, sounds, playlists and Stop: a start that still waits gives way to a later one.
    private(set) var choice = 0
    @ObservationIgnored private var sceneRun = 0

    private struct Tried {
        let name: String
        let at: Date
    }

    init(client: HatchClient, transport: (any Transport)? = nil, kept: KeptOnPhone = KeptOnPhone(),
         clock: @escaping @Sendable () -> Date = { .now }) {
        self.client = client
        if let transport { self.transport = transport } else { self.transport = client }
        self.kept = kept
        self.clock = clock
        let now = clock()
        minute = now
        zoneRule = ZoneRule.text(for: .current, now: now)
        zoneRuleAt = now
    }

    /// Only in this iPhone.
    var isDemo: Bool { client.address == .demo }

    // MARK: - The connection

    /// Reports arrive, and they are not from before the phone was asleep.
    var isCurrent: Bool { listening.isOnline == true && !state.isStale }

    /// What is shown is not confirmed yet, and nothing has failed.
    var isConnecting: Bool { !isCurrent && listening.isOnline != false }

    /// Stop is sent at once, also in the first moment after the app was opened: at worst nothing plays any more.
    var takesStop: Bool { state.isKnown && listening.isOnline != false }

    /// What stands on the screen for as long as the Hatch cannot be reached.
    var standingNote: String? {
        guard listening.isOnline == false, state.isKnown else { return nil }
        return isLongGone
            ? "Can't reach the Hatch. Is it plugged in, and is this iPhone on your home Wi-Fi? The buttons on the Hatch still work."
            : "Can't reach the Hatch. Trying again..."
    }

    /// The time by the clock that `minute` goes by, too.
    var now: Date { clock() }

    /// Connects, also when it is connected already. What was known is old until it is reported again.
    func start() {
        state.grewOld()
        hasToldKnown = false
        listen()
        guard ticking == nil else { return }
        ticking = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard let self, !Task.isCancelled else { return }
                self.tick()
            }
        }
    }

    /// The Hatch has room for only a few listeners: an app in the background is none.
    func stop() {
        endShow()
        ticking?.cancel()
        ticking = nil
        stream?.cancel()
        stream = nil
        listening.closed()
    }

    private func listen() {
        stream?.cancel()
        listening.connecting(at: clock())
        let signals = transport.events()
        stream = Task { [weak self] in
            for await signal in signals {
                guard let self, !Task.isCancelled else { return }
                self.take(signal)
            }
        }
    }

    /// Once a second. A test calls it with a clock of its own.
    func tick() {
        let now = clock()
        if state.isExpiring(at: now) { state.expire(at: now) }
        if DayTime.minutes(of: now) != DayTime.minutes(of: minute) { minute = now }
        if now.timeIntervalSince(zoneRuleAt) > 3600 { readZone() }
        if listening.isLongGone(at: now) != isLongGone { isLongGone.toggle() }
        switch listening.check(at: now) {
        case .fine: break
        case .connect: listen()
        case .lost: lost()
        }
    }

    func take(_ signal: StreamSignal) {
        switch signal {
        case .opened:
            heard()
        case .events(let events):
            for event in events { take(event) }
        case .ended(.lost):
            lost()
        case .ended(.loginNeeded):
            stop()
            onEvent(.loginRefused)
        }
    }

    private func take(_ event: ServerEvent) {
        switch event.name {
        case "state":
            guard let change = state.take(event.data) else { return }
            heard()
            noticed(change)
        case "ping":                                    // every 10 seconds; the first one carries the Hatch's name
            heard()
            let ping = try? JSONSerialization.jsonObject(with: Data(event.data.utf8)) as? [String: Any]
            if let title = ping?["title"] as? String, !title.isEmpty, title != name {
                name = title
                onEvent(.name(title))
            }
        default:
            break
        }
    }

    private func heard() {
        if listening.heard(at: clock()) { speak("The Hatch is back.") }
        if isLongGone { isLongGone = false }
        guard state.isKnown, !hasToldKnown else { return }
        hasToldKnown = true
        onEvent(.known)
    }

    private func lost() {
        stream?.cancel()
        stream = nil
        listening.lost(at: clock())
        hasToldKnown = false
        onEvent(.lost)
    }

    /// Things to do when the Hatch reports a change, whoever has made it.
    private func noticed(_ change: HatchState.Change) {
        if change.now.id == ID.sound || change.now.id == ID.nowPlaying, let before = change.before, before.value != change.now.value {
            onPlaying(.milliseconds(300))
        }
        guard change.now.id == ID.sound, let before = change.before?.value, before != change.now.value else { return }
        let now = change.now.value
        if !now.isEmpty, now != "Off" {
            keep { $0.remember(now) }
        } else if !before.isEmpty, before != "Off" {
            keep { $0.remember(before) }                // it had begun before the app was opened: Play brings it back
        }
        guard let tried else { return }
        if now == "Off", before == tried.name, clock().timeIntervalSince(tried.at) < 5 {
            Task {
                try? await Task.sleep(for: .milliseconds(400))
                if state.nowPlaying == nil, !state.isFading {
                    say("The Hatch couldn't play \(tried.name). Its memory card may be loose or missing.")
                }
            }
        }
        if now != tried.name { self.tried = nil }
    }

    /// Changes what this phone keeps, and has it stored.
    private func keep(_ change: (inout KeptOnPhone) -> Void) {
        var new = kept
        change(&new)
        guard new != kept else { return }
        kept = new
        onEvent(.kept(new))
    }

    // MARK: - What the app says

    func say(_ text: String, for seconds: Double = 6) {
        note = text
        speak(text)
        noteTimer?.cancel()
        noteTimer = Task {
            try? await Task.sleep(for: .seconds(seconds))
            if !Task.isCancelled { note = nil }
        }
    }

    /// For VoiceOver only.
    func speak(_ text: String) { AccessibilityNotification.Announcement(text).post() }

    // MARK: - Commands

    /// Asks one control for something. The screens show `patch` at once; what comes back says whether the command arrived.
    @discardableResult
    func send(_ id: String, _ action: String, _ values: [(String, String)] = [], _ patch: Patch? = nil,
              also others: [String: Patch] = [:]) -> Task<Bool, Never> {
        var patches = others
        if let patch { patches[id] = patch }
        let ticket = state.expect(patches)
        let answer = post(id, action, values)
        return Task {
            let problem = await answer.value
            state.answered(ticket, arrived: problem == nil, at: clock())
            // While it cannot be reached the line on the screen says it already.
            if let problem, listening.isOnline != false { say(problem) }
            return problem == nil
        }
    }

    @discardableResult
    func choose(_ id: String, _ option: String) -> Task<Bool, Never> {
        send(id, "set", [("option", option)], .value(option))
    }

    /// Never more than the Hatch allows.
    @discardableResult
    func setNumber(_ id: String, to number: Double) -> Task<Bool, Never> {
        let limits = state.limits(id, within: 0...1000)
        let whole = String(Int(min(limits.upperBound, max(limits.lowerBound, number)).rounded()))
        return send(id, "set", [("value", whole)], .value(whole))
    }

    @discardableResult
    func write(_ id: String, _ text: String) -> Task<Bool, Never> {
        send(id, "set", [("value", text)], .value(text))
    }

    @discardableResult
    func turn(_ id: String, on: Bool) -> Task<Bool, Never> {
        send(id, on ? "turn_on" : "turn_off", [], .on(on))
    }

    /// One command after the other, in the order of the taps. nil when it arrived, else what to tell the owner.
    private func post(_ id: String, _ action: String, _ values: [(String, String)]) -> Task<String?, Never> {
        guard let entity = state[id], let command = Command(nameID: entity.nameID, action, values) else {
            let problem = state.isKnown ? "This Hatch can't do that." : "Not connected to the Hatch yet. Try again in a moment."
            return Task { () -> String? in problem }
        }
        let before = lastPost
        let transport = self.transport
        let mine = Task { () -> String? in
            _ = await before?.value
            do {
                try await transport.post(command.path)
                return nil
            } catch HatchError.loginNeeded {
                stop()
                onEvent(.loginRefused)
                return "The Hatch wants its password."
            } catch HatchError.unreachable {
                return "The Hatch isn't answering. Try again, or use the buttons on the Hatch."
            } catch {
                return "The Hatch didn't get that. Try again."
            }
        }
        lastPost = mine
        return mine
    }

    /// A double tap counts once: the second one would undo the first.
    func once(_ key: String, _ action: () -> Void) {
        let now = clock()
        if let last = tappedAt[key], now.timeIntervalSince(last) < 0.8 { return }
        tappedAt[key] = now
        action()
    }

    // MARK: - Sliders

    /// The finger is on it.
    func draft(_ key: String, _ value: Double) {
        stepTimers[key]?.cancel()
        stepTimers[key] = nil
        if drafts[key] != value { drafts[key] = value }
    }

    /// The finger has let go.
    func settle(_ key: String, _ send: @MainActor (Double) -> Void) {
        guard let value = drafts[key] else { return }
        dropDraft(key)
        send(value)
    }

    /// Plus, minus, or VoiceOver: the Hatch gets the value when the tapping is over.
    func step(_ key: String, to value: Double, _ send: @escaping @MainActor (Double) -> Void) {
        draft(key, value)
        stepTimers[key] = Task {
            try? await Task.sleep(for: .milliseconds(400))
            if !Task.isCancelled { settle(key, send) }
        }
    }

    /// Turned off, or a scene, right after a minus: the brightness that would follow turns the light on again.
    func dropDraft(_ key: String) {
        stepTimers[key]?.cancel()
        stepTimers[key] = nil
        drafts[key] = nil
    }

    private func dropDrafts() {
        for key in Array(drafts.keys) { dropDraft(key) }
    }

    // MARK: - Light

    /// In a dark room the light comes on softly, however bright it was last.
    func lightOn(_ values: [(String, String)] = [], _ patch: Patch = Patch()) {
        var values = values, patch = patch
        patch.isOn = true
        if !state.light.isOn, state.isDark {
            let level = min(state.light.level > 0 ? state.light.level : 1, 0.15)
            values += [("brightness", String(max(1, Int((level * 255).rounded())))), ("transition", "1")]
            patch.level = level
        }
        send(ID.light, "turn_on", values, patch)
    }

    func lightOff() {
        dropDraft(ID.light)
        send(ID.light, "turn_off", [], .on(false))
    }

    /// While the light is off its slider stands at the left end, so minus does nothing and plus begins very dim.
    func setBrightness(_ percent: Double) {
        guard state.light.isOn || percent > 1 else { return }
        let percent = min(100, max(1, percent))
        send(ID.light, "turn_on", [("brightness", String(max(1, Int((percent * 2.55).rounded()))))],
             Patch(isOn: true, level: percent / 100))
    }

    func setColour(_ colour: RGB) {
        let whole = [("r", colour.r), ("g", colour.g), ("b", colour.b)].map { ($0.0, String(Int($0.1.rounded()))) }
        lightOn(whole, Patch(colour: colour, isWhite: false))
    }

    func use(_ preset: LightPreset) {
        if preset.isWhite {
            lightOn([("white_value", "255")], Patch(colour: .warmWhite, isWhite: true))
        } else {
            setColour(preset.colour)
        }
    }

    func setEffect(_ effect: String) { lightOn([("effect", effect)], Patch(effect: effect)) }

    // MARK: - Sound

    /// The play button brings back what played last.
    var lastSound: String {
        if let last = kept.lastSound { return last }
        let known = state.sounds
        return known.isEmpty || known.contains("Water") ? "Water" : known.first { $0 != "Off" } ?? "Water"
    }

    /// The playlist that was on last, for the play button. nil: a single sound has played since.
    func keepLastList(_ list: HatchScene.List?) { keep { $0.lastList = list } }

    /// Everything that starts or stops something begins with this, so that the last tap wins.
    func chose() -> Int {
        choice += 1
        tried = nil
        onPlaying(.seconds(1))
        return choice
    }

    /// For what is not a sound of the list: at night the volume goes down first. False: do not start, because the volume did
    /// not arrive, or because something else has been chosen meanwhile.
    func isReady(for mine: Int) async -> Bool {
        if let volume = state.quieterVolume(at: DayTime.minutes(of: clock())) {
            guard await setNumber(ID.volume, to: volume).value else { return false }
        }
        return mine == choice
    }

    /// The Play of the bars: a paused playlist goes on, else what played last starts again, a playlist or a sound.
    func playAgain() {
        Logger(subsystem: "io.github.auntiepickle.unhatched", category: "tap").notice("playAgain, current \(self.isCurrent), last \(self.lastSound, privacy: .public)")
        if let resumeList, resumeList() { return }
        play(lastSound)
    }

    func play(_ sound: String) {
        let mine = chose()
        keepLastList(nil)
        tried = Tried(name: sound, at: clock())
        guard let volume = state.quieterVolume(at: DayTime.minutes(of: clock())) else {
            choose(ID.sound, sound)
            return
        }
        let quieter = setNumber(ID.volume, to: volume)
        Task {
            let isQuiet = await quieter.value
            guard mine == choice else { return }
            if isQuiet { choose(ID.sound, sound) } else { tried = nil }     // still at the day's volume: do not start
        }
    }

    func stopSound() {
        _ = chose()
        let step = stopStep
        send(step.id, step.action, step.values, nil, also: step.patches)
    }

    func toggleFavourite(_ sound: String) {
        keep { kept in
            let all = kept.favourites
            kept.favourites = all.contains(sound) ? all.filter { $0 != sound } : all + [sound]
        }
    }

    func keepPackLink(_ link: String, isKept: Bool) {
        keep { $0.packLinks = $0.packLinks.filter { $0 != link } + (isKept ? [link] : []) }
    }

    // MARK: - Clock

    /// Whoever picks a face wants to see it, so a dark clock comes on.
    func pickFace(_ face: String) {
        let wasDark = state.isDark
        let chosen = choose(ID.face, face)
        guard wasDark else { return }
        Task { if await chosen.value, state.isDark { turn(ID.clock, on: true) } }
    }

    func turnClock(on: Bool) {
        dropDraft(ID.clockBrightness)
        turn(ID.clock, on: on)
    }

    var zoneQuestion: ZoneQuestion { state.zoneQuestion(phone: zoneRule) }

    func useZone(_ zone: TimeZone = .current) {
        let isMine = zone == .current
        let sent = write(ID.zone, isMine ? zoneRule : ZoneRule.text(for: zone, now: clock()))
        Task {
            guard await sent.value else { return }
            say(isMine ? "Done. The Hatch's clock and schedule now use this iPhone's time zone." : "Done. The Hatch's clock and schedule use the time zone you chose.")
        }
    }

    private func readZone() {
        zoneRuleAt = clock()
        let rule = ZoneRule.text(for: .current, now: zoneRuleAt)
        if rule != zoneRule { zoneRule = rule }
    }

    // MARK: - Schedule

    /// A time that does nothing would look lost, so a new bedtime turns the schedule on.
    func setTime(_ id: String, _ minutes: Int) {
        guard minutes != state.minutes(id) else { return }
        let text = String(format: "%02d:%02d:00", minutes / 60, minutes % 60)
        let sent = send(id, "set", [("value", text)], .value(text))
        guard id == ID.bedtime else { return }
        let wasOff = state.has(ID.schedule) && !state.isOn(ID.schedule)
        Task {
            guard await sent.value else { return }
            if wasOff {
                guard await turn(ID.schedule, on: true).value else { return }
            }
            tellSchedule(turnedOn: wasOff)
        }
    }

    func runSchedule(_ on: Bool) {
        let sent = turn(ID.schedule, on: on)
        Task { if await sent.value, on { tellSchedule(turnedOn: false) } }
    }

    /// A playlist for bedtime is nothing without the schedule, so that comes on with it.
    func startSchedule() {
        guard state.has(ID.schedule), !state.isOn(ID.schedule) else { return }
        let sent = turn(ID.schedule, on: true)
        Task { if await sent.value { tellSchedule(turnedOn: true) } }
    }

    private func tellSchedule(turnedOn: Bool) {
        if let text = state.scheduleNote(at: DayTime.minutes(of: clock()), turnedOn: turnedOn) { say(text) }
    }

    func keepLight(_ id: String, _ light: HatchScene.Light) { write(id, light.kept) }

    /// On the real lamp for six seconds, then back to what was there, unless somebody changes the light meanwhile. A second
    /// tap, or leaving the app, ends it.
    func showForAMoment(_ light: HatchScene.Light) {
        guard !isShowingLight else {
            endShow()
            return
        }
        let before = HatchScene.Light(state.light)
        isShowingLight = true
        send(ID.light, "turn_on", light.values + [("transition", "1")], light.patch)
        let limit = Task {
            try? await Task.sleep(for: .seconds(6))
            if !Task.isCancelled { endShow() }
        }
        Task {
            await withCheckedContinuation { showing = $0 }
            limit.cancel()
            isShowingLight = false
            let now = state.light
            // No answer is not "not arrived": the light may be on all the same, so it goes back in any case.
            guard now.isOn, abs(now.level * 100 - Double(light.percent)) <= 3, now.isWhite == light.isWhite,
                  light.isWhite || light.colour.looksLike(now.colour) else { return }
            let step = lightStep(before, fade: 1)
            send(step.id, step.action, step.values, nil, also: step.patches)
        }
    }

    func endShow() {
        showing?.resume()
        showing = nil
    }

    // MARK: - Scenes

    var scenes: [HatchScene] { state.scenes(with: kept.scenes) }

    /// The scene that was tapped, for as long as the Hatch still does what it says.
    var runningScene: String {
        if !startingScene.isEmpty { return startingScene }
        guard let activeScene, isSceneFresh || state.runs(activeScene) else { return "" }
        return activeScene.name
    }

    private struct Step {
        let id: String
        let action: String
        let values: [(String, String)]
        let patches: [String: Patch]
    }

    private func lightStep(_ light: HatchScene.Light, fade: Double) -> Step {
        let slowly = ("transition", String(Int(fade)))
        return Step(id: ID.light, action: light.isOn ? "turn_on" : "turn_off", values: (light.isOn ? light.values : []) + [slowly],
                    patches: [ID.light: light.patch])
    }

    private var stopStep: Step {
        let playing = state.nowPlaying
        var patches = [ID.sound: Patch.value("Off")]
        if let playing, playing.kind != .sound { patches[ID.nowPlaying] = .value("idle") }
        if state.has(ID.stopSound) { return Step(id: ID.stopSound, action: "press", values: [], patches: patches) }
        if playing?.kind == .card { return Step(id: "text-card_play", action: "set", values: [("value", "STOP")], patches: patches) }
        return Step(id: ID.sound, action: "set", values: [("option", "Off")], patches: [ID.sound: .value("Off")])
    }

    private func steps(of scene: HatchScene) -> [Step] {
        var steps: [Step] = []
        if scene.list != nil || (scene.sound ?? "Off") != "Off", let volume = scene.volume {
            let whole = String(Int(volume.rounded()))
            steps.append(Step(id: ID.volume, action: "set", values: [("value", whole)], patches: [ID.volume: .value(whole)]))
        }
        if let light = scene.light { steps.append(lightStep(light, fade: scene.fade ?? 3)) }
        if scene.sound == "Off" {
            steps.append(stopStep)
        } else if let sound = scene.sound {
            steps.append(Step(id: ID.sound, action: "set", values: [("option", sound)], patches: [ID.sound: .value(sound)]))
        }
        if let face = scene.display {
            steps.append(Step(id: ID.face, action: "set", values: [("option", face)], patches: [ID.face: .value(face)]))
        }
        if let clock = scene.clockDisplay {
            steps.append(Step(id: ID.clock, action: clock ? "turn_on" : "turn_off", values: [], patches: [ID.clock: .on(clock)]))
        }
        // The Hatch starts its own bedtime itself, with the playlist if there is one. Not when the family has made its own.
        if scene.name == HatchScene.bedtime.name, kept.scene(named: scene.name) == nil, state.has(ID.startBedtime) {
            var all: [String: Patch] = [:]
            for step in steps { all.merge(step.patches) { $1 } }
            return [Step(id: ID.startBedtime, action: "press", values: [], patches: all)]
        }
        return steps
    }

    /// One command after the other. The whole scene shows at once, and what did not arrive is taken back. A later tap wins:
    /// another scene ends this one, and Stop or the lamp takes its own part out of it.
    @discardableResult
    func start(_ scene: HatchScene) -> Task<Void, Never> {
        sceneRun += 1
        let run = sceneRun
        dropDrafts()
        let wasOnline = state.nowPlaying?.kind == .online
        let steps = self.steps(of: scene)
        let mine = scene.sound != nil || scene.list != nil ? chose() : choice
        if let sound = scene.sound, sound != "Off" { tried = Tried(name: sound, at: clock()) }
        startingScene = scene.name
        let tickets = steps.map { state.expect($0.patches) }
        return Task {
            var sent = 0, problem: String?, isOverruled = false
            for (step, ticket) in zip(steps, tickets) {
                if state.stands(ticket) { problem = await post(step.id, step.action, step.values).value } else { isOverruled = true }
                if problem != nil || run != sceneRun { break }
                state.answered(ticket, arrived: true, at: clock())
                sent += 1
            }
            for ticket in tickets.dropFirst(sent) { state.answered(ticket, arrived: false, at: clock()) }
            guard run == sceneRun else { return }
            startingScene = ""
            if let problem {
                if listening.isOnline != false { say(sent > 0 ? "Only part of \(scene.name) reached the Hatch. Tap it again." : problem) }
                return
            }
            activeScene = scene
            isSceneFresh = !isOverruled
            if let list = scene.list {
                if mine == choice { startList?(list) }          // unless Stop or another sound was tapped meanwhile
            } else if wasOnline, scene.sound == "Off", !state.has(ID.stopSound) {
                say("The music is still playing. Pause it in the app that has started it.")
            }
            try? await Task.sleep(for: .milliseconds(2600))
            if run == sceneRun { isSceneFresh = false }
        }
    }

    /// `old` is the name under which it was saved before, if it was.
    func save(_ scene: HatchScene, insteadOf old: String?) {
        var scenes = kept.scenes
        var place = scenes.count
        if let at = scenes.firstIndex(where: { $0.name == (old ?? scene.name) }) {
            scenes[at] = scene
            place = at
        } else {
            scenes.append(scene)
        }
        var rest: [HatchScene] = []
        for (at, one) in scenes.enumerated() where at == place || one.name != scene.name { rest.append(one) }
        keep { $0.scenes = rest }
    }

    func removeScene(_ name: String) {
        keep { kept in kept.scenes = kept.scenes.filter { $0.name != name } }
        if activeScene?.name == name { activeScene = nil }
    }
}
