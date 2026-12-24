import XCTest
@testable import Unhatched

// The rules behind the settings, without a view and without a network: when an update may be installed, what the buttons
// screen says, and a playlist in a scene and at bedtime.

private enum Report {
    static let bedtime = #"{"name_id":"time/Bedtime","id":"time-bedtime","value":"19:30:00","state":"19:30:00"}"#
    static let wakeTime = #"{"name_id":"time/Wake Time","id":"time-wake_time","value":"06:30:00","state":"06:30:00"}"#
    static let schedule = #"{"name_id":"switch/Schedule","id":"switch-schedule","value":true,"state":"ON"}"#
    static let bedtimeSound = #"{"name_id":"select/Bedtime Sound","id":"select-bedtime_sound","value":"Water","state":"Water","option":["Water","Rain"]}"#
    static let silence = #"{"name_id":"select/Sound","id":"select-sound","value":"Off","state":"Off","option":["Off","Water","Rain"]}"#
    static let rain = #"{"id":"select-sound","value":"Rain","state":"Rain"}"#
    static let fading = #"{"id":"text_sensor-now_playing","value":"loop|Rain","state":"loop|Rain"}"#
    static let story = #"{"id":"text_sensor-now_playing","value":"card|Story.mp3|0.0|","state":"card|Story.mp3|0.0|"}"#
    static let clockOff = #"{"id":"switch-clock_display","value":false,"state":"OFF"}"#
    static let update = #"{"name_id":"update/Firmware","id":"update-firmware","value":"0.1.2","state":"UPDATE AVAILABLE","current_version":"0.1.1","title":"Unhatched","summary":"Quieter nights"}"#

    static func state(_ reports: [String]) -> HatchState {
        var state = HatchState()
        for report in reports { _ = state.take(report) }
        return state
    }
}

final class UpdateTests: XCTestCase {
    private let times = [Report.bedtime, Report.wakeTime, Report.silence]

    private func hurdle(_ hour: Int, _ minute: Int = 0, _ more: [String] = [], zone: ZoneQuestion = .none) -> UpdateHurdle? {
        Report.state(times + more).updateHurdle(at: hour * 60 + minute, zone: zone)
    }

    func testOnlyByDay() {
        XCTAssertNil(hurdle(12))
        XCTAssertNil(hurdle(6, 30), "The night is over")
        XCTAssertNil(hurdle(19, 19))
        XCTAssertEqual(hurdle(19, 20), .night, "The Hatch would be away at bedtime")
        XCTAssertEqual(hurdle(19, 30), .night)
        XCTAssertEqual(hurdle(23, 55), .night)
        XCTAssertEqual(hurdle(0), .night)
        XCTAssertEqual(hurdle(6, 29), .night)
    }

    func testAPhoneThatIsElsewhereCannotTell() {
        XCTAssertEqual(hurdle(12, zone: .other), .elsewhere)
        XCTAssertNil(hurdle(12, zone: .never))
    }

    func testNotWhileSomethingPlays() {
        XCTAssertEqual(hurdle(12, 0, [Report.rain]), .playing)
        XCTAssertEqual(hurdle(12, 0, [Report.fading]), .playing)
        XCTAssertEqual(hurdle(12, 0, [Report.story]), .playing)
        XCTAssertEqual(hurdle(22, 0, [Report.rain]), .night, "The night counts more")
    }

    /// A Hatch that does not tell its times: a dark clock is all that is known about the night.
    func testWithoutTimes() {
        XCTAssertNil(Report.state([Report.silence]).updateHurdle(at: 720, zone: .none))
        XCTAssertEqual(Report.state([Report.silence, Report.clockOff]).updateHurdle(at: 720, zone: .none), .night)
    }

    func testTheReport() {
        let state = Report.state([Report.update])
        XCTAssertTrue(state.hasUpdate)
        XCTAssertEqual(state.version, "0.1.1")
        XCTAssertEqual(state.value(ID.update), "0.1.2")
        XCTAssertEqual(state[ID.update]?.summary, "Quieter nights")
        // Later reports carry only what has changed.
        let later = Report.state([Report.update, #"{"id":"update-firmware","value":"0.1.2","state":"INSTALLING"}"#])
        XCTAssertFalse(later.hasUpdate)
        XCTAssertEqual(later.version, "0.1.1")
        let own = Report.state([Report.update, #"{"id":"text_sensor-firmware_version","value":"0.1.2","state":"0.1.2"}"#])
        XCTAssertEqual(own.version, "0.1.2", "What the Hatch says about itself counts first")
    }

    private let start = Date(timeIntervalSinceReferenceDate: 0)
    private func after(_ seconds: TimeInterval) -> Date { start.addingTimeInterval(seconds) }

    func testAnUpdateThatWorks() {
        var run = UpdateRun(version: "0.1.2", since: start)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "UPDATE AVAILABLE", isCurrent: true, at: after(1)), .underWay, "It has not begun yet")
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: true, at: after(3)), .underWay)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: false, at: after(40)), .underWay)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "UPDATE AVAILABLE", isCurrent: true, at: after(70)), .underWay, "The version can come later")
        XCTAssertEqual(run.look(installed: "0.1.2", state: "NO UPDATE", isCurrent: true, at: after(71)), .done)
    }

    func testAnUpdateThatFails() {
        var run = UpdateRun(version: "0.1.2", since: start)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: true, at: after(2)), .underWay)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "UPDATE AVAILABLE", isCurrent: true, at: after(30)), .underWay)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "UPDATE AVAILABLE", isCurrent: true, at: after(33)), .failed)
    }

    func testAHatchThatStaysAway() {
        var run = UpdateRun(version: "0.1.2", since: start)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: false, at: after(299)), .underWay)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: false, at: after(301)), .away)
        XCTAssertEqual(run.look(installed: "0.1.1", state: "INSTALLING", isCurrent: true, at: after(301)), .failed)
    }

    func testSignal() {
        func word(_ value: String) -> String { Report.state([#"{"id":"sensor-wifi_signal","value":\#(value),"state":""}"#]).signalWord }
        XCTAssertEqual(word("-50"), "Strong")
        XCTAssertEqual(word("-70"), "Good")
        XCTAssertEqual(word("-79"), "Weak")
        XCTAssertEqual(word("-85"), "Very weak")
        XCTAssertEqual(word("\"nan\""), "Not measured yet")
    }
}

final class ButtonWordsTests: XCTestCase {
    /// As the Hatch comes.
    private let usual: [HatchButton: String] = [
        .tap: "Light On/Off", .doubleTap: "Next Sound", .tripleTap: "Next Color", .hold: "Pause/Resume",
        .nightLight: "Night Light", .arrows: "Toot",
    ]

    func testTheirNamesOnTheHatch() {
        XCTAssertEqual(HatchButton.allCases.map { $0.entity }, [
            "select-ring_tap_action", "select-ring_double_tap_action", "select-ring_triple_tap_action", "select-ring_hold_action",
            "select-nightlight_button_action", "select-connect_button_action",
        ])
    }

    func testTheNight() {
        XCTAssertEqual(ButtonWords.night(usual, isRingAtNight: false),
                       "While the clock is off, only a single tap works, and what turns the clock on again. That way nobody stops the sound by accident at night.")
        XCTAssertEqual(ButtonWords.night(usual, isRingAtNight: true),
                       "The ring does all of this while the clock is off, too. A small hand can change or stop the sound at night with: Double tap, Hold for a second.")
    }

    func testWhatASmallHandReaches() {
        var chosen = usual
        chosen[.tap] = "Everything Off"
        chosen[.arrows] = "Start Bedtime"
        chosen[.hold] = "Wake Up"
        XCTAssertEqual(ButtonWords.reach(chosen, isRingAtNight: false), [.tap, .hold, .arrows], "Start wake-up works in the dark, too")
    }

    func testWords() {
        XCTAssertEqual(ButtonWords.label("Bedtime Sound On/Off"), "Sound on or off")
        XCTAssertEqual(ButtonWords.label("Start Playlist"), "Start Playlist", "A newer firmware's stays as it is")
        XCTAssertEqual(ButtonWords.more(for: ["Nothing", "Everything Off", "Everything Off"]), ["All off stops the sound and turns the light off."])
    }
}

final class PlaylistInASceneTests: XCTestCase {
    /// As the web page writes it, and as this app does: the same names, and never a sound beside a playlist.
    func testToAndFromItsStoredForm() throws {
        let page = #"[{"name":"Story time","volume":30,"list":{"id":"111111111111111111111L","name":"Bedtime Stories"},"clockDisplay":false}]"#
        var kept = KeptOnPhone(items: ["unhatched_scenes": page])
        let online = try XCTUnwrap(kept.scene(named: "Story time"))
        XCTAssertEqual(online.list, HatchScene.List(id: "111111111111111111111L", name: "Bedtime Stories"))
        XCTAssertNil(online.sound)
        XCTAssertEqual(online.summary, "Bedtime Stories at 30%, light stays as it is, clock dark")

        var own = HatchScene(name: "Nap", volume: 20, sound: "Rain")
        own.use(list: HatchScene.List(id: "own-1a2b3c4d", name: "Sleepy"))
        kept.scenes = [online, own]
        XCTAssertEqual(kept.scenes, [online, own])
        let text = try XCTUnwrap(kept.items["unhatched_scenes"])
        let stored = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(text.utf8)) as? [[String: Any]])
        XCTAssertEqual(stored[1]["list"] as? [String: String], ["id": "own-1a2b3c4d", "name": "Sleepy"])
        XCTAssertNil(stored[1]["sound"])
        XCTAssertEqual(stored[1]["volume"] as? Double, 20)
    }

    func testTheChoice() {
        var scene = HatchScene(name: "Test")
        scene.use(list: HatchScene.List(id: "own-1", name: "Sleepy"))
        XCTAssertTrue(scene.plays)
        XCTAssertEqual(scene.volume, 25)
        scene.volume = 12
        scene.use(sound: "Rain")
        XCTAssertNil(scene.list)
        XCTAssertEqual(scene.sound, "Rain")
        XCTAssertEqual(scene.volume, 12, "What was set stays")
        scene.use(sound: "Off")
        XCTAssertFalse(scene.plays)
        scene.use(sound: nil)
        XCTAssertNil(scene.sound)
        XCTAssertNil(scene.volume)
    }

    func testTags() {
        XCTAssertEqual(SoundTag.list(in: SoundTag.of("own-1a2b3c4d")), "own-1a2b3c4d")
        XCTAssertNil(SoundTag.list(in: "Rain"))
    }
}

final class PlaylistAtBedtimeTests: XCTestCase {
    private let state = Report.state([Report.bedtime, Report.wakeTime, Report.schedule, Report.bedtimeSound])
    private let piano = ShelfList(id: "333333333333333333333L", name: "Quiet Piano", detail: "Online")
    private let sleepy = ShelfList(id: "own-1a2b3c4d", name: "Sleepy", detail: "On the Hatch, 3 sounds", isOwn: true, end: .last)

    /// Without them the Hatch would take 0, the whole playlist.
    func testTheMinutesAlwaysGoAlong() {
        XCTAssertEqual(HatchClient.text(of: BedtimeList(id: "own-1a2b3c4d", minutes: 45).form), "do=bedtime&id=own-1a2b3c4d&minutes=45")
        XCTAssertEqual(HatchClient.text(of: BedtimeList(id: "", minutes: 30).form), "do=bedtime&id=&minutes=30")
    }

    func testHowLong() {
        XCTAssertEqual(BedtimeList.lengths(with: 30), [15, 30, 45, 60, 90, 0])
        XCTAssertEqual(BedtimeList.lengths(with: 20), [15, 20, 30, 45, 60, 90, 0])
        XCTAssertEqual(BedtimeList.lengths(with: 0), [15, 30, 45, 60, 90, 0])
    }

    /// 19:30 is minute 1170.
    func testWhatPlaysWhen() {
        func sound(_ list: ShelfList, _ minutes: Int, _ minute: Int) -> String {
            state.with(list, minutes: minutes, at: minute).value(ID.bedtimeSound)
        }
        XCTAssertEqual(sound(piano, 30, 1172), "Quiet Piano")
        XCTAssertEqual(sound(piano, 30, 1185), "Quiet Piano, then Water")
        XCTAssertEqual(sound(piano, 30, 1200), "Water")
        XCTAssertEqual(sound(piano, 30, 60), "Water", "After midnight")
        XCTAssertEqual(sound(piano, 0, 60), "Quiet Piano, then Water")
        XCTAssertEqual(sound(sleepy, 0, 60), "Sleepy", "Its last sound stays on")
        XCTAssertTrue(state.with(piano, minutes: 30, at: 1172).plan(at: 1172).contains("Quiet Piano starts"))
    }

    func testTheSummary() {
        let whole = state.schedulePoints(with: sleepy, minutes: 0)
        XCTAssertTrue(whole[0].hasSuffix("Sleepy plays until wake-up time."), whole[0])
        let half = state.schedulePoints(with: piano, minutes: 30)
        XCTAssertTrue(half[0].hasSuffix("Quiet Piano plays for 30 minutes."), half[0])
        XCTAssertEqual(half[1], "The story or song that is on may finish, then your sound takes over.")
        XCTAssertTrue(half.contains("If it can't start, your sound starts instead."))
        XCTAssertGreaterThan(state.schedulePoints.count, 1)
    }

    /// An own playlist says itself how long each sound plays. The others have hours.
    func testHowLongAListPlaysAtFirst() {
        XCTAssertEqual(BedtimeList.minutes(for: sleepy, now: 30), 0)
        XCTAssertEqual(BedtimeList.minutes(for: piano, now: 0), 30)
        XCTAssertEqual(BedtimeList.minutes(for: piano, now: 45), 45)
        XCTAssertEqual(BedtimeList.minutes(for: ShelfList(id: "pack-tales", name: "Tales", detail: "", isOwn: true, isPack: true), now: nil), 30)
        XCTAssertEqual(BedtimeList.minutes(for: nil, now: 45), 45, "No list: what is set stays")
    }
}

final class CardTests: XCTestCase {
    func testCopying() {
        XCTAssertEqual(MusicWords.copying("idle"), "")
        XCTAssertEqual(MusicWords.copying("syncing 3/40"), "Copying file 3 of 40...")
        XCTAssertEqual(MusicWords.copying("done: 40/40"), "All 40 files are on the card.")
        XCTAssertEqual(MusicWords.copying("done: 39/40, 1 failed"), "39 of 40 files are on the card. Try again for the rest.")
        XCTAssertEqual(MusicWords.copying("stopped: 3/40"), "Stopped. 3 of 40 files are on the card.")
    }
}
