import XCTest
@testable import Unhatched

/// The demo has to answer like a Hatch: the app's own state and playlists read it.
@MainActor
final class DemoHatchTests: XCTestCase {
    private final class Clock: @unchecked Sendable {
        private let lock = NSLock()
        private var date = Date(timeIntervalSince1970: 1_800_000_000)
        var now: Date { lock.withLock { date } }
        func pass(_ seconds: TimeInterval) { lock.withLock { date = date.addingTimeInterval(seconds) } }
    }

    /// What a new listener is told.
    private func state(of demo: DemoHatch) async -> HatchState {
        var state = HatchState()
        for await signal in demo.events() {
            guard case .events(let events) = signal else { continue }
            for event in events where event.name == "state" { _ = state.take(event.data) }
            break
        }
        return state
    }

    private func lists(_ demo: DemoHatch, _ form: [(String, String)] = []) async throws -> ShelfReply {
        let answer = try await demo.ask(form.isEmpty ? "GET" : "POST", "/playlists", form: form)
        XCTAssertEqual(answer.code, 200)
        return try JSONDecoder().decode(ShelfReply.self, from: answer.data)
    }

    func testItReportsWhatTheAppNeeds() async {
        let state = await self.state(of: DemoHatch())
        XCTAssertTrue(state.isKnown)
        XCTAssertNil(state.nowPlaying)
        for id in [ID.volume, ID.clock, ID.face, ID.schedule, ID.bedtime, ID.wakeTime, ID.bedtimeLight, ID.bedtimeSound, ID.timer, ID.stopSound, ID.zone] {
            XCTAssertTrue(state.has(id), id)
        }
        XCTAssertEqual(state.zoneQuestion(phone: ZoneRule.text(for: .current)), .none)
    }

    func testItObeys() async throws {
        let demo = DemoHatch()
        try await demo.post(Command.sound("White noise").path)
        try await demo.post(Command.volume(12).path)
        try await demo.post(Command.clock(false).path)
        try await demo.post(Command.lightOff.path)
        var state = await self.state(of: demo)
        XCTAssertEqual(state.nowPlaying?.name, "White noise")
        XCTAssertEqual(state.number(ID.volume), 12)
        XCTAssertEqual(state[ID.clock]?.state, "OFF")
        XCTAssertEqual(state[ID.light]?.light?.isOn, false)

        try await demo.post(Command.startBedtime.path)
        state = await self.state(of: demo)
        XCTAssertEqual(state.nowPlaying?.name, "Rain")
        XCTAssertEqual(state[ID.light]?.light?.colour, RGB(hex: "ff4d8c"))
        try await demo.post(Command.stop.path)
        state = await self.state(of: demo)
        XCTAssertNil(state.nowPlaying)
    }

    func testItsPlaylists() async throws {
        let clock = Clock(), demo = DemoHatch(clock: { clock.now })
        let first = try await lists(demo).own?.first
        let id = try XCTUnwrap(first?.id)
        var reply = try await lists(demo, [("do", "play"), ("id", id), ("n", "0")])
        XCTAssertEqual(reply.now, id)
        XCTAssertEqual(reply.at?.id, "Lullaby")
        XCTAssertEqual(reply.at?.left, 600)

        clock.pass(601)                                     // the next row by itself
        reply = try await lists(demo)
        XCTAssertEqual(reply.at?.id, "Rain")
        reply = try await lists(demo, [("do", "pause")])
        XCTAssertEqual(reply.paused, true)
        clock.pass(5000)
        reply = try await lists(demo, [("do", "resume")])
        XCTAssertEqual(reply.at?.id, "Rain")
        XCTAssertEqual(reply.at?.left, 1800)

        let new = OwnPlaylist(id: nil, name: "Mine", rows: [OwnPlaylist.row("Ocean"), OwnPlaylist.row("White noise")])
        reply = try await lists(demo, new.form)
        XCTAssertEqual(reply.own?.last?.name, "Mine")
        XCTAssertEqual(reply.own?.last?.n, 2)
        try await demo.post(Command.sound("Wind").path)     // another sound ends the list
        reply = try await lists(demo)
        XCTAssertEqual(reply.now, "")
    }

    func testNobodyTypesItsAddress() {
        XCTAssertNotEqual(HatchAddress(typed: "demo"), .demo)
        XCTAssertNotEqual(HatchAddress(typed: "demo:1"), .demo)
    }
}
