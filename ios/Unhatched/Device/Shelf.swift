import Foundation
import Observation

// Playlists. The contract with the Hatch ("/playlists") is section 5 of the design; what an older firmware
// does not say is nil here, and the app offers only what is there. What the app says about it: ShelfWords.swift.

/// The answer to GET /playlists, and to every POST that worked.
struct ShelfReply: Decodable, Equatable, Sendable {
    /// From the music account.
    struct Online: Decodable, Hashable, Identifiable, Sendable {
        let id: String
        let name: String
        var image: String?
        var auto: Bool?             // it is here because of its name, and goes by itself
    }

    /// Made of the Hatch's own sounds. Its id begins with "own-".
    struct Own: Decodable, Hashable, Identifiable, Sendable {
        let id: String
        let name: String
        let n: Int                  // how many sounds
        var end: String?            // `OwnPlaylist.End`
        var pack: Bool?             // a sound pack (Packs.swift): its id begins with "pack-"
    }

    struct Place: Decodable, Hashable, Sendable {
        let n: Int                  // the row that plays, the first one is 0
        let id: String              // its track, or the name of an own list's sound
        var left: Int?              // seconds; nil: it goes on
    }

    var login: Bool?
    var state: String
    var now: String                 // the id of the list that plays or is paused, or ""
    var bedtime: String
    var minutes: Int
    /// The bedtime list is a sound pack: the story that the next night begins with, the first one is 0.
    var bedtimeRow: Int?
    var max: Int?
    var lists: [Online]
    var paused: Bool?
    var last: Bool?
    var at: Place?
    var ownMax: Int?
    var own: [Own]?
    /// nil: it is off, or the firmware is older and does not say.
    var source: Source?
}

/// What the Hatch says about the playlist that it is to play (`ShelfReply.state`).
enum ShelfState: String, CaseIterable, Sendable {
    case idle = ""
    case starting, connecting, loading, playing, paused, last, ended
    case offline, gone, empty, unplayable, missing, fallback
    case noAnswer = "no-answer"
    case noLogin = "no-login"
    case noNames = "no-names"
    case unknown

    init(text: String) { self = ShelfState(rawValue: text) ?? .unknown }
}

/// The answer to GET /playlists?tracks=ID.
struct TrackReply: Decodable, Equatable, Sendable {
    struct Track: Decodable, Hashable, Sendable {
        var id: String?             // only of online lists
        let name: String            // "" while nobody knows it
        var by: String?
        var s: Int?                 // seconds
        var min: Int?               // of an own list: how long it plays, 0 is once
        var on: Bool?               // of a pack: false while the story is not on the card yet
    }

    let id: String
    let state: String               // loading, ready, no-names, offline, gone
    var tracks: [Track]?

    var rows: [Track] { tracks ?? [] }

    /// While the Hatch gets the names one by one, each answer has more of them. One that is here already stays.
    func keeping(_ old: TrackReply?) -> TrackReply {
        guard let old = old?.rows, !rows.isEmpty, old.count == rows.count else { return self }
        var new = self
        new.tracks = zip(rows, old).map { row, known in row.name.isEmpty && row.id == known.id ? known : row }
        return new
    }
}

/// The answer to GET /playlists?all=1: what the music account has.
struct AccountReply: Decodable, Equatable, Sendable {
    var known: Bool
    var lists: [ShelfReply.Online]
}

/// A playlist of the Hatch's own sounds, as it is made and changed here.
struct OwnPlaylist: Hashable, Sendable {
    enum End: String, CaseIterable, Sendable { case last, again, stop }

    struct Row: Hashable, Sendable {
        var sound: String
        var minutes: Int            // 0: once
    }

    var id: String?                 // nil: a new one
    var name: String
    var rows: [Row]
    var end = End.last

    static let most = 20
    /// Melodies, which are over some time. The other sounds never are.
    static let melodies = ["Brahms", "Twinkle", "Rock-a-bye"]

    static func lengths(of sound: String) -> [Int] {
        (melodies.contains(sound) ? [0] : []) + [5, 10, 15, 30, 45, 60, 90]
    }

    /// How a sound comes into a list.
    static func row(_ sound: String) -> Row { Row(sound: sound, minutes: melodies.contains(sound) ? 0 : 30) }

    /// No alarms beside a sleeping child.
    static func offered(_ sounds: [String]) -> [SoundGroup] {
        SoundGroup.offered(sounds.filter { !SoundGroup.isAlarm($0) })
    }

    /// Thirty letters, and never more than sixty bytes of them.
    static func fitted(_ name: String) -> String {
        var name = String(name.prefix(30))
        while name.utf8.count > 60 { name.removeLast() }
        return name
    }

    /// What the Hatch keeps: under 1,400 bytes also with twenty of the longest names.
    var form: [(String, String)] {
        let list = rows.map { "\($0.minutes)~s~\($0.sound)" }.joined(separator: "*")
        let name = Self.fitted(self.name.trimmingCharacters(in: .whitespaces))
        return [("do", "save"), ("id", id ?? ""), ("name", name), ("end", end.rawValue), ("list", list)]
    }
}

/// One playlist of either kind, as the screens show it.
struct ShelfList: Hashable, Identifiable, Sendable {
    let id: String
    let name: String
    let detail: String              // "Online", "On the Hatch, 4 sounds"
    var cover: URL?
    var isOwn = false
    /// It is one of the Hatch's own, and nothing in it can be changed.
    var isPack = false
    var end: OwnPlaylist.End?
    /// It shows by itself because of its name, so it cannot be taken away here.
    var isAuto = false
}

/// The way to the playlists of a Hatch. The tests put their own in its place.
protocol ShelfWay: Sendable {
    func ask(_ method: String, _ path: String, form: [(String, String)]) async throws -> HatchAnswer
}

extension HatchClient: ShelfWay {}

/// The playlists of the Hatch on the screen: reads them, and asks the Hatch to play, change and keep them. It lives as long
/// as its `Device`, which it uses for the way to the Hatch, for what plays, and for messages (`device.say`).
@MainActor
@Observable
final class Shelf {
    /// The bars and "More" lead to the player and the editor.
    static let hasScreens = true

    /// A list that was tapped, until it plays or fails.
    private struct Wish: Equatable {
        let id: String
        let name: String
        let row: Int?
        /// The row that played when another one was tapped.
        let before: ShelfReply.Place?
        /// `Device.choice`: whatever is chosen later ends it.
        let choice: Int
        /// The Hatch has got it. What it said before that is about something else.
        var isSent = false
    }

    private enum Outcome {
        case data(Data, choice: Int)        // and the last choice when it was asked for
        case code(Int)
        case silence
        case dropped                        // not asked at all: something else was chosen meanwhile
    }

    /// nil: not read yet, or a firmware without playlists.
    private(set) var reply: ShelfReply?
    /// The Hatch has said that it knows no playlists.
    private(set) var isMissing = false
    /// The rows of the lists that have been looked at.
    private(set) var rows: [String: TrackReply] = [:]
    /// What the music account has, for the choice of more playlists.
    private(set) var account: AccountReply?
    /// How many screens show the player's words now: they say by themselves what goes wrong. While one gives way to the next
    /// there are two.
    @ObservationIgnored var viewers = 0

    private var wish: Wish?
    private var readAt = Date.distantPast
    /// An answer says nothing about what has been chosen since.
    private var readFor = -1
    /// The choice that did not start in time.
    private var gaveUpOn = -1
    /// The list that the words are about when none is on.
    private(set) var lastList: ShelfList?

    @ObservationIgnored let device: Device
    @ObservationIgnored private let way: any ShelfWay
    @ObservationIgnored private let pause: Duration
    @ObservationIgnored private let patience: TimeInterval
    @ObservationIgnored private var following: Task<Void, Never>?
    @ObservationIgnored private var followUntil = Date.distantPast
    @ObservationIgnored private var soon: Task<Void, Never>?
    @ObservationIgnored private var isAsking = false
    @ObservationIgnored private var waiting: [CheckedContinuation<Void, Never>] = []

    /// While something starts it asks every `pause`, for `patience` seconds at most.
    init(device: Device, way: (any ShelfWay)? = nil, pause: Duration = .milliseconds(1500), patience: TimeInterval = 90) {
        self.device = device
        if let way { self.way = way } else { self.way = device.client }
        self.pause = pause
        self.patience = patience
        device.onPlaying = { [weak self] wait in self?.readSoon(wait) }
        device.startList = { [weak self] list in self?.play(list.id, name: list.name) }
        device.resumeList = { [weak self] in
            guard let self else { return false }
            return self.resumeIfPaused() || self.playLast()
        }
    }

    // MARK: - What this Hatch can do

    /// It can keep playlists of its own sounds.
    var canKeepOwn: Bool { reply?.own != nil }
    /// It tells the songs of a list, and jumps to one.
    var knowsRows: Bool { reply?.paused != nil || reply?.at != nil }
    var canPause: Bool { reply?.paused != nil && isOn }
    var canStopAfter: Bool { reply?.last != nil && isOn }
    var canSkip: Bool { reply != nil && (isOn || device.state.nowPlaying?.kind == .online) }

    // MARK: - The lists

    /// The Hatch's own first: they play without the internet.
    var lists: [ShelfList] {
        guard let reply else { return [] }
        return (reply.own ?? []).map { Self.shown($0) } + reply.lists.map { Self.shown($0, from: reply.source) }
    }

    func list(_ id: String) -> ShelfList? { lists.first { $0.id == id } }

    private static func shown(_ own: ShelfReply.Own) -> ShelfList {
        if own.pack == true {
            return ShelfList(id: own.id, name: own.name, detail: "Sound pack, " + PackWords.stories(own.n), isOwn: true, isPack: true)
        }
        let count = own.n == 1 ? "1 sound" : "\(own.n) sounds"
        let end = OwnPlaylist.End(rawValue: own.end ?? "") ?? .last
        return ShelfList(id: own.id, name: own.name, detail: "On the Hatch, " + count, isOwn: true, end: end)
    }

    private static func shown(_ online: ShelfReply.Online, from source: Source?) -> ShelfList {
        ShelfList(id: online.id, name: online.title, detail: "Online", cover: online.cover(from: source), isAuto: online.auto == true)
    }

    /// As the editor wants it; nil as long as its rows are not here.
    func own(_ id: String) -> OwnPlaylist? {
        guard let list = self.list(id), list.isOwn, !list.isPack, let known = rows[id], known.state == "ready" else { return nil }
        let own = known.rows.map { OwnPlaylist.Row(sound: $0.name, minutes: $0.min ?? 30) }
        return OwnPlaylist(id: id, name: list.name, rows: own, end: list.end ?? .last)
    }

    /// For a new list.
    var freeName: String {
        let names = lists.map { $0.name }
        var name = "My playlist", number = 2
        while names.contains(name) {
            name = "My playlist \(number)"
            number += 1
        }
        return name
    }

    // MARK: - What is on

    private var openWish: Wish? {
        guard let wish, wish.choice == device.choice else { return nil }
        return wish
    }

    /// The Hatch has spoken since the last tap.
    private var told: ShelfReply? { readFor == device.choice ? reply : nil }

    /// The list that is on, paused, or on its way.
    var current: String? {
        if let wish = openWish { return wish.id }
        guard let told, !told.now.isEmpty else { return nil }
        return told.now
    }

    /// On, or paused: not on its way.
    private var isOn: Bool { openWish == nil && current != nil }
    var isStarting: Bool { openWish != nil }
    var isPaused: Bool { phase == .paused }
    /// A list is at it, also in the moment between two songs, or before the name of the first one: then `nowPlaying` is nil.
    var isBusy: Bool { isStarting || isOn && !isPaused && !phase.isTrouble && phase != .ended }

    /// What the Hatch does with its playlists now.
    var phase: ShelfState {
        if openWish != nil {
            let state = ShelfState(text: reply?.state ?? "")
            return state == .starting || state == .loading ? state : .connecting
        }
        if gaveUpOn == device.choice { return .unknown }
        guard let told else { return .idle }
        let state = ShelfState(text: told.state), isListOn = !told.now.isEmpty
        if isListOn, told.paused == true { return .paused }
        if state != .idle, state != .playing { return state }
        guard isListOn else { return .idle }
        return told.last == true ? .last : .playing
    }

    /// The row of this list that plays. The Hatch names its song too, so a list that has changed meanwhile shows no wrong one.
    func row(in id: String) -> Int? {
        guard let reply, reply.now == id, current == id, let at = reply.at, let tracks = rows[id]?.rows else { return nil }
        let same = tracks.indices.filter { (tracks[$0].id ?? tracks[$0].name) == at.id }
        return same.min { abs($0 - at.n) < abs($1 - at.n) }
    }

    /// The row of this list that was tapped and does not play yet.
    func startingRow(in id: String) -> Int? {
        guard let wish = openWish, wish.id == id else { return nil }
        return wish.row
    }

    /// Minutes until the row is over. nil: it goes on, or the Hatch does not say.
    var minutesLeft: Int? {
        guard isOn, let left = reply?.at?.left else { return nil }
        let passed = isPaused ? 0 : max(0, device.minute.timeIntervalSince(readAt))
        return max(1, Int(((Double(left) - passed) / 60).rounded(.up)))
    }

    /// How far the song is that plays. nil: the Hatch does not say, or it goes on.
    func songTime(at date: Date) -> SongTime? {
        guard isOn, let place = reply?.at else { return nil }
        return SongTime(length: track?.s, left: place.left, passed: isPaused ? 0 : date.timeIntervalSince(readAt))
    }

    // MARK: - Reading

    /// `AppModel` calls it when the Hatch is known, and when the app comes back; the screens when they open.
    func refresh() {
        Task { await read() }
    }

    private func read() async {
        let outcome = await ask("GET", "/playlists")
        if case .code(404) = outcome {
            isMissing = true
            reply = nil
        } else {
            take(outcome)
        }
    }

    /// What plays has changed. Several reports in a row are one reason to ask.
    private func readSoon(_ wait: Duration) {
        guard reply != nil else { return }
        soon?.cancel()
        soon = Task {
            try? await Task.sleep(for: wait)
            if Task.isCancelled { return }
            await read()
            // The songs of a private list get their names while they play.
            if let current, rows[current]?.state == ShelfState.noNames.rawValue { await readRows(of: current) }
        }
    }

    /// False: it is not the playlists.
    @discardableResult
    private func take(_ outcome: Outcome) -> Bool {
        guard case .data(let data, let choice) = outcome,
              let new = try? JSONDecoder().decode(ShelfReply.self, from: data) else { return false }
        isMissing = false
        reply = new
        SongPicture.pattern = new.source?.pictures?.song
        readAt = device.now
        readFor = choice
        if !new.now.isEmpty, gaveUpOn >= 0 { gaveUpOn = -1 }        // it was only late
        if let on = list(new.now) {
            lastList = on
            device.keepLastList(HatchScene.List(id: on.id, name: on.name))
        } else if new.now.isEmpty, choice == device.choice, let playing = device.state.nowPlaying, playing.kind == .sound, !device.state.isFading {
            device.keepLastList(nil)            // somebody has started a single sound
        }
        settle(new)
        if isUnderWay { follow(anew: false) }
        return true
    }

    /// Does what was tapped play, or has it failed?
    private func settle(_ reply: ShelfReply) {
        guard let wish = openWish else {
            if self.wish != nil { self.wish = nil }
            return
        }
        guard wish.isSent else { return }
        let state = ShelfState(text: reply.state)
        if state.isTrouble || state == .fallback {
            self.wish = nil
            forgetLast(wish.id)
            tell(line)
        } else if reply.now == wish.id, !state.isOnTheWay {
            // The song that played before the tap is still on. Any other one counts: the Hatch leaves out what it cannot play.
            if let row = wish.row, let at = reply.at, at.n != row, at.n == wish.before?.n, at.id == wish.before?.id { return }
            self.wish = nil
        }
    }

    private var isUnderWay: Bool { openWish != nil || phase.isOnTheWay }

    private func follow(anew: Bool) {
        if anew || following == nil { followUntil = Date.now.addingTimeInterval(patience) }
        guard following == nil else { return }
        following = Task { [weak self] in
            while let self, self.isUnderWay, !Task.isCancelled {
                if Date.now >= self.followUntil {
                    self.giveUp()
                    break
                }
                try? await Task.sleep(for: self.pause)
                await self.read()
            }
            self?.following = nil
        }
    }

    private func giveUp() {
        guard openWish != nil else { return }       // another phone has started it: nobody waits for it here
        wish = nil
        if ShelfState(text: reply?.state ?? "") != .starting { gaveUpOn = device.choice }
        tell(line)
    }

    /// Reads the rows of a list, for as long as it is on the screen and the Hatch is still getting them.
    func showRows(of id: String) async {
        var until = Date.now.addingTimeInterval(patience), named = 0
        while !Task.isCancelled {
            let isDone = await readRows(of: id)
            if isDone || Task.isCancelled { return }
            let known = rows[id]?.rows.filter { !$0.name.isEmpty }.count ?? 0
            if known > named {              // a long list takes its time, and it goes on
                named = known
                until = Date.now.addingTimeInterval(patience)
            }
            if Date.now >= until { break }
            try? await Task.sleep(for: pause)
        }
        if !Task.isCancelled, rows[id]?.rows.isEmpty != false {
            rows[id] = TrackReply(id: id, state: ShelfState.noAnswer.rawValue, tracks: nil)
        }
    }

    /// False: worth asking again.
    @discardableResult
    private func readRows(of id: String) async -> Bool {
        let name = id.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        switch await ask("GET", "/playlists?tracks=" + name) {
        case .data(let data, _):
            guard let new = try? JSONDecoder().decode(TrackReply.self, from: data), new.id == id else { return true }
            let isLoading = new.state == ShelfState.loading.rawValue
            if isLoading, new.rows.isEmpty, rows[id]?.rows.isEmpty == false { return false }       // it gets them again
            rows[id] = new.keeping(rows[id])
            return !isLoading
        case .code:
            if rows[id] == nil { rows[id] = TrackReply(id: id, state: ShelfState.gone.rawValue, tracks: nil) }
            return true
        case .dropped:
            return true
        case .silence:
            return false
        }
    }

    /// The playlists of the music account. The Hatch signs in first when it has to, which takes some seconds.
    func readAccount() async {
        account = nil
        _ = await ask("POST", "/playlists", form: [("do", "refresh")])
        for number in 0..<15 {
            if Task.isCancelled { return }
            if case .data(let data, _) = await ask("GET", "/playlists?all=1"),
               let new = try? JSONDecoder().decode(AccountReply.self, from: data) { account = new }
            // The first answers can be from before it has looked again.
            if number > 2, account?.known == true { return }
            try? await Task.sleep(for: pause)
        }
    }

    // MARK: - Playing

    /// Starts a list, or jumps to one of its rows.
    func play(_ id: String, name: String? = nil, row: Int? = nil) {
        let list = self.list(id)
        let name = list?.name ?? name ?? "the playlist"
        let before = reply?.now == id ? reply?.at : nil
        let form = playForm(id, row)
        let mine = device.chose()
        wish = Wish(id: id, name: name, row: row, before: before, choice: mine)
        lastList = list ?? ShelfList(id: id, name: name, detail: "")
        device.speak("Starting \(name).")
        Task {
            guard await device.isReady(for: mine) else { return drop(mine) }
            let outcome = await ask("POST", "/playlists", form: form, while: { mine == self.device.choice })
            if wish?.choice == mine { wish?.isSent = true }
            if take(outcome) { return follow(anew: true) }
            drop(mine)
            guard mine == device.choice else { return }
            if case .code(409) = outcome {
                complain("This playlist has changed. Tap the song again.")
                await readRows(of: id)
            } else {
                if case .code = outcome { forgetLast(id) }
                complain(problem(outcome))
            }
        }
    }

    /// A row goes with its song, so that a list which has changed meanwhile does not play another one.
    private func playForm(_ id: String, _ row: Int?) -> [(String, String)] {
        let list = [("do", "play"), ("id", id)]
        guard let row, let tracks = rows[id]?.rows, tracks.indices.contains(row) else { return list }
        return list + [("n", String(row)), ("track", tracks[row].id ?? tracks[row].name)]
    }

    /// It could not start: the next Play gives a sound, and not the same failure again.
    private func forgetLast(_ id: String) {
        if device.kept.lastList?.id == id { device.keepLastList(nil) }
    }

    private func drop(_ choice: Int) {
        if wish?.choice == choice { wish = nil }
    }

    /// Play while the Hatch is paused. False: it is not.
    @discardableResult
    func resumeIfPaused() -> Bool {
        guard isPaused else { return false }
        go("resume")
        return true
    }

    /// Play while nothing is on. False: a single sound was on last, or the list is gone.
    private func playLast() -> Bool {
        guard let last = lastToPlay else { return false }
        play(last.id)
        return true
    }

    /// The playlist that Play starts, if it is one. In the dark of the night not a pack or an online one: that would be hours of
    /// stories from the first one on, with no end. There Play gives the sound.
    var lastToPlay: ShelfList? {
        guard let list = device.kept.lastList.flatMap({ list($0.id) }) else { return nil }
        let isNight = device.state.isDark && device.state.isNight(at: DayTime.minutes(of: device.now))
        return isNight && (list.isPack || !list.isOwn) ? nil : list
    }

    func pausePlaying() { go("pause") }
    func next() { go("next") }
    func back() { go("back") }

    /// Next and Previous play again what was paused, so they too have to be quiet at night.
    private func go(_ what: String) {
        let mine = device.choice
        Task {
            if what != "pause" {
                guard await device.isReady(for: mine) else { return }
            }
            await send([("do", what)], for: mine)
        }
    }

    /// "Stop after this one".
    func stopAfterThis(_ isOn: Bool) {
        let mine = device.choice
        Task { await send([("do", "last"), ("on", isOn ? "1" : "0")], for: mine) }
    }

    /// Not if something else has been chosen before its turn comes.
    private func send(_ form: [(String, String)], for choice: Int) async {
        let outcome = await ask("POST", "/playlists", form: form, while: { choice == self.device.choice })
        if case .dropped = outcome { return }
        if !take(outcome) { complain(problem(outcome)) }
    }

    // MARK: - Keeping

    /// Returns the list's id, or nil when it was not kept: then the editor stays open.
    func save(_ list: OwnPlaylist) async -> String? {
        let before = Set((reply?.own ?? []).map { $0.id })
        let outcome = await ask("POST", "/playlists", form: list.form)
        if case .code(409) = outcome {
            complain("The Hatch has room for \(reply?.ownMax ?? 12) playlists of your own. Remove one first.")
            return nil
        }
        guard take(outcome) else {
            complain(problem(outcome))
            return nil
        }
        // The answer has all lists, and does not say which of them is the new one.
        let own = reply?.own ?? []
        let saved = own.first { $0.id == list.id } ?? own.first { !before.contains($0.id) }
        guard let id = saved?.id else { return list.id ?? "" }
        let tracks = list.rows.map { TrackReply.Track(name: $0.sound, min: $0.minutes) }
        rows[id] = TrackReply(id: id, state: "ready", tracks: tracks)
        return id
    }

    /// Takes a list off the Hatch. An online one stays in the music account.
    func remove(_ id: String) async -> Bool {
        let outcome = await ask("POST", "/playlists", form: [("do", "remove"), ("id", id)])
        guard take(outcome) else {
            complain(problem(outcome))
            return false
        }
        rows[id] = nil
        return true
    }

    /// One of the music account's.
    func add(_ list: ShelfReply.Online) async {
        let outcome = await ask("POST", "/playlists", form: [("do", "add"), ("id", list.id), ("name", list.name), ("image", list.image ?? "")])
        if case .code(409) = outcome { return complain("The Hatch has room for \(reply?.max ?? 24) playlists. Remove one first.") }
        if !take(outcome) { complain(problem(outcome)) }
    }

    /// The Hatch forgets the login that it keeps for online playlists. Its receiver does that a moment after it has answered.
    func signOut() async {
        let outcome = await ask("POST", "/playlists", form: [("do", "forget")])
        guard take(outcome) else { return complain(problem(outcome)) }
        for _ in 0..<8 where reply?.login == true {
            try? await Task.sleep(for: pause)
            await read()
        }
    }

    /// This list begins at bedtime in place of the bedtime sound, or no longer. Nothing begins while the schedule is off, so
    /// that comes on with it.
    func playAtBedtime(_ list: ShelfList, _ isOn: Bool) {
        let new = BedtimeList(id: isOn ? list.id : "", minutes: BedtimeList.minutes(for: list, now: reply?.minutes))
        Task {
            if await sendBedtime(new), isOn { device.startSchedule() }
        }
    }

    /// False: the Hatch did not take it, and the user has been told.
    func sendBedtime(_ list: BedtimeList) async -> Bool {
        let outcome = await ask("POST", "/playlists", form: list.form)
        if take(outcome) { return true }
        complain(problem(outcome))
        return false
    }

    // MARK: - Asking

    /// One request at a time, in the order of the taps: the Hatch has few connections. `isWanted` is asked when its turn has come.
    private func ask(_ method: String, _ path: String, form: [(String, String)] = [],
                     while isWanted: @MainActor () -> Bool = { true }) async -> Outcome {
        if isAsking {
            await withCheckedContinuation { waiting.append($0) }        // whoever is ready hands the turn over
        } else {
            isAsking = true
        }
        defer {
            if waiting.isEmpty { isAsking = false } else { waiting.removeFirst().resume() }
        }
        guard isWanted() else { return .dropped }
        let choice = device.choice
        guard let answer = try? await way.ask(method, path, form: form) else { return .silence }
        return answer.code == 200 ? .data(answer.data, choice: choice) : .code(answer.code)
    }

    private func problem(_ outcome: Outcome) -> String {
        switch outcome {
        case .code(401): "The Hatch wants its password."
        case .code(404) where reply == nil: "This Hatch can't play playlists yet. It needs the newest version."
        case .silence: "The Hatch isn't answering. Try again in a moment."
        default: "The Hatch didn't get that. Try again."
        }
    }

    /// While the Hatch cannot be reached, the line on the screen says it already.
    private func complain(_ text: String) {
        if device.listening.isOnline != false { device.say(text) }
    }

    /// What became of a tap. The Player shows the words under its title until they change.
    private func tell(_ text: String) {
        if viewers > 0 { device.speak(text) } else { device.say(text, for: 9) }
    }
}
