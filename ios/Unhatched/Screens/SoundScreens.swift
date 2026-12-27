import SwiftUI

struct SoundsScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model
    @State private var search = ""
    /// In the order they had when the screen was opened.
    @State private var recent: [String] = []
    @State private var isAddingOnline = false

    private var wanted: String { search.trimmingCharacters(in: .whitespaces) }

    var body: some View {
        List {
            // In the page, not `searchable`: that would go into the bars, where the buttons need the room.
            Section { SearchField(text: $search, prompt: "Search sounds") }
            if wanted.isEmpty {
                // First, so that the lower buttons do not lie on it when the page opens.
                volume
                if let shelf = model.shelf { PlaylistRows(device: device, shelf: shelf, isAddingOnline: $isAddingOnline) }
                everything
            } else {
                results
            }
        }
        .scrollDismissesKeyboard(.immediately)
        .onAppear {
            if recent.isEmpty { recent = device.kept.recentSounds }
            model.shelf?.refresh()
        }
        .sheet(isPresented: $isAddingOnline) {
            if let shelf = model.shelf { OnlinePicker(device: device, shelf: shelf) }
        }
    }

    private var volume: some View {
        Section {
            LevelRow.number(device, "Volume", ID.volume, by: 2)
            if device.state.hasTimer { LinkRow(name: "Sleep timer", detail: timer, screen: .timer) }
        }
        .asRows()
    }

    @ViewBuilder
    private var everything: some View {
        let known = device.state.sounds, groups = SoundGroup.offered(known)
        sounds("Favorites", device.kept.favourites.filter { known.contains($0) })
        if recent.count > 1 { sounds("Recently played", recent.filter { known.contains($0) }) }
        sounds(groups.count == 1 ? "All sounds" : SoundGroup.first, groups.first?.sounds ?? [])
        if groups.count > 1 {
            Section {
                ForEach(groups.dropFirst()) { group in
                    LinkRow(name: group.name, detail: "\(group.sounds.count)", picture: group.sounds.first.map { SoundKind(of: $0) },
                            screen: .soundGroup(group.name))
                }
            } header: {
                Text("All sounds").textCase(nil)
            }
            .asRows()
        }
    }

    @ViewBuilder
    private var results: some View {
        let sounds = device.state.sounds.filter { $0 != "Off" && $0.localizedCaseInsensitiveContains(wanted) }
        let lists = (model.shelf?.lists ?? []).filter { $0.name.localizedCaseInsensitiveContains(wanted) }
        Section {
            if sounds.isEmpty, lists.isEmpty { Text("Nothing with that name.").foregroundStyle(Color.dim) }
            if let shelf = model.shelf {
                ForEach(lists) { PlaylistLine(shelf: shelf, list: $0) }
            }
            ForEach(sounds, id: \.self) { SoundLine(device: device, sound: $0) }
        }
        .asRows()
    }

    private var timer: String {
        let left = device.state.minutesLeft
        return left > 0 ? "Off in \(left) min" : "Off"
    }

    @ViewBuilder
    private func sounds(_ title: String, _ names: [String]) -> some View {
        if !names.isEmpty {
            Section {
                ForEach(names, id: \.self) { SoundLine(device: device, sound: $0) }
            } header: {
                Text(title).textCase(nil)
            }
            .asRows()
        }
    }
}

/// A search field that stands in a list, as a piece of glass of its own.
struct SearchField: View {
    @Binding var text: String
    let prompt: String

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass").foregroundStyle(Color.dim).accessibilityHidden(true)
            TextField(prompt, text: $text, prompt: Text(prompt).foregroundStyle(Color.dim))
                .foregroundStyle(Color.bright)
                .autocorrectionDisabled()
                .submitLabel(.search)
                .accessibilityIdentifier("search")
            if !text.isEmpty {
                Button { text = "" } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(Color.dim).frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("Clear the search")
            }
        }
        .padding(.horizontal, 16)
        .frame(minHeight: 48)
        .glassButton()
        .listRowInsets(EdgeInsets())
        .listRowBackground(Color.clear)
    }
}

// MARK: - Playlists

/// The playlists among the sounds; nothing when this Hatch has none to offer.
private struct PlaylistRows: View {
    let device: Device
    let shelf: Shelf
    @Binding var isAddingOnline: Bool
    @Environment(AppModel.self) private var model
    @State private var isShowingAll = false

    private static let few = 5

    /// Online music is turned on on the Hatch's own page. Until then there is nothing online to add.
    private var hasOnline: Bool { shelf.reply?.source != nil || shelf.reply?.login == true }

    var body: some View {
        if shelf.reply != nil {
            let lists = shelf.lists
            Section {
                ForEach(isShowingAll ? lists : Array(lists.prefix(Self.few))) { PlaylistLine(shelf: shelf, list: $0) }
                if !isShowingAll, lists.count > Self.few {
                    row("Show all \(lists.count)", "chevron.down") { isShowingAll = true }
                }
                if shelf.canKeepOwn { row("New playlist", "plus") { model.open(.newPlaylist) } }
                if hasOnline { row("Add an online playlist", "globe") { isAddingOnline = true } }
            } header: {
                Text("Playlists").textCase(nil)
            }
            .asRows()
        }
        if let packs = model.packs, packs.reply != nil {
            Section {
                LinkRow(name: "Sound packs", detail: packs.packs.isEmpty ? "Add stories" : "\(packs.packs.count)", picture: .story, screen: .packs)
            }
            .asRows()
        }
    }

    private func row(_ name: String, _ symbol: String, _ act: @escaping @MainActor () -> Void) -> some View {
        Button { act() } label: { ActionLabel(name, symbol) }
    }
}

/// A playlist: a tap opens it and changes nothing, the button at the end plays it.
private struct PlaylistLine: View {
    let shelf: Shelf
    let list: ShelfList
    @Environment(AppModel.self) private var model

    private var isOn: Bool { shelf.current == list.id }

    var body: some View {
        HStack(spacing: 12) {
            Button { model.open(.playlist(list.id)) } label: { name }
                .accessibilityLabel("\(list.name), \(isOn ? spoken : list.detail)")
                .accessibilityHint("Opens the playlist")
            if isOn, !shelf.isPaused {
                Image(systemName: "speaker.wave.2.fill").foregroundStyle(Color.coral).frame(width: 44, height: 44).accessibilityHidden(true)
            } else {
                Button { play() } label: {
                    Image(systemName: "play.circle").font(.title2).foregroundStyle(Color.bright).frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityLabel("Play \(list.name)")
            }
        }
        .buttonStyle(.borderless)           // or a tap anywhere in the row would press both
    }

    private var name: some View {
        HStack(spacing: 12) {
            if !list.isOwn { Cover(address: list.cover, others: shelf.pictures(of: list.id), size: 40) }
            if list.isPack { SoundPicture(kind: .story, size: 40) }
            VStack(alignment: .leading, spacing: 2) {
                Text(list.name).fontWeight(isOn ? .semibold : .regular).foregroundStyle(Color.bright)
                Text(isOn && shelf.isStarting ? "Starting..." : list.detail).font(.subheadline).foregroundStyle(Color.dim)
            }
            .multilineTextAlignment(.leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }

    private var spoken: String {
        if shelf.isStarting { return "starting" }
        return shelf.isPaused ? "paused" : "playing"
    }

    private func play() {
        shelf.device.once("list") {
            if isOn, shelf.resumeIfPaused() { return }
            shelf.play(list.id)
        }
    }
}

/// The playlists of the music account: a tap puts one on the Hatch or takes it away.
private struct OnlinePicker: View {
    let device: Device
    let shelf: Shelf
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""
    @State private var isDone = false

    var body: some View {
        NavigationStack {
            List {
                if shelf.account?.known == true {
                    Section { SearchField(text: $search, prompt: "Search your playlists") }
                    Section { lists }.asRows()
                } else {
                    Section { Text(words).foregroundStyle(Color.dim) }.asRows()
                }
            }
            .scrollContentBackground(.hidden)
            // As in ScreenView: a list must not touch the edge of the safe area.
            .contentMargins(.horizontal, 15, for: .scrollContent)
            .padding(.horizontal, 1)
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle("Online playlists")
            .navigationBarTitleDisplayMode(.inline)
            .withNotes(of: device)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark") { dismiss() }
                }
            }
        }
        .task {
            guard shelf.reply?.login != false else { return }
            await shelf.readAccount()
            isDone = true
        }
    }

    private var words: String {
        if shelf.reply?.login == false { return ShelfState.noLogin.words() }
        return isDone ? "The Hatch did not get your playlists. Try again in a few minutes." : "Getting your playlists..."
    }

    @ViewBuilder
    private var lists: some View {
        let wanted = search.trimmingCharacters(in: .whitespaces)
        let found = (shelf.account?.lists ?? []).filter { wanted.isEmpty || $0.name.localizedCaseInsensitiveContains(wanted) }
        if found.isEmpty { Text(wanted.isEmpty ? "There are no playlists in your account." : "No playlist with that name.").foregroundStyle(Color.dim) }
        ForEach(found) { list in
            let have = shelf.list(list.id)
            ChoiceRow(name: list.title, isOn: have != nil) { flip(list, isHere: have != nil) }
                .disabled(have?.isAuto == true)     // here because of its name
        }
    }

    private func flip(_ list: ShelfReply.Online, isHere: Bool) {
        Task {
            if isHere { _ = await shelf.remove(list.id) } else { await shelf.add(list) }
        }
    }
}

struct SoundGroupScreen: View {
    let device: Device
    let name: String

    var body: some View {
        let sounds = SoundGroup.offered(device.state.sounds).first { $0.name == name }?.sounds ?? []
        let kind = SoundKind.shared(by: sounds)
        List {
            Section {
                ForEach(sounds, id: \.self) { SoundLine(device: device, sound: $0, hasPicture: kind == nil) }
            } header: {
                // The same picture on every row says nothing: here it is once, and large.
                if let kind { SoundPicture(kind: kind, size: 96).frame(maxWidth: .infinity).padding(.bottom, 8) }
            }
            .asRows()
        }
    }
}

/// A sound: a tap plays it on the Hatch, the star keeps it among the favorites.
private struct SoundLine: View {
    let device: Device
    let sound: String
    var hasPicture = true

    var body: some View {
        let playing = device.state.nowPlaying
        let isOn = playing?.kind == .sound && playing?.name == sound, isFavourite = device.kept.favourites.contains(sound)
        HStack {
            Button { device.play(sound) } label: {
                HStack(spacing: 12) {
                    if hasPicture { SoundPicture(sound: sound, size: 40) }
                    Text(sound).fontWeight(isOn ? .semibold : .regular).foregroundStyle(Color.bright)
                    if isOn { Image(systemName: "speaker.wave.2.fill").foregroundStyle(Color.coral).accessibilityHidden(true) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .accessibilityAddTraits(isOn ? .isSelected : [])
            Button { device.toggleFavourite(sound) } label: {
                Image(systemName: isFavourite ? "star.fill" : "star").foregroundStyle(isFavourite ? Color.coral : Color.dim)
                    .frame(width: 44, height: 44).contentShape(Rectangle())
                    .padding(.vertical, -6)             // into the row's own margin, which stays as low as it was
            }
            .accessibilityLabel(isFavourite ? "Remove \(sound) from favorites" : "Add \(sound) to favorites")
        }
        .buttonStyle(.borderless)           // or a tap anywhere in the row would press both
    }
}

struct TimerScreen: View {
    let device: Device

    private struct Time: Identifiable {
        let minutes: Int
        let name: String
        var id: Int { minutes }
    }

    private static let times = [
        Time(minutes: 10, name: "10 min"), Time(minutes: 20, name: "20 min"), Time(minutes: 30, name: "30 min"),
        Time(minutes: 45, name: "45 min"), Time(minutes: 60, name: "1 hour"), Time(minutes: 90, name: "1\u{bd} hours"),
        Time(minutes: 120, name: "2 hours"), Time(minutes: 180, name: "3 hours"),
    ]

    var body: some View {
        let left = device.state.minutesLeft
        List {
            Section {
                Text(words).foregroundStyle(Color.bright)
                if left > 0 {
                    Button("Stop the timer") { start(0, "The timer is off.") }
                }
            }
            .asRows()
            Section {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 88), spacing: 8)], spacing: 8) {
                    ForEach(offered) { time in
                        Button { start(time.minutes, "Off in \(time.name).") } label: { Text(time.name).frame(maxWidth: .infinity) }
                            .buttonStyle(ChipStyle())
                    }
                }
                .padding(.vertical, 6)
                HatchToggle.of(device, "Turn the light off, too", ID.timerLight)
            } footer: {
                Text("You can put the phone away. The timer ends early when bedtime, a nap or wake-up time starts.")
            }
            .asRows()
        }
    }

    private var offered: [Time] {
        let most = device.state.limits(ID.timer, within: 0...480).upperBound
        return Self.times.filter { Double($0.minutes) <= most }
    }

    private func start(_ minutes: Int, _ spoken: String) {
        let sent = device.setNumber(ID.timer, to: Double(minutes))
        Task { if await sent.value { device.speak(spoken) } }
    }

    private var words: String {
        let state = device.state, left = state.minutesLeft
        let hasSound = state.nowPlaying != nil, hasLight = state.timerTakesLight
        var what = ""
        if hasSound && hasLight { what = "The sound and the light go off" } else if hasSound { what = "The sound goes off" } else if hasLight { what = "The light goes off" }
        if left > 0 {
            return what.isEmpty ? "There is nothing to turn off yet. Start a sound within two minutes, or the timer ends."
                : "\(what) in \(left == 1 ? "a minute" : "\(left) minutes")."
        }
        if !what.isEmpty { return "\(what) after" }
        return state.light.isOn ? "Start a sound first, or turn on \"Turn the light off, too\"." : "Start a sound or the light, then set the timer here."
    }
}
