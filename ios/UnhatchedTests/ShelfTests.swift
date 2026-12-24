import XCTest
@testable import Unhatched

// The playlists without a network. The answers are the stand-in's (tests/webui/standin.py), old and new.

private let stories = "111111111111111111111L", piano = "333333333333333333333L"

private enum Answer {
    static let lists = #""lists":[{"id":"111111111111111111111L","name":"Hatch: Bedtime Stories","image":"","auto":true},{"id":"333333333333333333333L","name":"Quiet Piano","image":"0123456789abcdef0123456789abcdef01234567"}]"#
    static let own = #""ownMax":12,"own":[{"id":"own-1a2b3c4d","name":"Sleepy","n":3,"end":"last"}]"#

    static func old(state: String = "", now: String = "") -> String {
        #"{"login":true,"state":"\#(state)","now":"\#(now)","bedtime":"","minutes":30,"max":24,\#(lists)}"#
    }

    static func new(state: String = "", now: String = "", paused: Bool = false, last: Bool = false, at: String = "null") -> String {
        #"{"login":true,"state":"\#(state)","now":"\#(now)","bedtime":"","minutes":30,"max":24,\#(lists),"paused":\#(paused),"last":\#(last),"at":\#(at),\#(own)}"#
    }

    static let sleepy = #"{"id":"own-1a2b3c4d","state":"ready","tracks":[{"name":"Brahms","min":0},{"name":"Rain","min":30},{"name":"Water","min":30}]}"#
    static let songs = #"{"id":"333333333333333333333L","state":"ready","tracks":[{"id":"track:a","name":"One","by":"Somebody","s":190},{"id":"track:b","name":"Two","by":"Somebody","s":61}]}"#
}

private enum Report {
    static let all = [
        #"{"name_id":"light/Light","id":"light-light","value":"OFF","state":"OFF","brightness":0}"#,
        #"{"name_id":"select/Sound","id":"select-sound","value":"Off","state":"Off","option":["Off","Water","Rain","Brahms"]}"#,
        #"{"name_id":"number/Volume","id":"number-volume","min_value":"0","max_value":"100","value":"40","state":"40 %"}"#,
        #"{"name_id":"switch/Clock Display","id":"switch-clock_display","value":true,"state":"ON"}"#,
        #"{"name_id":"text_sensor/Now Playing","id":"text_sensor-now_playing","value":"idle","state":"idle"}"#,
        #"{"name_id":"button/Stop Sound","id":"button-stop_sound"}"#,
        #"{"name_id":"time/Bedtime","id":"time-bedtime","value":"19:30:00","state":"19:30:00"}"#,
        #"{"name_id":"time/Wake Time","id":"time-wake_time","value":"06:30:00","state":"06:30:00"}"#,
        #"{"name_id":"number/Bedtime Volume","id":"number-bedtime_volume","min_value":"1","max_value":"100","value":"25","state":"25 %"}"#,
    ]
    static let clockOff = #"{"id":"switch-clock_display","value":false,"state":"OFF"}"#

    static func sound(_ name: String) -> String { #"{"id":"select-sound","value":"\#(name)","state":"\#(name)"}"# }
    static func playing(_ text: String) -> String { #"{"id":"text_sensor-now_playing","value":"\#(text)","state":"\#(text)"}"# }
}

/// Takes the device's own commands. Its stream says nothing: the tests hand the reports over.
private final class QuietHatch: Transport, @unchecked Sendable {
    private let lock = NSLock()
    private var paths: [String] = []

    var posts: [String] { lock.withLock { paths } }
    func events() -> AsyncStream<StreamSignal> { AsyncStream { _ in } }
    func post(_ path: String) async throws { lock.withLock { paths.append(path) } }
}

/// Answers what a test has laid out for a request: "GET /playlists", or the beginning of a form.
private final class FakeWay: ShelfWay, @unchecked Sendable {
    private let lock = NSLock()
    private var answers: [String: HatchAnswer] = [:]
    private var requests: [String] = []
    private var open = 0
    private var mostOpen = 0

    var asked: [String] { lock.withLock { requests } }
    var posts: [String] { asked.filter { $0.hasPrefix("do=") } }
    /// How many requests were on their way at the same time.
    var most: Int { lock.withLock { mostOpen } }

    func set(_ request: String, _ text: String, code: Int = 200) {
        lock.withLock { answers[request] = HatchAnswer(code: code, data: Data(text.utf8)) }
    }

    func ask(_ method: String, _ path: String, form: [(String, String)]) async throws -> HatchAnswer {
        let request = method == "GET" ? "GET " + path : HatchClient.text(of: form)
        lock.withLock {
            requests.append(request)
            open += 1
            mostOpen = max(mostOpen, open)
        }
        try? await Task.sleep(for: .milliseconds(5))
        let answer = lock.withLock { () -> HatchAnswer? in
            open -= 1
            let known = answers.keys.filter { request.hasPrefix($0) }.max { $0.count < $1.count }
            return known.flatMap { answers[$0] }
        }
        guard let answer else { throw HatchError.unreachable }
        return answer
    }
}

final class ShelfReplyTests: XCTestCase {
    private func decode(_ text: String) throws -> ShelfReply { try JSONDecoder().decode(ShelfReply.self, from: Data(text.utf8)) }

    func testTodaysReply() throws {
        let reply = try decode(Answer.old(now: stories))
        XCTAssertNil(reply.paused)
        XCTAssertNil(reply.at)
        XCTAssertNil(reply.own)
        XCTAssertEqual(reply.lists.map { $0.title }, ["Bedtime Stories", "Quiet Piano"])
        XCTAssertNil(reply.lists[0].cover(from: Source.sample))
        XCTAssertEqual(reply.lists[1].cover(from: Source.sample)?.absoluteString, "https://pictures.example.org/0123456789abcdef0123456789abcdef01234567")
    }

    func testTheNewReply() throws {
        let reply = try decode(Answer.new(now: piano, at: #"{"n":1,"id":"track:b","left":1080}"#))
        XCTAssertEqual(reply.paused, false)
        XCTAssertEqual(reply.at, ShelfReply.Place(n: 1, id: "track:b", left: 1080))
        XCTAssertEqual(reply.own?.first?.n, 3)
        XCTAssertNil(try decode(Answer.new()).at, "Nothing plays")
    }

    /// Pictures come from the internet by https, and from nowhere else.
    func testCovers() {
        func cover(_ image: String) -> URL? { ShelfReply.Online(id: "a", name: "A", image: image).cover(from: nil) }
        XCTAssertNotNil(cover("https://example.com/a.jpg"))
        XCTAssertNil(cover("http://example.com/a.jpg"))
        XCTAssertNil(cover("file:///etc/hosts"))
        XCTAssertNil(cover("abc"))
    }

    func testEveryStateHasItsWords() {
        let bedtime: (ShelfState) -> String = { $0.words(list: "Bedtime") }
        for state in ShelfState.allCases { XCTAssertFalse(bedtime(state).isEmpty, state.rawValue) }
        XCTAssertEqual(bedtime(.idle), "Not playing. Choose a sound or a playlist.")
        XCTAssertEqual(bedtime(.connecting), "Starting Bedtime. This can take half a minute.")
        XCTAssertEqual(bedtime(.playing), "From Bedtime")
        XCTAssertEqual(ShelfState.playing.words(sound: "Rain", minutesLeft: 18), "Rain, 18 min left")
        XCTAssertEqual(ShelfState.playing.words(sound: "Rain"), "Rain, until you stop it")
        XCTAssertEqual(bedtime(.ended), "Bedtime is over.")
        XCTAssertEqual(bedtime(.empty), "Bedtime has no songs.")
        XCTAssertEqual(ShelfState.missing.words(sound: "Rain"), "Rain isn't on this Hatch. The next one plays.")
        XCTAssertEqual(ShelfState.fallback.words(list: "Bedtime", sound: "Water"), "Bedtime couldn't start, so Water is playing.")
        XCTAssertTrue(ShelfState.noLogin.words().contains("Settings"))
        XCTAssertEqual(bedtime(ShelfState(text: "something new")), "The Hatch couldn't start Bedtime. Try again.")
    }
}

final class OwnPlaylistTests: XCTestCase {
    private typealias Row = OwnPlaylist.Row

    func testTheForm() {
        let list = OwnPlaylist(id: nil, name: " Sleepy & warm ", rows: [Row(sound: "Brahms", minutes: 0), Row(sound: "White Noise", minutes: 30)])
        XCTAssertEqual(HatchClient.text(of: list.form), "do=save&id=&name=Sleepy+%26+warm&end=last&list=0~s~Brahms*30~s~White+Noise")
    }

    /// The Hatch refuses more than 2,048 bytes.
    func testTheLongestFormIsShortEnough() {
        let longest = "Breathing With Light No Count"
        let family = String(repeating: "\u{1F468}\u{200D}\u{1F469}\u{200D}\u{1F467}", count: 30)
        for name in [String(repeating: "\u{e4}", count: 30), family] {
            let list = OwnPlaylist(id: "own-1a2b3c4d", name: name, rows: Array(repeating: Row(sound: longest, minutes: 90), count: OwnPlaylist.most), end: .again)
            XCTAssertLessThan(HatchClient.text(of: list.form).utf8.count, 1400)
            XCTAssertFalse(OwnPlaylist.fitted(name).isEmpty)
        }
    }

    func testTheSummary() {
        var list = OwnPlaylist(id: nil, name: "", rows: [Row(sound: "Brahms", minutes: 0), Row(sound: "Rain", minutes: 30)])
        XCTAssertEqual(list.summary, "Brahms once, then Rain until you stop it.")
        list.end = .stop
        XCTAssertEqual(list.summary, "Brahms once, then Rain 30 min, then quiet.")
        list.end = .again
        XCTAssertEqual(list.summary, "Brahms once, then Rain 30 min, then all of it again.")
        list.rows += [Row(sound: "Ocean", minutes: 5), Row(sound: "Water", minutes: 5)]
        list.end = .last
        XCTAssertEqual(list.summary, "Brahms once, then 2 more, then Water until you stop it.")
    }

    func testOnlyMelodiesPlayOnceAndNoAlarms() {
        XCTAssertEqual(OwnPlaylist.lengths(of: "Twinkle").first, 0)
        XCTAssertEqual(OwnPlaylist.lengths(of: "Rain").first, 5)
        XCTAssertEqual(OwnPlaylist.row("Rain").minutes, 30)
        let offered = OwnPlaylist.offered(["Off", "Water", "Alarm Beep", "Zen Alarm", "Bells"]).flatMap { $0.sounds }
        XCTAssertEqual(offered, ["Water", "Bells"])
    }
}

@MainActor
final class ShelfTests: XCTestCase {
    private var way = FakeWay()
    private var hatch = QuietHatch()
    private var device: Device!
    private var shelf: Shelf!

    private func time(_ hour: Int) -> Date {
        Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 23, hour: hour)) ?? .now
    }

    /// Everything has been reported, and the playlists have been read.
    private func open(_ reply: String?, hour: Int = 12, patience: TimeInterval = 5) async {
        let way = FakeWay(), hatch = QuietHatch(), now = time(hour)
        self.way = way
        self.hatch = hatch
        let client = HatchClient(address: HatchAddress(host: "10.0.0.5"), login: nil)
        device = Device(client: client, transport: hatch, clock: { now })
        shelf = Shelf(device: device, way: way, pause: .milliseconds(20), patience: patience)
        device.take(.opened)
        report(Report.all)
        if let reply { way.set("GET /playlists", reply) } else { way.set("GET /playlists", "", code: 404) }
        way.set("GET /playlists?tracks=own", Answer.sleepy)
        way.set("GET /playlists?tracks=333", Answer.songs)
        shelf.refresh()
        await wait("read") { self.shelf.reply != nil || self.shelf.isMissing }
    }

    private func report(_ reports: [String]) {
        device.take(.events(reports.map { ServerEvent(name: "state", data: $0) }))
    }

    private func wait(_ what: String, file: StaticString = #filePath, line: UInt = #line, until isDone: () -> Bool) async {
        for _ in 0..<400 where !isDone() { try? await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(isDone(), what, file: file, line: line)
    }

    // MARK: - Three kinds of firmware

    func testTodaysFirmware() async {
        await open(Answer.old(now: piano))
        report([Report.playing("spotify|One - Somebody")])
        XCTAssertFalse(shelf.canPause)
        XCTAssertFalse(shelf.knowsRows)
        XCTAssertFalse(shelf.canKeepOwn)
        XCTAssertFalse(shelf.canStopAfter)
        XCTAssertTrue(shelf.canSkip)
        XCTAssertEqual(shelf.title, "One")
        XCTAssertEqual(shelf.artist, "Somebody")
        XCTAssertEqual(shelf.line, "From Quiet Piano")
    }

    /// The Hatch gets the names of a list one by one. Each is shown as soon as it is there, and none goes away again.
    func testNamesComeOneByOne() async {
        await open(Answer.old())
        let ask = "GET /playlists?tracks=333"
        func songs(_ state: String, _ one: String, _ two: String) -> String {
            #"{"id":"333","state":"\#(state)","tracks":[{"id":"track:a","name":"\#(one)","s":60},{"id":"track:b","name":"\#(two)","s":0}]}"#
        }
        way.set(ask, songs("loading", "One", ""))
        let reading = Task { await self.shelf.showRows(of: "333") }
        await wait("the first name") { self.shelf.rows["333"]?.rows.first?.name == "One" }
        way.set(ask, songs("loading", "", "Two"))
        await wait("the second name") { self.shelf.rows["333"]?.rows.last?.name == "Two" }
        XCTAssertEqual(shelf.rows["333"]?.rows.first?.name, "One", "It stays")
        way.set(ask, songs("ready", "One", "Two"))
        await reading.value
        XCTAssertEqual(shelf.rows["333"]?.state, "ready")
    }

    func testHowFarASongIs() {
        XCTAssertEqual(SongTime(length: 270, left: 200, passed: 5)?.played, 75)
        XCTAssertEqual(SongTime(length: 270, left: 10, passed: 60)?.played, 270, "Not past its end")
        XCTAssertEqual(SongTime(length: 270, left: 300, passed: 0)?.played, 0)
        XCTAssertNil(SongTime(length: nil, left: 200, passed: 0))
        XCTAssertNil(SongTime(length: 270, left: nil, passed: 0))
        XCTAssertEqual(SongTime.words(72.9), "1:12")
        XCTAssertEqual(SongTime.words(3725), "1:02:05")
    }

    func testThePictureOfASong() {
        let pattern = Source.sample.pictures?.song
        XCTAssertEqual(SongPicture.question(for: "track:0123456789abcdefABCDEF", in: pattern)?.absoluteString,
                       "https://music.example.org/about?song=track/0123456789abcdefABCDEF")
        for id in ["Rain", "track:piano01", "track:0123456789abcdefABCD/F", "user:0123456789abcdefABCDEF", ""] {
            XCTAssertNil(SongPicture.question(for: id, in: pattern), id)
        }
        XCTAssertNil(SongPicture.question(for: "track:0123456789abcdefABCDEF", in: nil), "Nobody to ask")
        func address(_ text: String) -> URL? { SongPicture.address(in: Data(#"{"thumbnail_url":"\#(text)"}"#.utf8)) }
        XCTAssertNotNil(address("https://pictures.example.org/ab"))
        XCTAssertNil(address("http://pictures.example.org/ab"))
        XCTAssertNil(address("https://localhost/ab"))
        XCTAssertNil(SongPicture.address(in: Data("{}".utf8)))
    }

    func testTheSource() throws {
        let source = Source.sample
        XCTAssertEqual(source.signingIn, ["Play anything.", "Pick \"Nursery\"."])
        XCTAssertEqual(source.status.name, "Ready")
        XCTAssertEqual(source.status.does, "Pick \"Nursery\" there.")
        XCTAssertNil(source.picture("../a"))
        XCTAssertNil(try JSONDecoder().decode(ShelfReply.self, from: Data(Answer.old(now: "").utf8)).source, "It is off, or older firmware")
        let least = try JSONDecoder().decode(Source.self, from: Data(#"{"id":"x","name":"X","new":1}"#.utf8))
        XCTAssertEqual(least.status.name, "Not ready yet")
        XCTAssertEqual(least.signingIn, [])
    }

    func testTheNewFirmware() async {
        await open(Answer.new(now: "own-1a2b3c4d", at: #"{"n":1,"id":"Rain","left":1080}"#))
        report([Report.sound("Rain"), Report.playing("loop|Rain")])
        await shelf.showRows(of: "own-1a2b3c4d")
        XCTAssertTrue(shelf.canPause && shelf.knowsRows && shelf.canKeepOwn && shelf.canStopAfter)
        XCTAssertEqual(shelf.lists.map { $0.detail }, ["On the Hatch, 3 sounds", "Online", "Online"])
        XCTAssertEqual(shelf.row(in: "own-1a2b3c4d"), 1)
        XCTAssertEqual(shelf.title, "Rain")
        XCTAssertEqual(shelf.line, "From Sleepy, 18 min left")
        XCTAssertEqual(shelf.homeLine, "Rain, 18 min left")
        XCTAssertEqual(shelf.lineInList, "Rain, 18 min left")
        XCTAssertTrue(shelf.isBusy)
        XCTAssertEqual(shelf.own("own-1a2b3c4d")?.rows.map { $0.minutes }, [0, 30, 30])
    }

    /// Between two songs, and before the name of the first one, nothing seems to play. The list is on all the same.
    func testAListIsOnBeforeItsSongIsNamed() async {
        await open(Answer.new(now: "own-1a2b3c4d", at: #"{"n":1,"id":"Rain","left":1080}"#))
        await shelf.showRows(of: "own-1a2b3c4d")
        report([Report.sound("Off"), Report.playing("idle")])
        XCTAssertNil(device.state.nowPlaying)
        XCTAssertTrue(shelf.isBusy, "so the button is Stop")
        XCTAssertEqual(shelf.homeLine, "Rain, 18 min left")
        XCTAssertEqual(shelf.lineInList, "Rain, 18 min left")
        way.set("GET /playlists", Answer.new())
        device.stopSound()
        XCTAssertFalse(shelf.isBusy, "it is over at once")
        XCTAssertEqual(shelf.homeLine, "")
        await wait("read") { self.shelf.reply?.now == "" }
        XCTAssertFalse(shelf.isBusy)
    }

    func testFirmwareWithoutPlaylists() async {
        await open(nil)
        XCTAssertTrue(shelf.isMissing)
        XCTAssertTrue(shelf.lists.isEmpty)
        XCTAssertFalse(shelf.canSkip)
        XCTAssertEqual(shelf.line, "Not playing. Choose a sound or a playlist.")
        report([Report.sound("Rain"), Report.playing("loop|Rain")])
        XCTAssertEqual(shelf.title, "Rain")
        XCTAssertEqual(shelf.line, "Until you stop it")
    }

    // MARK: - Playing

    func testAListStarts() async {
        await open(Answer.new())
        way.set("do=play", Answer.new(state: "connecting"))
        way.set("GET /playlists", Answer.new(state: "connecting"))
        shelf.play(piano)
        XCTAssertEqual(shelf.current, piano, "It shows at once")
        XCTAssertEqual(shelf.line, "Starting Quiet Piano. This can take half a minute.")
        await wait("asked") { self.way.posts.count == 1 }
        XCTAssertTrue(shelf.isStarting)
        way.set("GET /playlists", Answer.new(now: piano, at: #"{"n":0,"id":"track:a","left":190}"#))
        await wait("it plays") { !self.shelf.isStarting }
        XCTAssertEqual(shelf.phase, .playing)
        XCTAssertEqual(way.posts, ["do=play&id=" + piano])
    }

    func testAJumpWaitsForItsRow() async {
        let first = Answer.new(now: piano, at: #"{"n":0,"id":"track:a","left":100}"#)
        await open(first)
        await shelf.showRows(of: piano)
        way.set("do=play", first)
        shelf.play(piano, row: 1)
        await wait("asked") { self.way.posts.count == 1 }
        XCTAssertEqual(way.posts, ["do=play&id=\(piano)&n=1&track=track%3Ab"])
        XCTAssertEqual(shelf.startingRow(in: piano), 1)
        way.set("GET /playlists", Answer.new(now: piano, at: #"{"n":1,"id":"track:b","left":61}"#))
        await wait("it plays") { !self.shelf.isStarting }
        XCTAssertEqual(shelf.row(in: piano), 1)
    }

    /// Three quick taps: the ones that have not left yet are not sent at all.
    func testTheLastTapWins() async {
        await open(Answer.new())
        way.set("do=play", Answer.new(state: "connecting"))
        way.set("GET /playlists", Answer.new(state: "connecting"))
        shelf.play(stories)
        shelf.play(piano)
        shelf.play("own-1a2b3c4d")
        await wait("asked") { self.way.posts.contains("do=play&id=own-1a2b3c4d") }
        XCTAssertEqual(way.posts.last, "do=play&id=own-1a2b3c4d")
        XCTAssertFalse(way.posts.contains("do=play&id=" + piano))
        XCTAssertEqual(shelf.current, "own-1a2b3c4d")
        device.stopSound()
        XCTAssertNil(shelf.current, "Stop is a choice, too")
        XCTAssertEqual(way.most, 1, "One request at a time")
    }

    func testItDoesNotWaitForever() async {
        await open(Answer.new(), patience: 0.2)
        way.set("do=play", Answer.new(state: "connecting"))
        way.set("GET /playlists", Answer.new(state: "connecting"))
        shelf.play(piano)
        await wait("it gives up") { !self.shelf.isStarting }
        XCTAssertEqual(shelf.phase, .unknown)
        XCTAssertEqual(shelf.line, "The Hatch couldn't start Quiet Piano. Try again.")
        XCTAssertEqual(device.note, shelf.line)
        try? await Task.sleep(for: .milliseconds(1300))     // the one look after the tap is over, too
        let asked = way.asked.count
        try? await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(way.asked.count, asked, "It has stopped asking")
    }

    func testWhatGoesWrongIsSaid() async {
        await open(Answer.new())
        way.set("do=play", Answer.new(state: "no-answer"))
        way.set("GET /playlists", Answer.new(state: "no-answer"))
        shelf.play(piano)
        await wait("said") { self.device.note != nil }
        XCTAssertEqual(device.note, ShelfState.noAnswer.words())
        XCTAssertEqual(shelf.title, "Quiet Piano")
        report([Report.sound("Rain"), Report.playing("loop|Rain")])
        XCTAssertEqual(shelf.line, "Until you stop it", "Something else plays now")
    }

    /// The Hatch still says "signed in" in its first answer.
    func testSigningOut() async {
        await open(Answer.new())
        XCTAssertEqual(shelf.reply?.login, true)
        way.set("do=forget", Answer.new())
        way.set("GET /playlists", Answer.new().replacingOccurrences(of: #""login":true"#, with: #""login":false"#))
        await shelf.signOut()
        XCTAssertEqual(way.posts, ["do=forget"])
        XCTAssertEqual(shelf.reply?.login, false)
    }

    func testAListThatHasChanged() async {
        await open(Answer.new())
        await shelf.showRows(of: piano)
        way.set("do=play", "no", code: 409)
        shelf.play(piano, row: 1)
        await wait("said") { self.device.note != nil }
        XCTAssertEqual(device.note, "This playlist has changed. Tap the song again.")
        XCTAssertFalse(shelf.isStarting)
        await wait("read again") { self.way.asked.filter { $0.hasPrefix("GET /playlists?tracks=333") }.count == 2 }
    }

    /// From silence at night a playlist is not louder than the bedtime volume.
    func testQuietAtNight() async {
        await open(Answer.new(), hour: 22)
        report([Report.clockOff])
        way.set("do=play", Answer.new(state: "connecting"))
        shelf.play(piano)
        await wait("asked") { self.way.posts.count == 1 }
        XCTAssertEqual(hatch.posts, ["/number/Volume/set?value=25"])
    }

    func testPlayGoesOnWithAPausedList() async {
        await open(Answer.new(now: piano, paused: true, at: #"{"n":0,"id":"track:a","left":100}"#))
        XCTAssertEqual(shelf.homeLine, "Paused")
        way.set("do=resume", Answer.new(now: piano, at: #"{"n":0,"id":"track:a","left":100}"#))
        device.playAgain()
        await wait("asked") { self.way.posts == ["do=resume"] }
        await wait("it plays") { self.shelf.phase == .playing }
        XCTAssertEqual(hatch.posts, [])
        device.play("Rain")
        await wait("a sound") { self.hatch.posts == ["/select/Sound/set?option=Rain"] }
        XCTAssertFalse(shelf.isPaused)
    }

    /// Play brings back the playlist that was on, until a single sound has played.
    func testPlayStartsTheLastListAgain() async {
        await open(Answer.new(now: piano, at: #"{"n":0,"id":"track:a","left":100}"#))
        XCTAssertEqual(device.kept.lastList?.id, piano)
        way.set("GET /playlists", Answer.new())
        shelf.refresh()
        await wait("it is over") { self.shelf.current == nil }
        XCTAssertEqual(shelf.playStarts, "Quiet Piano")
        way.set("do=play", Answer.new(state: "connecting"))
        device.playAgain()
        await wait("asked") { self.way.posts == ["do=play&id=" + piano] }
        device.play("Rain")
        XCTAssertNil(device.kept.lastList)
        XCTAssertNil(shelf.lastToPlay)
    }

    /// At night Play never begins hours of stories; and a list that cannot start is not tried for ever.
    func testWhatPlayDoesNotStart() async {
        await open(Answer.new(now: piano, at: #"{"n":0,"id":"track:a","left":100}"#), hour: 2)
        way.set("GET /playlists", Answer.new())
        shelf.refresh()
        await wait("it is over") { self.shelf.current == nil }
        XCTAssertEqual(shelf.lastToPlay?.id, piano, "The clock is on: it is no night yet")
        report([#"{"name_id":"switch/Clock Display","id":"switch-clock_display","value":false,"state":"OFF"}"#])
        XCTAssertNil(shelf.lastToPlay)
        report([#"{"name_id":"switch/Clock Display","id":"switch-clock_display","value":true,"state":"ON"}"#])
        way.set("do=play", Answer.new(state: "gone"))
        device.playAgain()
        XCTAssertTrue(shelf.isStarting)
        await wait("given up") { self.device.kept.lastList == nil }
        XCTAssertFalse(shelf.isStarting)
    }

    /// A playlist for bedtime is nothing while the schedule is off.
    func testAtBedtime() async throws {
        await open(Answer.new())
        report([#"{"name_id":"switch/Schedule","id":"switch-schedule","value":false,"state":"OFF"}"#])
        way.set("do=bedtime", Answer.new())
        let own = try XCTUnwrap(shelf.list("own-1a2b3c4d"))
        shelf.playAtBedtime(own, true)
        await wait("the schedule") { !self.hatch.posts.isEmpty }
        XCTAssertEqual(way.posts, ["do=bedtime&id=own-1a2b3c4d&minutes=0"])
        XCTAssertEqual(hatch.posts, ["/switch/Schedule/turn_on"])
    }

    func testASceneStartsItsList() async {
        await open(Answer.new())
        way.set("do=play", Answer.new(state: "connecting"))
        var scene = HatchScene(name: "Story time")
        scene.list = HatchScene.List(id: piano, name: "Quiet Piano")
        scene.volume = 20
        await device.start(scene).value
        await wait("asked") { self.way.posts == ["do=play&id=" + piano] }
        XCTAssertEqual(hatch.posts, ["/number/Volume/set?value=20"])
    }

    // MARK: - Keeping

    func testANewListIsFoundInTheAnswer() async {
        await open(Answer.new())
        let more = Answer.new().replacingOccurrences(of: #""own":["#, with: #""own":[{"id":"own-00000002","name":"Mine","n":1,"end":"stop"},"#)
        way.set("do=save", more)
        let id = await shelf.save(OwnPlaylist(id: nil, name: "Mine", rows: [OwnPlaylist.row("Rain")], end: .stop))
        XCTAssertEqual(id, "own-00000002")
        XCTAssertEqual(shelf.own("own-00000002")?.rows, [OwnPlaylist.row("Rain")])
    }

    func testNoRoom() async {
        await open(Answer.new())
        way.set("do=save", "full", code: 409)
        let id = await shelf.save(OwnPlaylist(id: nil, name: "Mine", rows: [OwnPlaylist.row("Rain")]))
        XCTAssertNil(id, "The editor stays open")
        XCTAssertEqual(device.note, "The Hatch has room for 12 playlists of your own. Remove one first.")
    }
}

extension Source {
    static let sample = try! JSONDecoder().decode(Source.self, from: Data(#"""
        {"receiver":"ready","as":"Nursery","id":"test","name":"Test Music","steps":["Play anything.","Pick \"{as}\"."],"note":"Once.",
         "canSignOut":true,"help":{"ready":"Pick \"{as}\" there."},
         "pictures":{"list":"https://pictures.example.org/{image}","song":"https://music.example.org/about?song={kind}/{id}"}}
        """#.utf8))
}
