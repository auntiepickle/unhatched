import SwiftUI
import XCTest
@testable import Unhatched

/// The lamp and the page in the windows of the iPhones that there are. The bars are as large as in the screenshots.
final class PoseTests: XCTestCase {
    private struct Phone {
        let name: String
        let room: Pose.Room

        init(_ name: String, _ width: CGFloat, _ height: CGFloat, _ bars: EdgeInsets) {
            self.name = name
            room = Pose.Room(window: CGSize(width: width, height: height),
                             free: CGRect(x: bars.leading, y: bars.top, width: width - bars.leading - bars.trailing,
                                          height: height - bars.top - bars.bottom))
        }

        var pose: Pose { Pose(room) }
    }

    private let phones = [
        Phone("SE", 375, 667, EdgeInsets(top: 64, leading: 0, bottom: 49, trailing: 0)),
        Phone("SE sideways", 667, 375, EdgeInsets(top: 44, leading: 0, bottom: 0, trailing: 0)),
        Phone("Pro Max", 440, 956, EdgeInsets(top: 116, leading: 0, bottom: 83, trailing: 0)),
        Phone("iPhone sideways", 844, 390, EdgeInsets(top: 50, leading: 59, bottom: 21, trailing: 59)),
        Phone("Duo closed", 466, 678, EdgeInsets(top: 20, leading: 0, bottom: 30, trailing: 64)),
        Phone("Duo closed sideways", 678, 466, EdgeInsets(top: 20, leading: 0, bottom: 21, trailing: 64)),
        Phone("Duo open", 951, 669, EdgeInsets(top: 20, leading: 0, bottom: 30, trailing: 64)),
        Phone("Duo open upright", 669, 951, EdgeInsets(top: 100, leading: 0, bottom: 83, trailing: 0)),
    ]

    private let moments: [Pose.Moment] = [.rest, .panel, .screen(withLamp: true), .screen(withLamp: false)]
    /// Nothing measured yet, a usual panel, and the largest text.
    private let needs: [CGFloat] = [0, 44, 310, 900]

    @MainActor
    func testLampAndPageNeverOverlap() {
        for phone in phones {
            let pose = phone.pose
            for moment in moments where pose.isLampSeen(moment) {
                for need in needs {
                    let lamp = pose.lamp(moment, need: need), page = pose.page(moment, need: need), what = "\(phone.name), \(moment), \(need)"
                    XCTAssertGreaterThanOrEqual(lamp.height, Pose.smallestLamp - 0.01, what)
                    XCTAssertEqual(lamp.height / lamp.width, LampPlace.ratio, accuracy: 0.001, what)
                    XCTAssertTrue(pose.free.insetBy(dx: -0.01, dy: -0.01).contains(lamp), "\(what): the lamp is off the bars")
                    XCTAssertTrue(pose.free.insetBy(dx: -0.01, dy: -0.01).contains(page), "\(what): the page is off the bars")
                    XCTAssertFalse(lamp.intersects(page), what)
                    XCTAssertGreaterThanOrEqual(page.height, 40, what)
                    XCTAssertGreaterThanOrEqual(page.width, 260, what)
                }
            }
        }
    }

    @MainActor
    func testNothingToTapNearTheFold() throws {
        for phone in phones where phone.name.hasPrefix("Duo open") {
            let pose = phone.pose, fold = try XCTUnwrap(pose.fold, phone.name)
            for moment in moments where moment != .rest {
                let page = pose.page(moment, need: 310), lamp = pose.lamp(moment, need: 310)
                XCTAssertGreaterThanOrEqual(pose.isWide ? page.minX - fold.maxX : page.minY - fold.maxY, 20, "\(phone.name), \(moment)")
                XCTAssertGreaterThanOrEqual(pose.isWide ? fold.minX - lamp.maxX : fold.minY - lamp.maxY, 20, "\(phone.name), \(moment)")
            }
        }
        for phone in phones where !phone.name.hasPrefix("Duo open") { XCTAssertNil(phone.pose.fold, phone.name) }
    }

    /// iOS knows better where it folds than the middle of the window.
    @MainActor
    func testTheFoldThatIOSReports() {
        let window = CGSize(width: 951, height: 669), free = CGRect(x: 0, y: 20, width: 887, height: 619)
        let pose = Pose(Pose.Room(window: window, free: free, folds: [CGRect(x: 460, y: 0, width: 20, height: 669)]))
        XCTAssertEqual(pose.page(.panel).minX, 500, accuracy: 0.01)
        XCTAssertLessThanOrEqual(pose.lamp(.panel).maxX, 440)
    }

    @MainActor
    func testSidewaysTheLampStays() {
        for phone in phones where phone.pose.isWide {
            let places = moments.flatMap { moment in needs.map { phone.pose.lamp(moment, need: $0) } }
            XCTAssertTrue(places.allSatisfy { $0 == places[0] }, phone.name)
        }
    }

    /// Lists hide it on an upright iPhone, and get all of the page.
    @MainActor
    func testAListOnAnUprightPhone() {
        let pose = phones[2].pose
        XCTAssertFalse(pose.isLampSeen(.screen(withLamp: false)))
        XCTAssertEqual(pose.padding(.screen(withLamp: false)), EdgeInsets())
        XCTAssertTrue(phones[3].pose.isLampSeen(.screen(withLamp: false)), "Sideways there is room beside it")
    }

    /// The phone was turned while a screen was open: until the page has said how much room it has now, what it said before
    /// must not count.
    @MainActor
    func testTurnedAMomentAgo() {
        let before = phones[2].room, now = CGSize(width: 956, height: 440)
        let insets = EdgeInsets(top: 0, leading: 62, bottom: 21, trailing: 62)
        let pose = Pose(window: now, insets: insets, column: nil, room: before)
        XCTAssertEqual(pose.window, now)
        let lamp = pose.lamp(.screen(withLamp: false))
        XCTAssertTrue(CGRect(origin: .zero, size: now).contains(lamp))
        XCTAssertGreaterThanOrEqual(lamp.height, Pose.smallestLamp)
        XCTAssertGreaterThanOrEqual(lamp.minX, 62)

        XCTAssertEqual(Pose(window: before.window, insets: insets, column: nil, room: before), Pose(before), "What fits counts")
        let column = Pose(window: CGSize(width: 466, height: 678), insets: EdgeInsets(), column: .leading, room: nil)
        XCTAssertGreaterThanOrEqual(column.lamp(.rest).minX, 64, "Off the side column")
    }

    @MainActor
    func testNoWindowYet() {
        let pose = Pose(window: .zero, insets: EdgeInsets(), column: nil, room: nil)
        XCTAssertEqual(pose.lamp(.rest), .zero)
    }
}

/// Measuring has to come to an end, whatever iOS answers.
@MainActor
final class RoomMemoryTests: XCTestCase {
    private func room(_ height: CGFloat, top: CGFloat = 82) -> Pose.Room {
        Pose.Room(window: CGSize(width: 466, height: 678), free: CGRect(x: 0, y: top, width: 382, height: height))
    }

    func testTheSameRoomIsToldOnce() {
        let memory = RoomMemory()
        XCTAssertNotNil(memory.take(room(562), at: 0))
        XCTAssertNil(memory.take(room(562), at: 1))
        XCTAssertNil(memory.take(room(562.3), at: 2), "Rounding is no change")
        XCTAssertNotNil(memory.take(room(500), at: 3))
        XCTAssertNotNil(memory.take(room(562), at: 6), "Back again later is a change")
    }

    func testToAndFroEndsWithTheSmallerOne() {
        for first in [CGFloat(562), 500] {
            let memory = RoomMemory()
            var last: Pose.Room?, told = 0
            for step in 0..<200 {
                let height: CGFloat = step.isMultiple(of: 2) ? first : 1062 - first
                if let new = memory.take(room(height), at: Double(step) / 1000) { last = new; told += 1 }
            }
            XCTAssertLessThanOrEqual(told, 6)
            XCTAssertEqual(last?.free.height, 500)
        }
    }

    func testWhatIsNoNumberIsLeftOut() {
        let memory = RoomMemory()
        XCTAssertNil(memory.take(room(.nan), at: 0))
        XCTAssertNil(memory.take(Pose.Room(window: .zero, free: .zero), at: 0))
        XCTAssertNotNil(memory.take(room(562), at: 0))
    }
}
