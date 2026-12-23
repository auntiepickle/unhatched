import SwiftUI
import XCTest
@testable import Unhatched

final class LampPackTests: XCTestCase {
    private func file() throws -> Data {
        try Data(contentsOf: XCTUnwrap(Bundle.main.url(forResource: "lamp", withExtension: "pack")))
    }

    /// The file is in the app, and it is what the renderer expects.
    func testThePackInTheApp() throws {
        let pack = try XCTUnwrap(LampPack(file()))
        for layer in LampPack.Layer.allCases {
            let picture = try XCTUnwrap(pack.pixels(layer), layer.rawValue)
            XCTAssertEqual(picture.bytes.count, picture.width * picture.height * 4)
            XCTAssertTrue(picture.bytes.contains { $0 != 0 }, layer.rawValue)
        }
        let places = pack.wrap().places
        XCTAssertEqual(places.count, LampPack.width * LampPack.Wrap.height)
        // In the middle of the base the band's front is in front, and at the picture's edge there is no band.
        var front: [Float] = []
        for line in 0..<LampPack.Wrap.height {
            let place = places[line * LampPack.width + LampPack.width / 2]
            if place.y >= 0 { front.append(place.x) }
            XCTAssertEqual(places[line * LampPack.width].y, -1)
        }
        XCTAssertGreaterThan(front.count, 80)
        XCTAssertTrue(front.allSatisfy { abs($0) < 12 })
    }

    func testTheShaderCompiles() throws {
        let pack = try XCTUnwrap(LampPack(file()))
        XCTAssertNotNil(LampRenderer(pack: pack))
    }

    func testABrokenFile() throws {
        XCTAssertNil(LampPack(Data()))
        XCTAssertNil(LampPack(Data([4, 0, 0, 0, 1, 2, 3, 4, 5])))
        XCTAssertNil(LampPack(Data(try file().prefix(5000))))
    }
}

final class ClockFaceTests: XCTestCase {
    func testTime() {
        XCTAssertEqual(ClockFace.time(19 * 60 + 42), ClockFace.word(" 742", hasColon: true))
        XCTAssertEqual(ClockFace.time(19 * 60 + 42).digits, [0x00, 0x07, 0x66, 0x5B])
        XCTAssertEqual(ClockFace.time(5), ClockFace.word("1205", hasColon: true))
    }

    func testPictures() {
        XCTAssertEqual(ClockFace.read("00390F20:/1800;ff/3;08080808/10"), [
            ClockFrame(digits: [0x00, 0x39, 0x0F, 0x20], hasColon: true, milliseconds: 1800),
            ClockFrame(digits: [8, 8, 8, 8], milliseconds: 60),
        ])
        for face in FaceGroup.all.flatMap({ $0.faces }) where !FaceGroup.needWords.contains(face) && face != "Clock" {
            let frames = ClockFace.frames(face, text: "", stepMilliseconds: 350, art: "", look: "", isSounding: false)
            XCTAssertGreaterThan(frames.count, 1, face)
        }
    }

    func testMovingText() {
        let frames = ClockFace.frames("Ticker", text: "HI", stepMilliseconds: 200, art: "", look: "", isSounding: false)
        XCTAssertEqual(frames.count, 6)
        XCTAssertEqual(frames[4].digits, ClockFace.word("HI  ").digits)
        XCTAssertEqual(frames[0].milliseconds, 200)
    }

    func testTheBandHasLight() {
        let dark = ClockStrip.pixels(.blank), lit = ClockStrip.pixels(ClockFace.word("8888", hasColon: true))
        XCTAssertEqual(dark.count, ClockStrip.width * ClockStrip.height)
        XCTAssertFalse(dark.contains { $0 > 0 })
        XCTAssertGreaterThan(lit.filter { $0 > 200 }.count, 2000)
    }
}

final class LampMotionTests: XCTestCase {
    private func settled(_ start: LampMotion) -> LampMotion {
        var motion = start
        for _ in 0..<2000 where motion.isMoving { motion.advance(milliseconds: 16, still: false) }
        return motion
    }

    func testItFadesAndComesToRest() {
        var motion = LampMotion()
        let light = LampLight(isOn: true, level: 0.5, colour: RGB(r: 255, g: 77, b: 140))
        motion.want = LampMotion.Look(light: light, isNight: false, before: LampMotion.Look())
        motion.advance(milliseconds: 16, still: false)
        XCTAssertGreaterThan(motion.show.lit, 0)
        XCTAssertLessThan(motion.show.lit, 1)
        let end = settled(motion)
        XCTAssertFalse(end.isMoving)
        XCTAssertEqual(end.show, motion.want)
    }

    func testReduceMotion() {
        var motion = LampMotion()
        motion.appear(still: true)
        XCTAssertEqual(motion.turn, 0)
        motion.want = LampMotion.Look(light: LampLight(isOn: true, level: 1), isNight: false, before: LampMotion.Look())
        motion.drag(by: 30)
        motion.advance(milliseconds: 16, still: true)
        XCTAssertFalse(motion.isMoving)
        XCTAssertEqual(motion.turn, 30)
    }

    func testItSettlesOnTheFront() {
        var motion = LampMotion()
        motion.appear(still: false)
        motion = settled(motion)
        XCTAssertEqual(motion.angle, 0, accuracy: 0.2)
        motion.drag(by: 375)
        motion.letGo(speed: 0, still: false)
        motion = settled(motion)
        XCTAssertEqual(motion.angle, 0, accuracy: 0.2)
        motion.drag(by: 90)
        motion.letGo(speed: 0, still: false)
        XCTAssertEqual(settled(motion).angle, 90, accuracy: 0.5, "Further round it stays where it was put")
    }

    func testADimLampStandsInADarkRoom() {
        let before = LampMotion.Look()
        let dim = LampMotion.Look(light: LampLight(isOn: true, level: 0.05), isNight: false, before: before)
        let night = LampMotion.Look(light: LampLight(), isNight: true, before: before)
        let day = LampMotion.Look(light: LampLight(), isNight: false, before: before)
        XCTAssertLessThan(dim.room, 0.35)
        XCTAssertLessThan(night.room, 0.35)
        XCTAssertGreaterThan(day.room, 0.8)
    }
}

final class LampClockTests: XCTestCase {
    private func state(_ reports: [String]) -> HatchState {
        var state = HatchState()
        for report in reports { _ = state.take(report) }
        return state
    }

    func testWhatTheClockShows() {
        let on = #"{"id":"switch-clock_display","name_id":"switch/Clock Display","value":true,"state":"ON"}"#
        let moon = #"{"id":"select-display","name_id":"select/Display","value":"Moon","state":"Moon"}"#
        XCTAssertEqual(state([]).lampClock(at: 60, knowsTime: true).face, .off)
        XCTAssertEqual(state([on]).lampClock(at: 60, knowsTime: true).frames, [ClockFace.word(" 100", hasColon: true)])
        XCTAssertEqual(state([on]).lampClock(at: 60, knowsTime: false).face, .unknown, "It does not pretend to know")
        let picture = state([on, moon]).lampClock(at: 60, knowsTime: true)
        XCTAssertGreaterThan(picture.frames.count, 1)
        XCTAssertEqual(picture, state([on, moon]).lampClock(at: 61, knowsTime: true), "The picture does not start again every minute")
    }
}

final class LampPlaceTests: XCTestCase {
    private let rooms = [CGSize(width: 335, height: 420), CGSize(width: 400, height: 900), CGSize(width: 360, height: 300),
                         CGSize(width: 800, height: 260), CGSize(width: 120, height: 120)]

    func testItFits() {
        for room in rooms {
            let lamp = LampPlace.fit(in: room)
            XCTAssertTrue(CGRect(origin: .zero, size: room).insetBy(dx: -0.01, dy: -0.01).contains(lamp), "\(lamp) in \(room)")
            XCTAssertEqual(lamp.height / lamp.width, LampPlace.ratio, accuracy: 0.001)
            XCTAssertTrue(abs(lamp.width - room.width) < 0.01 || abs(lamp.height - room.height) < 0.01, "As large as it can be")
            XCTAssertTrue(LampPlace.picture(of: lamp).contains(lamp))
        }
        XCTAssertEqual(LampPlace.fit(in: .zero).height, 0)
    }

    func testTheClockCanBeTouched() {
        for room in rooms {
            let lamp = LampPlace.fit(in: room), clock = LampPlace.clock(of: lamp)
            XCTAssertGreaterThanOrEqual(clock.width, 44)
            XCTAssertGreaterThanOrEqual(clock.height, 44)
            XCTAssertEqual(clock.midX, lamp.midX, accuracy: 0.01)
            XCTAssertTrue(LampPlace.touch(of: lamp).contains(clock))
        }
    }

    /// A finger that goes from the middle to the edge turns it by one radian.
    func testTheFrontStaysUnderTheFinger() {
        let lamp = CGRect(x: 0, y: 0, width: 200, height: 331)
        XCTAssertEqual(LampPlace.degrees(100, on: lamp), 57.3, accuracy: 0.1)
        XCTAssertEqual(LampPlace.degrees(-50, on: lamp), -28.6, accuracy: 0.1)
    }
}
