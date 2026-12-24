import XCTest
@testable import Unhatched

// The device layer without a network: the reports are the stand-in's (tests/webui/standin.py), and the time stands still
// until a test moves it.

private enum Report {
    static let light = #"{"name_id":"light/Light","id":"light-light","value":"ON","effect":"None","color_mode":"rgb","state":"ON","brightness":38,"color":{"r":255,"g":77,"b":140},"effects":["None","Audio Reactive","Beat"]}"#
    static let sound = #"{"name_id":"select/Sound","id":"select-sound","value":"Off","state":"Off","option":["Off","Water","Rain","Ocean"]}"#
    static let volume = #"{"name_id":"number/Volume","id":"number-volume","min_value":"0","max_value":"100","step":"1","value":"40","state":"40 %"}"#
    static let clock = #"{"name_id":"switch/Clock Display","id":"switch-clock_display","value":true,"state":"ON"}"#
    static let face = #"{"name_id":"select/Display","id":"select-display","value":"Clock","state":"Clock","option":["Clock","Ticker","Moon"]}"#
    static let playing = #"{"name_id":"text_sensor/Now Playing","id":"text_sensor-now_playing","value":"idle","state":"idle"}"#
    static let stop = #"{"name_id":"button/Stop Sound","id":"button-stop_sound"}"#
    static let zone = #"{"name_id":"text/Time Zone","id":"text-time_zone","value":"","state":""}"#
    static let bedtime = #"{"name_id":"time/Bedtime","id":"time-bedtime","value":"19:30:00","state":"19:30:00"}"#
    static let wakeTime = #"{"name_id":"time/Wake Time","id":"time-wake_time","value":"06:30:00","state":"06:30:00"}"#
    static let bedtimeVolume = #"{"name_id":"number/Bedtime Volume","id":"number-bedtime_volume","min_value":"1","max_value":"100","value":"25","state":"25 %"}"#
    static let schedule = #"{"name_id":"switch/Schedule","id":"switch-schedule","value":false,"state":"OFF"}"#
    static let all = [light, sound, volume, clock, face, playing, stop, zone, bedtime, wakeTime, bedtimeVolume, schedule]

    static func value(_ id: String, _ value: String) -> String { #"{"id":"\#(id)","value":"\#(value)","state":"\#(value)"}"# }
    static func on(_ id: String, _ isOn: Bool) -> String {
        let state = isOn ? "ON" : "OFF"
        return #"{"id":"\#(id)","value":\#(isOn),"state":"\#(state)"}"#
    }
}

private func time(_ hour: Int, _ minute: Int = 0) -> Date {
    Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 23, hour: hour, minute: minute)) ?? .now
}

private final class FakeClock: @unchecked Sendable {
    private let lock = NSLock()
    private var date: Date

    init(_ date: Date) { self.date = date }

    var now: Date { lock.withLock { date } }
    func pass(_ seconds: TimeInterval) { lock.withLock { date = date.addingTimeInterval(seconds) } }
}

private final class FakeHatch: Transport, @unchecked Sendable {
    private let lock = NSLock()
    private var paths: [String] = []
    private var count = 0
    private var problem: HatchError?

    var posts: [String] { lock.withLock { paths } }
    var connections: Int { lock.withLock { count } }
    func fail(_ problem: HatchError?) { lock.withLock { self.problem = problem } }

    func events() -> AsyncStream<StreamSignal> {
        lock.withLock { count += 1 }
        return AsyncStream { _ in }         // silent: the tests hand the signals over themselves
    }

    func post(_ path: String) async throws {
        let problem = lock.withLock { () -> HatchError? in
            paths.append(path)
            return self.problem
        }
        if let problem { throw problem }
    }
}

final class EventParserTests: XCTestCase {
    private let stream = "\r\nretry: 30000\r\nid: 11\r\nevent: ping\r\ndata: {\"title\":\"K\u{f6}nigs Hatch\"}\r\n\r\nevent: state\r\ndata: {\"id\":\"a\"}\r\n\r\n"
    private var expected: [ServerEvent] {
        [ServerEvent(name: "ping", data: "{\"title\":\"K\u{f6}nigs Hatch\"}"), ServerEvent(name: "state", data: "{\"id\":\"a\"}")]
    }

    func testInOnePiece() {
        var parser = EventParser()
        XCTAssertEqual(parser.feed(Data(stream.utf8)), expected)
    }

    /// The network cuts it anywhere, also inside "\r\n" and inside a letter.
    func testInPieces() {
        for size in 1...7 {
            var parser = EventParser()
            var found: [ServerEvent] = []
            let bytes = Array(stream.utf8)
            for start in stride(from: 0, to: bytes.count, by: size) {
                found += parser.feed(Data(bytes[start..<min(bytes.count, start + size)]))
            }
            XCTAssertEqual(found, expected, "pieces of \(size)")
        }
    }

    func testOtherLineEndsAndComments() {
        var parser = EventParser()
        let events = parser.feed(Data(": hello\ndata:one\ndata: two\n\nevent: empty\n\ndata: x\n\n".utf8))
        XCTAssertEqual(events, [ServerEvent(name: "message", data: "one\ntwo"), ServerEvent(name: "message", data: "x")])
    }
}

final class ListeningTests: XCTestCase {
    private func at(_ seconds: TimeInterval) -> Date { Date(timeIntervalSinceReferenceDate: seconds) }

    func testSilenceMeansConnectAgain() {
        var listening = Listening()
        listening.connecting(at: at(0))
        XCTAssertEqual(listening.check(at: at(5)), .fine)
        XCTAssertFalse(listening.heard(at: at(5)))
        XCTAssertEqual(listening.check(at: at(29)), .fine)
        XCTAssertEqual(listening.check(at: at(31)), .connect)
        XCTAssertEqual(listening.isOnline, true, "Quietly: nothing is lost yet")
    }

    func testNoAnswer() {
        var listening = Listening()
        listening.connecting(at: at(0))
        XCTAssertEqual(listening.check(at: at(7)), .lost)
        listening.lost(at: at(7))
        XCTAssertEqual(listening.isOnline, false)
        XCTAssertEqual(listening.check(at: at(8)), .fine)
        XCTAssertEqual(listening.check(at: at(10)), .connect)
        XCTAssertFalse(listening.isLongGone(at: at(20)))
        listening.connecting(at: at(10))
        listening.lost(at: at(17))
        XCTAssertTrue(listening.isLongGone(at: at(22)), "It counts from the first time")
        XCTAssertTrue(listening.heard(at: at(23)), "Back again")
        XCTAssertFalse(listening.isLongGone(at: at(40)))
    }

    func testClosedAsksForNothing() {
        XCTAssertEqual(Listening().check(at: at(1000)), .fine)
    }
}

final class HatchStateTests: XCTestCase {
    private let start = Date(timeIntervalSinceReferenceDate: 0)

    private func full() -> HatchState {
        var state = HatchState()
        for report in Report.all { _ = state.take(report) }
        return state
    }

    func testReports() {
        var state = HatchState()
        XCTAssertFalse(state.isKnown)
        _ = state.take(Report.light)
        XCTAssertFalse(state.isKnown, "Never show a Hatch that nobody has reported")
        _ = state.take(Report.sound)
        XCTAssertTrue(state.isKnown)
        XCTAssertEqual(state.light, LampLight(isOn: true, level: 38.0 / 255, colour: RGB(r: 255, g: 77, b: 140), isWhite: false, effect: "None"))
        XCTAssertEqual(state.light.percent, 15)
        XCTAssertEqual(state.sounds, ["Off", "Water", "Rain", "Ocean"])
        XCTAssertNil(state.nowPlaying)
    }

    /// Later reports carry only what changed.
    func testShortReports() {
        var state = full()
        _ = state.take(#"{"id":"light-light","state":"ON","color_mode":"white","brightness":255}"#)
        XCTAssertTrue(state.light.isWhite)
        XCTAssertEqual(state.light.colour, .warmWhite)
        XCTAssertEqual(state[ID.light]?.options.count, 3)
        _ = state.take(#"{"id":"light-light","state":"OFF"}"#)
        XCTAssertFalse(state.light.isOn)
        XCTAssertEqual(state.light.level, 1, "It remembers how bright it was")
        _ = state.take(Report.value(ID.volume, "12"))
        XCTAssertEqual(state.number(ID.volume), 12)
        XCTAssertEqual(state.limits(ID.volume), 0...100)
    }

    func testNonsense() {
        var state = full()
        let before = state
        for text in ["", "[]", "{", #"{"state":"ON"}"#, "null"] { XCTAssertNil(state.take(text), text) }
        XCTAssertEqual(state, before)
        XCTAssertNil(state.number(ID.timer))
    }

    func testAWishShowsAtOnceAndGoesWithTheReport() {
        var state = full()
        let ticket = state.expect([ID.volume: .value("20")])
        XCTAssertEqual(state.number(ID.volume), 20)
        XCTAssertTrue(state.isWished(ID.volume))
        state.answered(ticket, arrived: true, at: start)
        XCTAssertEqual(state.number(ID.volume), 20, "The report is still on its way")
        _ = state.take(Report.value(ID.volume, "22"))
        XCTAssertEqual(state.number(ID.volume), 22, "What the Hatch says wins")
        XCTAssertFalse(state.isWished(ID.volume))
    }

    func testReportBeforeTheAnswer() {
        var state = full()
        let ticket = state.expect([ID.volume: .value("20")])
        _ = state.take(Report.value(ID.volume, "20"))
        state.answered(ticket, arrived: true, at: start)
        XCTAssertFalse(state.isWished(ID.volume))
    }

    func testACommandThatDidNotArriveIsTakenBack() {
        var state = full()
        let ticket = state.expect([ID.light: .on(false)])
        XCTAssertFalse(state.light.isOn)
        state.answered(ticket, arrived: false, at: start)
        XCTAssertTrue(state.light.isOn)
    }

    func testACommandThatWasNotConfirmedIsTakenBack() {
        var state = full()
        let ticket = state.expect([ID.light: .on(false)])
        state.answered(ticket, arrived: true, at: start)
        XCTAssertFalse(state.isExpiring(at: start.addingTimeInterval(1)))
        let later = start.addingTimeInterval(2)
        XCTAssertTrue(state.isExpiring(at: later))
        state.expire(at: later)
        XCTAssertTrue(state.light.isOn)
    }

    func testALaterWishWins() {
        var state = full()
        let first = state.expect([ID.volume: .value("20")])
        let second = state.expect([ID.volume: .value("30")])
        XCTAssertFalse(state.stands(first))
        XCTAssertTrue(state.stands(second))
        state.answered(first, arrived: false, at: start)
        XCTAssertEqual(state.number(ID.volume), 30)
    }

    func testOldUntilReportedAgain() {
        var state = full()
        state.grewOld()
        XCTAssertTrue(state.isStale)
        _ = state.take(Report.light)
        XCTAssertTrue(state.isStale)
        _ = state.take(Report.sound)
        XCTAssertFalse(state.isStale)
        var empty = HatchState()
        empty.grewOld()
        XCTAssertFalse(empty.isStale, "Nothing is known, so nothing is old")
    }

    // MARK: - What the reports mean

    func testNowPlaying() {
        XCTAssertNil(NowPlaying(report: "idle"))
        XCTAssertNil(NowPlaying(report: "loop|Water"))
        XCTAssertEqual(NowPlaying(report: "spotify|Lullaby - Somebody"), NowPlaying(kind: .online, name: "Lullaby - Somebody"))
        XCTAssertEqual(NowPlaying(report: "card|RestMini_Sounds/FiveLittleMonkeys_20210218.mp3|0.0|"),
                       NowPlaying(kind: .card, name: "Five Little Monkeys"))
        XCTAssertEqual(NowPlaying(report: "stream|playing")?.kind, .other)
        var state = full()
        _ = state.take(Report.value(ID.sound, "Rain"))
        XCTAssertEqual(state.nowPlaying, NowPlaying(kind: .sound, name: "Rain"))
    }

    func testNight() {
        var state = full()
        XCTAssertTrue(state.isNight(at: 19 * 60 + 30))
        XCTAssertTrue(state.isNight(at: 3 * 60))
        XCTAssertFalse(state.isNight(at: 6 * 60 + 30))
        XCTAssertFalse(state.isNight(at: 12 * 60))
        XCTAssertNil(state.quieterVolume(at: 3 * 60), "The clock is on: nobody sleeps")
        _ = state.take(Report.on(ID.clock, false))
        XCTAssertEqual(state.quieterVolume(at: 3 * 60), 25)
        XCTAssertNil(state.quieterVolume(at: 12 * 60))
        _ = state.take(Report.value(ID.volume, "10"))
        XCTAssertNil(state.quieterVolume(at: 3 * 60), "Never louder")
    }

    func testZoneQuestion() {
        var state = full()
        XCTAssertEqual(state.zoneQuestion(phone: "<STD>8"), ZoneQuestion.never)
        _ = state.take(Report.value(ID.zone, "<STD>8"))
        XCTAssertEqual(state.zoneQuestion(phone: "<STD>8"), ZoneQuestion.none)
        XCTAssertEqual(state.zoneQuestion(phone: "<STD>9"), ZoneQuestion.other)
        XCTAssertEqual(HatchState().zoneQuestion(phone: "<STD>8"), ZoneQuestion.none, "Older firmware cannot be told")
    }

    func testScenes() {
        var state = full()
        let usual = state.scenes(with: [])
        XCTAssertEqual(usual.map(\.name), ["Bedtime", "Night Light", "All Off", "Nap", "Wake Up"])
        XCTAssertEqual(usual[0].volume, 25, "The schedule's own")
        let mine = state.scenes(with: [HatchScene(name: "Nap", sound: "Water"), HatchScene(name: "Bath", sound: "Off")])
        XCTAssertEqual(mine.map(\.name), ["Bedtime", "Night Light", "All Off", "Nap", "Wake Up", "Bath"])
        XCTAssertEqual(mine[3].sound, "Water")
        XCTAssertTrue(state.runs(state.asScene))
        XCTAssertFalse(state.runs(HatchScene(name: "", light: HatchScene.Light(on: false))))
        XCTAssertFalse(state.rouses(usual[4]))
        _ = state.take(Report.on(ID.clock, false))
        XCTAssertTrue(state.rouses(usual[4]))
        XCTAssertFalse(state.rouses(usual[1]), "The night light may come on at night")
    }

    func testScheduleInWords() {
        var state = full()
        XCTAssertEqual(state.plan(at: 0), "The schedule is off: nothing starts or stops by itself.")
        _ = state.take(Report.on(ID.schedule, true))
        XCTAssertTrue(state.plan(at: 19 * 60 + 30).hasPrefix("Bedtime: the light turns dim pink, the clock goes dark"))
        XCTAssertTrue(state.plan(at: 12 * 60).hasPrefix("Nothing happens by itself until"))
        XCTAssertNotNil(state.scheduleNote(at: 20 * 60, turnedOn: false), "Tonight's bedtime has passed")
        XCTAssertNil(state.scheduleNote(at: 12 * 60, turnedOn: false))
        XCTAssertEqual(state.scheduleNote(at: 20 * 60, turnedOn: true)?.hasPrefix("The schedule is on now, also for wake-up at "), true, "It ends the night, too")
    }
}

@MainActor
final class DeviceTests: XCTestCase {
    private var clock = FakeClock(time(12))
    private var hatch = FakeHatch()

    /// Connected, and nothing reported yet.
    private func makeDevice(at start: Date = time(12)) -> Device {
        let clock = FakeClock(start), hatch = FakeHatch()
        self.clock = clock
        self.hatch = hatch
        let client = HatchClient(address: HatchAddress(host: "10.0.0.5"), login: nil)
        let device = Device(client: client, transport: hatch, clock: { clock.now })
        device.take(.opened)
        return device
    }

    private func knownDevice(at start: Date = time(12), _ more: [String] = []) -> Device {
        let device = makeDevice(at: start)
        report(device, Report.all + more)
        return device
    }

    private func report(_ device: Device, _ reports: [String]) {
        device.take(.events(reports.map { ServerEvent(name: "state", data: $0) }))
    }

    /// Commands go out one after the other: waits until there are this many.
    private func posts(_ count: Int, file: StaticString = #filePath, line: UInt = #line) async -> [String] {
        for _ in 0..<200 where hatch.posts.count < count { try? await Task.sleep(for: .milliseconds(10)) }
        XCTAssertEqual(hatch.posts.count, count, file: file, line: line)
        return hatch.posts
    }

    // MARK: - The connection

    func testItTellsWhenTheHatchIsKnown() {
        let device = makeDevice()
        var events: [Device.Event] = []
        device.onEvent = { events.append($0) }
        device.take(.events([ServerEvent(name: "ping", data: #"{"title":"Nursery"}"#)]))
        XCTAssertEqual(events, [.name("Nursery")])
        XCTAssertFalse(device.state.isKnown)
        report(device, [Report.light, Report.sound, Report.volume])
        XCTAssertEqual(events, [.name("Nursery"), .known])
        XCTAssertTrue(device.isCurrent)
        device.take(.ended(.loginNeeded))
        XCTAssertEqual(events.last, .loginRefused)
    }

    func testItConnectsAgainAfterSilence() {
        let device = knownDevice()
        device.start()
        defer { device.stop() }
        XCTAssertEqual(hatch.connections, 1)
        XCTAssertFalse(device.isCurrent, "Old until it is reported again")
        device.take(.opened)
        report(device, Report.all)
        XCTAssertTrue(device.isCurrent)
        clock.pass(24)
        device.tick()
        XCTAssertEqual(hatch.connections, 1)
        clock.pass(2)
        device.tick()
        XCTAssertEqual(hatch.connections, 2)
        XCTAssertNil(device.standingNote, "Quietly")
        clock.pass(7)
        device.tick()
        XCTAssertNotNil(device.standingNote)
        XCTAssertFalse(device.isCurrent)
        clock.pass(3)
        device.tick()
        XCTAssertEqual(hatch.connections, 3)
        report(device, [Report.light])
        XCTAssertNil(device.standingNote)
        XCTAssertTrue(device.isCurrent)
    }

    // MARK: - Commands

    func testTheSamePathsAsThePage() async {
        let device = knownDevice()
        device.setBrightness(50)
        device.use(LightPreset.all[0])
        device.setColour(RGB(r: 180, g: 130, b: 255))
        device.setEffect("Beat")
        device.lightOff()
        device.choose(ID.sound, "Ocean")
        device.setTime(ID.wakeTime, 7 * 60 + 5)
        device.turn(ID.clock, on: false)
        let sent = await posts(8)
        XCTAssertEqual(sent, [
            "/light/Light/turn_on?brightness=127",      // 50 * 2.55 is a hair under 127.5; the page sends the same
            "/light/Light/turn_on?white_value=255",
            "/light/Light/turn_on?r=180&g=130&b=255",
            "/light/Light/turn_on?effect=Beat",
            "/light/Light/turn_off",
            "/select/Sound/set?option=Ocean",
            "/time/Wake%20Time/set?value=07%3A05%3A00",
            "/switch/Clock%20Display/turn_off",
        ])
    }

    /// Never a volume that the firmware does not allow.
    func testLimits() async {
        let device = knownDevice(at: time(12), [#"{"id":"number-volume","min_value":"0","max_value":"60"}"#])
        XCTAssertEqual(device.state.limits(ID.volume), 0...60)
        device.setNumber(ID.volume, to: 100)
        device.setNumber(ID.volume, to: -5)
        let sent = await posts(2)
        XCTAssertEqual(sent, ["/number/Volume/set?value=60", "/number/Volume/set?value=0"])
    }

    func testWhatDidNotArriveGoesBack() async {
        let device = knownDevice()
        hatch.fail(.unreachable)
        let sent = device.turn(ID.clock, on: false)
        XCTAssertTrue(device.state.isDark)
        let arrived = await sent.value
        XCTAssertFalse(arrived)
        XCTAssertFalse(device.state.isDark)
        XCTAssertNotNil(device.note)
    }

    func testWhatWasNotConfirmedGoesBack() async {
        let device = knownDevice()
        _ = await device.turn(ID.clock, on: false).value
        XCTAssertTrue(device.state.isDark)
        clock.pass(2.5)
        device.tick()
        XCTAssertFalse(device.state.isDark)
    }

    func testAnUnknownControl() async {
        let device = knownDevice()
        let arrived = await device.turn("switch-nothing", on: true).value
        XCTAssertFalse(arrived)
        XCTAssertEqual(hatch.posts, [])
    }

    func testSliders() async {
        let device = knownDevice()
        device.draft(ID.volume, 10)
        device.draft(ID.volume, 33)
        XCTAssertEqual(device.state.number(ID.volume), 40, "Nothing is sent while the finger is on it")
        device.settle(ID.volume) { value in device.setNumber(ID.volume, to: value) }
        XCTAssertTrue(device.drafts.isEmpty)
        for value in [31.0, 30.0, 29.0] {
            device.step(ID.volume, to: value) { last in device.setNumber(ID.volume, to: last) }
        }
        let sent = await posts(2)
        XCTAssertEqual(sent, ["/number/Volume/set?value=33", "/number/Volume/set?value=29"], "Plus and minus count as one")
    }

    func testADoubleTapCountsOnce() {
        let device = knownDevice()
        var count = 0
        device.once("a") { count += 1 }
        device.once("a") { count += 1 }
        XCTAssertEqual(count, 1)
        clock.pass(1)
        device.once("a") { count += 1 }
        XCTAssertEqual(count, 2)
    }

    // MARK: - Beside a sleeping child

    /// At night the volume goes down before the sound starts, and in a dark room the light comes on dim.
    func testSoftlyAtNight() async {
        let device = knownDevice(at: time(2), [Report.on(ID.clock, false), #"{"id":"light-light","state":"OFF","brightness":255}"#])
        device.play("Rain")
        let sent = await posts(2)
        XCTAssertEqual(sent, ["/number/Volume/set?value=25", "/select/Sound/set?option=Rain"])
        device.lightOn()
        let all = await posts(3)
        XCTAssertEqual(all.last, "/light/Light/turn_on?brightness=38&transition=1")
    }

    func testNoSoundWhenTheVolumeDidNotArrive() async {
        let device = knownDevice(at: time(2), [Report.on(ID.clock, false)])
        hatch.fail(.unreachable)
        device.play("Rain")
        _ = await posts(1)
        try? await Task.sleep(for: .milliseconds(100))
        XCTAssertEqual(hatch.posts, ["/number/Volume/set?value=25"])
    }

    func testByDayItPlaysAtOnce() async {
        let device = knownDevice()
        device.play("Rain")
        let sent = await posts(1)
        XCTAssertEqual(sent, ["/select/Sound/set?option=Rain"])
        XCTAssertEqual(device.state.nowPlaying?.name, "Rain")
        report(device, [Report.value(ID.sound, "Rain")])
        XCTAssertEqual(device.kept.recentSounds, ["Rain"])
        device.stopSound()
        let all = await posts(2)
        XCTAssertEqual(all.last, "/button/Stop%20Sound/press")
        XCTAssertNil(device.state.nowPlaying)
    }

    // MARK: - Scenes

    func testAScene() async {
        let device = knownDevice()
        device.start(device.scenes[3])
        XCTAssertEqual(device.runningScene, "Nap")
        XCTAssertEqual(device.state.nowPlaying?.name, "Rain", "All of it shows at once")
        let sent = await posts(4)
        XCTAssertEqual(sent, [
            "/number/Volume/set?value=20",
            "/light/Light/turn_on?brightness=20&r=180&g=130&b=255&effect=None&transition=3",
            "/select/Sound/set?option=Rain",
            "/switch/Clock%20Display/turn_off",
        ])
        report(device, [Report.value(ID.volume, "20"), Report.value(ID.sound, "Rain"), Report.on(ID.clock, false),
                        #"{"id":"light-light","state":"ON","color_mode":"rgb","brightness":20,"color":{"r":180,"g":130,"b":255}}"#])
        XCTAssertEqual(device.runningScene, "Nap")
        try? await Task.sleep(for: .seconds(3))
        XCTAssertEqual(device.runningScene, "Nap", "The Hatch does what it says")
        report(device, [Report.value(ID.sound, "Off")])
        XCTAssertEqual(device.runningScene, "")
    }

    func testASceneThatFails() async {
        let device = knownDevice()
        hatch.fail(.unreachable)
        await device.start(device.scenes[3]).value
        XCTAssertEqual(hatch.posts.count, 1)
        XCTAssertTrue(device.state.light.isOn)
        XCTAssertNil(device.state.nowPlaying)
        XCTAssertEqual(device.runningScene, "")
        XCTAssertNotNil(device.note)
    }

    func testOwnScenes() {
        let device = knownDevice()
        device.save(HatchScene(name: "Bath", sound: "Water"), insteadOf: nil)
        device.save(HatchScene(name: "Story", sound: "Off"), insteadOf: nil)
        device.save(HatchScene(name: "Big bath", sound: "Ocean"), insteadOf: "Bath")
        XCTAssertEqual(device.kept.scenes.map(\.name), ["Big bath", "Story"])
        device.save(HatchScene(name: "Story", sound: "Rain"), insteadOf: "Big bath")
        XCTAssertEqual(device.kept.scenes.map(\.name), ["Story"], "It takes the place of the one with that name")
        XCTAssertEqual(device.kept.scenes.first?.sound, "Rain")
        device.removeScene("Story")
        XCTAssertEqual(device.kept.scenes, [])
    }

    func testTheTimeZone() async throws {
        let device = knownDevice()
        XCTAssertEqual(device.zoneQuestion, ZoneQuestion.never)
        device.useZone(try XCTUnwrap(TimeZone(identifier: "Asia/Kolkata")))
        let sent = await posts(1)
        XCTAssertEqual(sent, ["/text/Time%20Zone/set?value=%3CSTD%3E-5%3A30"])
        XCTAssertEqual(device.state.value(ID.zone), "<STD>-5:30")
    }
}

final class ZoneRuleTests: XCTestCase {
    /// What phoneTimeZone() of the page says in each of these places. The Hatch compares the texts.
    func testTheSameAsThePage() throws {
        let rules = [
            "America/Los_Angeles": "<STD>8<DST>7,M3.2.0/2,M11.1.0/2",
            "America/New_York": "<STD>5<DST>4,M3.2.0/2,M11.1.0/2",
            "Europe/Berlin": "<STD>-1<DST>-2,M3.5.0/2,M10.5.0/3",
            "Asia/Kolkata": "<STD>-5:30",
            "Australia/Sydney": "<STD>-10<DST>-11,M10.1.0/2,M4.1.0/3",
            "America/Santiago": "<STD>4<DST>3,M9.1.6/24,M4.1.6/24",
            "America/Phoenix": "<STD>7",
            "Asia/Tokyo": "<STD>-9",
            "UTC": "<STD>0",
            "Australia/Lord_Howe": "<STD>-10:30<DST>-11,M10.1.0/2,M4.1.0/2",
            "America/St_Johns": "<STD>3:30<DST>2:30,M3.2.0/2,M11.1.0/2",
            "Pacific/Chatham": "<STD>-12:45<DST>-13:45,M9.5.0/2:45,M4.1.0/3:45",
            "America/Havana": "<STD>5<DST>4,M3.2.0/0,M11.1.0/1",
        ]
        for (name, rule) in rules {
            let zone = try XCTUnwrap(TimeZone(identifier: name), name)
            XCTAssertEqual(ZoneRule.text(for: zone, now: time(12)), rule, name)
        }
    }
}
