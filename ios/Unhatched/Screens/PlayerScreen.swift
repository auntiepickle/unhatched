import SwiftUI

/// What plays, with its list, or any list to look at. Looking changes nothing: only the play buttons and the rows do.
struct PlayerScreen: View {
    let device: Device
    let shelf: Shelf
    /// The list to show; nil: the one that is on.
    let id: String?
    @Environment(AppModel.self) private var model
    @Environment(\.dynamicTypeSize) private var typeSize

    private var shown: String? { id ?? shelf.current }

    /// Its rows are read again for another list, and when the Hatch has said that it knows rows at all.
    private var wanted: String { shelf.knowsRows ? shown ?? "" : "" }

    var body: some View {
        // The head stands still and the list scrolls below it. With very large text there is no room for both.
        VStack(spacing: 0) {
            if !typeSize.isAccessibilitySize {
                PlayerHead(device: device, shelf: shelf, id: id, isPanel: true).padding(.horizontal, 10).padding(.vertical, 4)
            }
            PlayerList(device: device, shelf: shelf, id: id, shown: shown, hasHead: typeSize.isAccessibilitySize) { remove($0) }
        }
        .needsHatch(device)
        .pageBar(device, id == nil ? playerItems : listItems)
        .task(id: wanted) {
            if !wanted.isEmpty { await shelf.showRows(of: wanted) }
        }
        .onAppear {
            shelf.viewers += 1
            shelf.refresh()
        }
        .onDisappear { shelf.viewers -= 1 }
    }

    // MARK: - The bar

    private var playerItems: [BarItem] {
        var items: [BarItem] = []
        if shelf.canSkip {
            items.append(BarItem(title: "Previous", symbol: "backward.fill") { shelf.back() }.needing(device))
            if shelf.canPause { items.append(pauseItem) }
            items.append(BarItem(title: "Next", symbol: "forward.fill") { shelf.next() }.needing(device))
        }
        items.append(BarItem(title: "Sounds", symbol: "speaker.wave.2") { showSounds() })
        return items
    }

    private var listItems: [BarItem] {
        guard let id, let list = shelf.list(id) else { return [] }
        var items: [BarItem] = []
        if shelf.current != id {
            items.append(BarItem(title: "Play playlist", symbol: "play.fill", isImportant: true) {
                device.once("list") { shelf.play(id) }
            }.needing(device))
        } else if shelf.canPause {
            items.append(pauseItem)
        }
        if list.isOwn {
            items.append(BarItem(title: "Edit", symbol: "pencil") { model.open(.editPlaylist(id)) }.needing(device))
        }
        return items
    }

    /// It stays in its place, and is not called Play: that is the last button, which can start another sound.
    private var pauseItem: BarItem {
        if shelf.isPaused {
            return BarItem(title: "Resume", symbol: "play.fill", isImportant: true) {
                device.once("pause") { shelf.resumeIfPaused() }
            }.needing(device)
        }
        return BarItem(title: "Pause", symbol: "pause.fill", isImportant: true) {
            device.once("pause") { shelf.pausePlaying() }
        }.needing(device)
    }

    /// Back to the sounds when they lie below this screen already.
    private func showSounds() {
        if let at = model.screens.lastIndex(of: .sounds) {
            model.screens = Array(model.screens[...at])
        } else {
            model.open(.sounds)
        }
    }

    private func remove(_ id: String) {
        Task {
            guard await shelf.remove(id) else { return }
            if model.screens.last == .playlist(id) { model.screens.removeLast() }
        }
    }
}

/// The song and what the Hatch says about it, or the name of the list to look at.
private struct PlayerHead: View {
    let device: Device
    let shelf: Shelf
    let id: String?
    /// A panel of glass in front of the cover's colors; not in a list.
    var isPanel = false
    @State private var picture: URL?

    /// Only in the player, and only for a song from the internet.
    private var song: String { id == nil && !shelf.isStarting ? shelf.track?.id ?? "" : "" }

    /// The player, or a list that is on.
    private var isLive: Bool { id == nil || shelf.current == id }

    private var list: ShelfList? {
        if let id { return shelf.list(id) }
        return shelf.current == nil ? nil : shelf.lastList
    }

    private var title: String {
        if id == nil { return shelf.title }
        if let list { return list.name }
        return shelf.reply == nil ? "" : "This playlist is not on the Hatch any more."
    }

    private var line: String {
        if isLive { return shelf.line }
        // It was tapped here and did not start: say why.
        if shelf.phase.isTrouble, shelf.lastList?.id == id { return shelf.line }
        return list?.detail ?? ""
    }

    var body: some View {
        if isPanel {
            content.padding(.horizontal, 14).padding(.vertical, 12).glassPanel(radius: 26).background { CoverLight(picture: hasCover ? picture : nil) }
        } else {
            content
        }
    }

    private var hasCover: Bool { list.map { !$0.isOwn } ?? false }

    private var content: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 12) {
                if let list, !list.isOwn {
                    if song.isEmpty {
                        Cover(address: list.cover, others: shelf.pictures(of: list.id), size: 60) { picture = $0 }
                    } else {
                        Cover(address: nil, others: [song] + shelf.pictures(of: list.id), size: 96) { picture = $0 }
                    }
                }
                words
                Spacer(minLength: 0)
            }
            if !song.isEmpty { SongProgress(shelf: shelf) }
            if id == nil { LevelRow.number(device, "Volume", ID.volume, by: 2) }
        }
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: 2) {
            if !title.isEmpty {
                Text(title)
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(Color.bright)
                    .lineLimit(2)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("player-title")
            }
            if id == nil, !shelf.artist.isEmpty {
                Text(shelf.artist).font(.subheadline).foregroundStyle(Color.bright).lineLimit(2)
            }
            Text(line)
                .font(.subheadline)
                .foregroundStyle(Color.dim)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("player-line")
            if id == nil, !shelf.place.isEmpty {
                Text(shelf.place).font(.subheadline).foregroundStyle(Color.dim).lineLimit(2)
                    .accessibilityIdentifier("player-place")
            }
        }
    }
}

/// The cover once more, soft and dim: light for the glass in front of it. Dim, because the room is dark.
private struct CoverLight: View {
    let picture: URL?

    var body: some View {
        AsyncImage(url: picture) { image in
            image.resizable().scaledToFill()
        } placeholder: {
            Color.clear
        }
        .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity)
        .clipped()
        .blur(radius: 36)
        .opacity(0.5)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// How far the song is, and how long it takes.
private struct SongProgress: View {
    let shelf: Shelf

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { now in
            if let time = shelf.songTime(at: now.date) {
                VStack(spacing: 4) {
                    ProgressView(value: time.played, total: time.length).tint(.coral)
                    HStack {
                        Text(SongTime.words(time.played))
                        Spacer()
                        Text(SongTime.words(time.length))
                    }
                    .font(.footnote)
                    .foregroundStyle(Color.dim)
                    .monospacedDigit()
                }
                .padding(.top, 6)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Played")
                .accessibilityValue("\(SongTime.words(time.played)) of \(SongTime.words(time.length))")
                .accessibilityIdentifier("player-time")
            }
        }
    }
}

private struct PlayerList: View {
    let device: Device
    let shelf: Shelf
    let id: String?
    let shown: String?
    let hasHead: Bool
    let remove: @MainActor (String) -> Void
    /// The list that has been scrolled to its song. Once is enough: whoever looks around in it must not lose the place.
    @State private var scrolled: String? = nil

    private struct NumberedTrack: Identifiable {
        let id: Int
        let track: TrackReply.Track
    }

    private var playing: Int? { shown.flatMap { shelf.row(in: $0) } }

    var body: some View {
        ScrollViewReader { place in
            List {
                if hasHead {
                    Section { PlayerHead(device: device, shelf: shelf, id: id) }.asRows()
                }
                if id == nil { Section { settings }.asRows() }
                if let shown {
                    songs(of: shown)
                    ending(of: shown)
                    if id != nil { keeping(of: shown) }
                }
            }
            .onChange(of: playing, initial: true) { _, row in show(row, in: place) }
        }
    }

    /// The player opens at the song that plays.
    private func show(_ row: Int?, in place: ScrollViewProxy) {
        guard id == nil, let row, let shown, scrolled != shown else { return }
        scrolled = shown
        guard row > 0 else { return }
        Task {                                      // the rows have only just come
            try? await Task.sleep(for: .milliseconds(100))
            place.scrollTo(row, anchor: .center)
        }
    }

    @ViewBuilder
    private var settings: some View {
        if device.state.hasTimer { LinkRow(name: "Sleep timer", detail: timer, screen: .timer) }
        if shelf.canStopAfter {
            HatchToggle("Stop after this one", isOn: shelf.reply?.last == true) { shelf.stopAfterThis($0) }
        }
    }

    private var timer: String {
        let left = device.state.minutesLeft
        return left > 0 ? "Off in \(left) min" : "Off"
    }

    // MARK: - Its songs

    @ViewBuilder
    private func songs(of list: String) -> some View {
        let reply = shelf.rows[list], tracks = numbered(reply)
        if shelf.knowsRows {
            Section {
                ForEach(tracks) { one in
                    SongRow(number: one.id + 1, track: one.track, detail: detail(one.id, one.track, of: list), state: state(of: one.id, in: list)) {
                        shelf.play(list, row: one.id)
                    }
                }
                if tracks.isEmpty { Text(noSongs(reply, list)).foregroundStyle(Color.dim) }
            } footer: {
                if reply?.state == ShelfState.noNames.rawValue {
                    Text(ShelfState.noNames.words())
                } else if tracks.count >= 100 {
                    Text("The Hatch plays the first 100 songs.")
                }
            }
            .asRows()
        }
    }

    private func numbered(_ reply: TrackReply?) -> [NumberedTrack] {
        (reply?.rows ?? []).enumerated().map { NumberedTrack(id: $0.offset, track: $0.element) }
    }

    private func noSongs(_ reply: TrackReply?, _ list: String) -> String {
        let name = shelf.list(list)?.name ?? "This playlist"
        guard let reply, reply.state != ShelfState.loading.rawValue else { return "Getting the songs..." }
        let state = ShelfState(text: reply.state)
        return state.isTrouble ? state.words(list: name) : ShelfState.empty.words(list: name)
    }

    private func state(of row: Int, in list: String) -> SongRow.Mark {
        if shelf.startingRow(in: list) == row { return .starting }
        guard shelf.row(in: list) == row, shelf.startingRow(in: list) == nil else { return .number }
        return shelf.isPaused ? .paused : .playing
    }

    /// How long it plays. The last one of an own list goes on.
    private func detail(_ row: Int, _ track: TrackReply.Track, of list: String) -> String {
        if let minutes = track.min {
            let isLast = row + 1 == shelf.rows[list]?.rows.count
            return isLast && shelf.list(list)?.end == .last ? "goes on" : OwnPlaylist.words(minutes: minutes)
        }
        guard let seconds = track.s, seconds > 0 else { return "" }         // 0: nobody has told the Hatch yet
        return String(format: "%d:%02d", seconds / 60, seconds % 60)
    }

    // MARK: - Below them

    @ViewBuilder
    private func ending(of list: String) -> some View {
        if let end = shelf.list(list)?.end {
            Section {
                LabeledContent {
                    Text(end.label).foregroundStyle(Color.dim)
                } label: {
                    Text("When it's over").foregroundStyle(Color.bright)
                }
            } footer: {
                if let own = shelf.own(list) { Text(own.summary) }
            }
            .asRows()
        }
    }

    @ViewBuilder
    private func keeping(of id: String) -> some View {
        if let list = shelf.list(id) {
            Section {
                HatchToggle("Play it at bedtime", isOn: shelf.reply?.bedtime == id) { shelf.setBedtime($0 ? id : nil) }
            } footer: {
                Text("It takes the place of the bedtime sound. The time is under Schedule.")
            }
            .asRows()
            Section {
                if !list.isAuto {
                    TwiceButton { remove(id) } label: { isAsking in
                        Text(isAsking ? "Tap again to remove it" : "Remove playlist").foregroundStyle(Color.bright)
                    }
                }
            } footer: {
                if list.isAuto {
                    Text("It is here because its name in your music account begins with \"Hatch\".")
                } else if !list.isOwn {
                    Text("It stays in your music account.")
                }
            }
            .asRows()
        }
    }
}

/// A song of an online list, or a sound of an own one: a tap plays from there.
private struct SongRow: View {
    enum Mark { case number, starting, playing, paused }

    let number: Int
    let track: TrackReply.Track
    let detail: String
    let state: Mark
    let play: @MainActor () -> Void

    private var name: String { track.name.isEmpty ? "Song \(number)" : track.name }
    private var isOn: Bool { state == .playing || state == .paused }
    private var below: String { state == .starting ? "Starting..." : track.by ?? "" }

    var body: some View {
        Button { play() } label: {
            HStack(spacing: 12) {
                mark.frame(minWidth: 28)
                VStack(alignment: .leading, spacing: 2) {
                    Text(name).fontWeight(isOn ? .semibold : .regular).foregroundStyle(track.name.isEmpty && !isOn ? Color.dim : Color.bright)
                    if !below.isEmpty { Text(below).font(.subheadline).foregroundStyle(Color.dim) }
                }
                Spacer(minLength: 8)
                Text(detail).font(.subheadline).foregroundStyle(Color.dim).monospacedDigit()
            }
            .contentShape(Rectangle())
        }
        .accessibilityLabel(spoken)
        .accessibilityValue(detail)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }

    @ViewBuilder
    private var mark: some View {
        if isOn {
            Image(systemName: state == .paused ? "pause.fill" : "speaker.wave.2.fill").foregroundStyle(Color.coral)
        } else {
            Text("\(number)").foregroundStyle(Color.dim).monospacedDigit()
        }
    }

    /// "2, Rain, playing"
    private var spoken: String {
        var parts = ["\(number)", name]
        switch state {
        case .number: if let by = track.by, !by.isEmpty { parts.append(by) }
        case .starting: parts.append("starting")
        case .playing: parts.append("playing")
        case .paused: parts.append("paused")
        }
        return parts.joined(separator: ", ")
    }
}

/// The picture of an online playlist or a song, or a note while there is none.
struct Cover: View {
    let address: URL?
    /// What to ask the music service about when there is no address, the best one first.
    let others: [String]
    let size: CGFloat
    /// Which picture it is, for those who draw it, too.
    var shows: (@MainActor (URL?) -> Void)?
    @State private var found: URL?

    var body: some View {
        AsyncImage(url: address ?? found) { picture in
            picture.resizable().scaledToFill()
        } placeholder: {
            Image(systemName: "music.note").foregroundStyle(Color.dim)
        }
        .frame(width: size, height: size)
        .background(Color.surface2)
        .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        .accessibilityHidden(true)
        .onChange(of: address ?? found, initial: true) { _, picture in shows?(picture) }
        .task(id: others) {
            guard address == nil else { return }
            let new = await SongPicture.find(others)
            if !Task.isCancelled { found = new }
        }
    }
}
