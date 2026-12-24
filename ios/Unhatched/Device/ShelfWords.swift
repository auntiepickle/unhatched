import Foundation

// What the app says about playlists: the table in section 4 of the design.

extension ShelfState {
    /// The Hatch is still at it.
    var isOnTheWay: Bool { self == .starting || self == .connecting || self == .loading }

    /// The playlist does not play, and will not by itself.
    var isTrouble: Bool {
        switch self {
        case .offline, .noAnswer, .noLogin, .gone, .empty, .unplayable, .unknown: true
        default: false
        }
    }

    /// `list` and `sound` are names. `minutesLeft` nil: it goes on until somebody stops it.
    func words(list: String = "the playlist", sound: String = "", minutesLeft: Int? = nil) -> String {
        switch self {
        case .idle: return "Not playing. Choose a sound or a playlist."
        case .starting: return "The Hatch has just started. Online playlists work in about a minute and a half. Its own sounds work now."
        case .connecting, .loading: return "Starting \(list). This can take half a minute."
        case .playing:
            if sound.isEmpty { return "From \(list)" }
            return sound + (minutesLeft.map { ", \($0) min left" } ?? ", until you stop it")
        case .paused: return "Paused"
        case .last: return "Stops after this one"
        case .ended: return "\(list) is over.".asSentence
        case .offline: return "The Hatch can't reach the internet. Its own sounds work."
        case .noAnswer: return "The music service isn't answering. Try again in a few minutes."
        case .noLogin:
            return "The Hatch isn't signed in for online playlists. How to sign it in: Settings, \"Music\"."
        case .gone: return "The Hatch can't open \(list). It was deleted, or it is private in another account."
        case .empty: return "\(list) has no songs.".asSentence
        case .unplayable: return "None of the songs in \(list) can be played here."
        case .missing: return "\(sound.isEmpty ? "A sound" : sound) isn't on this Hatch. The next one plays."
        case .noNames: return "This playlist is private. Names appear as songs play."
        case .fallback: return "\(list) couldn't start, so \(sound.isEmpty ? "another sound" : sound) is playing.".asSentence
        case .unknown: return "The Hatch couldn't start \(list). Try again."
        }
    }
}

extension Shelf {
    /// The song or the sound that plays, or the list that was to play.
    var title: String {
        if isStarting, let list = lastList { return list.name }
        if let song = track, !song.name.isEmpty { return song.name }
        if let playing = device.state.nowPlaying { return playing.parts.title }
        if current != nil || phase.isTrouble || phase == .ended { return lastList?.name ?? "" }
        return ""
    }

    /// What a playlist's picture can be: its own, else the one of its song that plays, else of its first song.
    func pictures(of list: String) -> [String] {
        let playing = reply?.now == list ? reply?.at?.id : nil
        return ["playlist:" + list, playing, rows[list]?.rows.first?.id].compactMap { $0 }
    }

    /// Who plays it.
    var artist: String {
        if isStarting { return "" }
        if let song = track, !song.name.isEmpty { return song.by ?? "" }
        return device.state.nowPlaying?.parts.by ?? ""
    }

    /// "3 of 74", and what comes after it.
    var place: String {
        guard !isStarting, let id = current, let row = self.row(in: id), let all = rows[id]?.rows, all.count > 1 else { return "" }
        let here = "\(row + 1) of \(all.count)"
        guard phase != .last, row + 1 < all.count, !all[row + 1].name.isEmpty else { return here }
        return here + ", next: " + all[row + 1].name
    }

    /// The words under the title, until they change.
    var line: String {
        let state = phase, name = lastList?.name ?? "the playlist"
        switch state {
        case .idle:
            return soundLine ?? state.words()
        case .connecting, .loading:
            return lastList?.isOwn == true ? "Starting..." : state.words(list: name)
        case .playing:
            return "From " + name + (lastList?.isOwn == true ? ownLeft : "")
        case .missing:
            return state.words(list: name, sound: missingSound)
        case .fallback:
            let bedtime = reply.flatMap { list($0.bedtime)?.name }
            return state.words(list: bedtime ?? name, sound: device.state.nowPlaying?.name ?? "")
        default:
            // What went wrong is over when something else plays.
            if current == nil, state.isTrouble || state == .ended, let soundLine { return soundLine }
            return state.words(list: name)
        }
    }

    /// One line for the home: "Rain, 18 min left", "Paused", or nothing.
    var homeLine: String {
        let state = phase
        if state == .paused { return state.words() }
        if isStarting { return line }
        guard device.state.nowPlaying != nil || isBusy else { return "" }
        let timer = device.state.minutesLeft
        var left: [Int] = timer > 0 ? [timer] : []
        if lastList?.isOwn == true, let minutesLeft { left.append(minutesLeft) }
        guard let first = left.min() else { return title }
        return ShelfState.playing.words(sound: title, minutesLeft: first)
    }

    /// The same on the list's own page, which has the list's name above it: "The Paper Boat, 4 min left".
    var lineInList: String {
        guard phase == .playing else { return line }
        let left = lastList?.isOwn == true ? ownLeft : ""
        return (track.flatMap { $0.name.isEmpty ? nil : $0.name } ?? "Playing") + left
    }

    /// What the play button starts: the playlist or the sound that was on last.
    var playStarts: String { lastToPlay?.name ?? device.lastSound }

    /// The song or the sound of the list that is on, as far as the Hatch has told it.
    var track: TrackReply.Track? {
        guard let id = current, let row = self.row(in: id) else { return nil }
        return rows[id]?.rows[row]
    }

    /// For what plays without a list; nil when nothing does.
    private var soundLine: String? {
        guard let playing = device.state.nowPlaying else { return nil }
        let left = device.state.minutesLeft
        if left > 0 { return "\(left) min left" }
        return playing.kind == .sound ? "Until you stop it" : ""
    }

    private var ownLeft: String {
        if let minutesLeft { return ", \(minutesLeft) min left" }
        guard let id = current, let row = self.row(in: id), lastList?.end == .last, row + 1 == rows[id]?.rows.count else { return "" }
        return ", until you stop it"
    }

    /// The one that was left out is the last one before the row that plays now.
    private var missingSound: String {
        guard let id = current, let tracks = rows[id]?.rows else { return "" }
        let known = Set(device.state.sounds), now = reply?.at?.n ?? 0
        let gone = tracks.indices.filter { !known.contains(tracks[$0].name) }
        guard let which = gone.last(where: { $0 <= now }) ?? gone.last else { return "" }
        return tracks[which].name
    }
}

extension ShelfReply.Online {
    /// "Hatch: Bedtime Stories" is here because of its first word, which says nothing in the app.
    var title: String {
        let short = name.replacingOccurrences(of: "^hatch\\s*[:\\-]?\\s*", with: "", options: [.regularExpression, .caseInsensitive])
        return short.trimmingCharacters(in: .whitespaces).isEmpty ? name : short
    }

    /// Its picture is on the internet, and the phone gets it from there: only from the address that the Hatch gives, and only
    /// by https. The Hatch has the whole address, or the picture's number and its source has the rest.
    func cover(from source: Source?) -> URL? {
        guard let image, !image.isEmpty else { return nil }
        return source?.picture(image) ?? Source.safe(image)
    }
}

extension OwnPlaylist {
    static func words(minutes: Int) -> String { minutes == 0 ? "once" : "\(minutes) min" }

    /// The last one goes on when the list is over, so how long it was to play does not count.
    func goesOn(_ row: Int) -> Bool { end == .last && row == rows.count - 1 }

    /// "Brahms once, then Rain until you stop it."
    var summary: String {
        guard let first = rows.first else { return "No sounds yet." }
        var parts = rows.indices.map { row -> String in
            goesOn(row) ? "\(rows[row].sound) until you stop it" : "\(rows[row].sound) \(Self.words(minutes: rows[row].minutes))"
        }
        if parts.count > 3 { parts = [parts[0], "\(parts.count - 2) more", parts[parts.count - 1]] }
        switch end {
        case .last: break
        case .again: parts.append(rows.count == 1 ? "\(first.sound) again" : "all of it again")
        case .stop: parts.append("quiet")
        }
        return parts.joined(separator: ", then ") + "."
    }
}

extension OwnPlaylist.End {
    var label: String {
        switch self {
        case .last: "Keep the last one on"
        case .again: "Start again"
        case .stop: "Stop"
        }
    }
}
