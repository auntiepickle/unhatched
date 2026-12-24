import SwiftUI
import UIKit
import XCTest
@testable import Unhatched

final class SoundKindTests: XCTestCase {
    func testWordsInAName() {
        let known: [(String, SoundKind)] = [
            ("Rain", .rain), ("Rain on the car", .rain), ("rain_on_a_tent-2", .rain), ("Wind chimes", .chimes), ("Wind", .wind),
            ("Thunder and wind", .thunder), ("Hair dryer", .hairdryer), ("Dryer", .laundry), ("Loud fan noise", .fan), ("Brown Noise", .noise),
            ("Forest lake", .water), ("Forest waterfall", .waterfall), ("Mountain stream", .river), ("Campfire by the lake", .fire),
            ("Sand storm", .wind), ("Old clock chimes", .clock), ("Train to the sea", .ocean), ("Training", .other), ("Track 07", .other), ("", .other),
            ("Rock-a-bye baby", .lullaby), ("Air conditioner", .fan), ("Distance waves", .beach), ("Rain on a music box", .rain), ("Coffee, people", .crowd),
        ]
        for (name, kind) in known { XCTAssertEqual(SoundKind(of: name), kind, name) }
    }

    func testEachKindHasItsPictures() {
        for kind in SoundKind.allCases {
            XCTAssertNotNil(UIImage(named: "Sounds/\(kind.rawValue)"), kind.rawValue)
            XCTAssertNotNil(UIImage(named: "Sounds/\(kind.rawValue)-small"), kind.rawValue)
        }
    }

    private let many = ["Off", "Water", "White Noise", "Ocean", "Rain", "Wind", "Crickets", "Heartbeat", "Birds", "Twinkle", "Alarm Beep",
                        "Zen Alarm", "Brown Noise", "Heavy Rain", "Thunderstorm", "Fan", "Loud Fan Noise", "Singing Bowl", "Campfire", "Track 07"]

    func testGroupsComeFromTheNames() {
        let groups = SoundGroup.offered(many)
        XCTAssertEqual(groups.first?.sounds, ["Water", "White Noise", "Rain", "Ocean", "Heartbeat", "Fan", "Wind", "Crickets", "Birds", "Twinkle"])
        func sounds(_ name: String) -> [String]? { groups.first { $0.name == name }?.sounds }
        XCTAssertEqual(sounds("Rain and storms"), ["Rain", "Heavy Rain", "Thunderstorm"])
        XCTAssertEqual(sounds("Fans and machines"), ["Fan", "Loud Fan Noise"])
        XCTAssertEqual(sounds("Alarms"), ["Alarm Beep", "Zen Alarm"])
        XCTAssertEqual(sounds("More"), ["Track 07"])
        XCTAssertNil(sounds("Wind and snow")?.first { $0 != "Wind" })
        // Each sound is in one group, and none is lost.
        XCTAssertEqual(groups.dropFirst().flatMap(\.sounds).sorted(), many.filter { $0 != "Off" }.sorted())
    }

    /// A list asks for all of them whenever it is drawn, and it is drawn often.
    func testManySoundsAreSortedAtOnce() {
        let names = (0..<150).map { "\(["Rain on the roof of the car", "Track", "Old clock chimes", "Cafe by the sea"][$0 % 4]) \($0)" }
        let start = Date.now
        XCTAssertEqual(SoundGroup.offered(names).dropFirst().flatMap(\.sounds).count, names.count)
        let took = Date.now.timeIntervalSince(start)
        print("150 sounds sorted in \(took) s")
        XCTAssertLessThan(took, 0.1)
    }

    func testSiriFindsASoundLikeIt() {
        XCTAssertEqual(SoundKind.nearest(to: "White Noise", in: ["Off", "Soft noise", "white noise"]), "white noise")
        XCTAssertEqual(SoundKind.nearest(to: "Rain", in: ["Off", "Track 07", "Rain on a tent"]), "Rain on a tent")
        XCTAssertEqual(SoundKind.nearest(to: "Rain", in: []), "Rain")
    }

    func testAFewSoundsNeedNoGroups() {
        XCTAssertEqual(SoundGroup.offered(["Off", "Water", "Rain"]).map(\.sounds), [["Water", "Rain"]])
        XCTAssertTrue(SoundGroup.offered(["Off"]).isEmpty)
        XCTAssertFalse(OwnPlaylist.offered(many).contains { $0.name == SoundGroup.alarms })
    }
}
