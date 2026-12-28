import SwiftUI

/// A playlist of the Hatch's own sounds: its name, the sounds in their order, how long each plays, and what comes then. The
/// Hatch gets it with Save, and not before.
struct PlaylistEditor: View {
    let device: Device
    let shelf: Shelf
    /// nil: a new one.
    let id: String?
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var isStill
    /// As it was opened; nil until the Hatch has told it.
    @State private var before: OwnPlaylist? = nil
    @State private var name = ""
    @State private var lines: [Line] = []
    @State private var end = OwnPlaylist.End.last
    @State private var isAdding = false
    @State private var isAsking = false
    @State private var isSaving = false

    /// The same sound can be in a list twice, so each row has a number of its own.
    struct Line: Identifiable {
        let id = UUID()
        var row: OwnPlaylist.Row
    }

    private var draft: OwnPlaylist { OwnPlaylist(id: id, name: name, rows: lines.map { $0.row }, end: end) }
    private var isChanged: Bool { before != nil && draft != before }

    private var canSave: Bool {
        let hasName = !name.trimmingCharacters(in: .whitespaces).isEmpty
        return hasName && !lines.isEmpty && isChanged && !isSaving && device.isCurrent
    }

    var body: some View {
        List {
            nameSection
            soundSection
            endSection
        }
        .environment(\.editMode, .constant(.active))        // the handles are always there
        .scrollDismissesKeyboard(.immediately)
        .needsHatch(device)
        .editorBar(canSave: canSave, barItems, cancel: { cancel() }, save: { save() })
        .sheet(isPresented: $isAdding) {
            SoundPicker(device: device, count: lines.count, add: { add($0) }, takeBack: { takeBack($0) })
        }
        .alert("Leave without saving?", isPresented: $isAsking) {
            Button("Leave") { close() }
            Button("Stay", role: .cancel) {}
        }
        .task { await open() }
    }

    private var barItems: [BarItem] {
        [BarItem(title: "Add sounds", symbol: "plus") { isAdding = true }.needing(device)]
    }

    // MARK: - Its parts

    private var nameSection: some View {
        Section {
            TextField("Name of the playlist", text: $name)
                .foregroundStyle(Color.bright)
                .autocorrectionDisabled()
                .submitLabel(.done)
                .onChange(of: name) { _, new in
                    let fitted = OwnPlaylist.fitted(new)
                    if fitted != new { name = fitted }
                }
                .accessibilityIdentifier("playlist-name")
        } header: {
            Text("Name").textCase(nil)
        }
        .asRows()
    }

    private var soundSection: some View {
        Section {
            ForEach(lines) { line in lineRow(line).asRows() }
                .onMove { from, to in lines.move(fromOffsets: from, toOffset: to) }
            if before == nil {
                Text("Getting the sounds...").foregroundStyle(Color.dim).asRows()
            } else if lines.count < OwnPlaylist.most {
                Button { isAdding = true } label: { ActionLabel("Add sounds", "plus") }
                    .buttonStyle(.borderless)
                    .asRows()
            }
        } header: {
            Text("Sounds").textCase(nil)
        } footer: {
            if lines.count >= OwnPlaylist.most { Text("A playlist can have \(OwnPlaylist.most) sounds.") }
        }
    }

    private var endSection: some View {
        Section {
            ForEach(OwnPlaylist.End.allCases, id: \.self) { one in
                ChoiceRow(name: one.label, isOn: one == end) { end = one }
            }
            .buttonStyle(.borderless)
        } header: {
            Text("When it's over").textCase(nil)
        } footer: {
            Text(draft.summary).accessibilityIdentifier("playlist-summary")
        }
        .asRows()
    }

    private func lineRow(_ line: Line) -> LineRow {
        let at = lines.firstIndex { $0.id == line.id } ?? 0
        return LineRow(row: line.row, goesOn: draft.goesOn(at), isFirst: at == 0, isLast: at == lines.count - 1,
                       setLength: { set($0, of: line.id) }, move: { move(line.id, by: $0) }, remove: { remove(line.id) })
    }

    // MARK: - Changes

    private func add(_ sound: String) {
        guard lines.count < OwnPlaylist.most else { return }
        lines.append(Line(row: OwnPlaylist.row(sound)))
    }

    /// The one that was added last.
    private func takeBack(_ sound: String) {
        if let at = lines.lastIndex(where: { $0.row.sound == sound }) { lines.remove(at: at) }
    }

    private func set(_ minutes: Int, of id: UUID) {
        guard let at = lines.firstIndex(where: { $0.id == id }) else { return }
        lines[at].row.minutes = minutes
    }

    private func move(_ id: UUID, by step: Int) {
        guard let at = lines.firstIndex(where: { $0.id == id }), lines.indices.contains(at + step) else { return }
        withAnimation(isStill ? nil : .answer) { lines.swapAt(at, at + step) }
        device.speak("Now number \(at + step + 1)")
    }

    private func remove(_ id: UUID) {
        withAnimation(isStill ? nil : .answer) { lines.removeAll { $0.id == id } }
    }

    // MARK: - Opening and closing

    private func open() async {
        guard before == nil else { return }
        var list = OwnPlaylist(id: nil, name: shelf.freeName, rows: [])
        if let id {
            await shelf.showRows(of: id)                    // another phone may have changed it
            if Task.isCancelled { return }
            guard let known = shelf.own(id) else {
                device.say("The Hatch didn't tell what is in this playlist. Try again.")
                return close()
            }
            list = known
        }
        name = list.name
        lines = list.rows.map { Line(row: $0) }
        end = list.end
        before = draft
    }

    private func cancel() {
        if isChanged { isAsking = true } else { close() }
    }

    private func save() {
        guard canSave else { return }
        isSaving = true
        Task {
            let saved = await shelf.save(draft)
            isSaving = false
            if let saved { finish(saved) }                  // else the Hatch's answer is on the screen, and this stays open
        }
    }

    private var isInFront: Bool {
        guard let last = model.screens.last else { return false }
        return id == nil ? last == .newPlaylist : last.isEditor
    }

    private func close() {
        if isInFront { model.screens.removeLast() }
    }

    /// A new playlist is shown at once, so that it can be played.
    private func finish(_ saved: String) {
        guard isInFront else { return }
        var screens = model.screens
        screens.removeLast()
        // One that somebody has removed meanwhile can come back with another id.
        if let id, id != saved, screens.last == .playlist(id) { screens.removeLast() }
        if id != saved, !saved.isEmpty { screens.append(.playlist(saved)) }
        model.screens = screens
    }
}

/// One sound of the list. The handle at its end is iOS's; everything else is in the menu, for those who cannot drag.
private struct LineRow: View {
    let row: OwnPlaylist.Row
    /// It is the last one and plays until somebody stops it.
    let goesOn: Bool
    let isFirst: Bool
    let isLast: Bool
    let setLength: @MainActor (Int) -> Void
    let move: @MainActor (Int) -> Void
    let remove: @MainActor () -> Void

    private var length: String { goesOn ? "goes on" : OwnPlaylist.words(minutes: row.minutes) }

    var body: some View {
        HStack {
            Text(row.sound).foregroundStyle(Color.bright)
            Spacer(minLength: 8)
            Menu {
                choices
            } label: {
                HStack(spacing: 4) {
                    Text(length)
                    Image(systemName: "chevron.up.chevron.down").font(.caption)
                }
                .foregroundStyle(Color.coral)
                .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                .contentShape(Rectangle())
            }
            .accessibilityLabel("\(row.sound), \(length)")
        }
    }

    @ViewBuilder
    private var choices: some View {
        if !goesOn {
            Picker("How long", selection: Binding<Int>(get: { row.minutes }, set: { setLength($0) })) {
                ForEach(OwnPlaylist.lengths(of: row.sound), id: \.self) { minutes in
                    Text(OwnPlaylist.words(minutes: minutes).asSentence).tag(minutes)
                }
            }
        }
        Button("Move up", systemImage: "arrow.up") { move(-1) }.disabled(isFirst)
        Button("Move down", systemImage: "arrow.down") { move(1) }.disabled(isLast)
        Button("Remove", systemImage: "minus.circle") { remove() }
    }
}

/// The Hatch's sounds, to put several into a list one after the other. No alarms: a child sleeps beside it.
private struct SoundPicker: View {
    let device: Device
    /// In the list already.
    let count: Int
    let add: @MainActor (String) -> Void
    let takeBack: @MainActor (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""
    /// The ones added since this was opened.
    @State private var added: [String] = []

    private var isFull: Bool { count >= OwnPlaylist.most }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    SearchField(text: $search, prompt: "Search sounds")
                } footer: {
                    if isFull { Text("A playlist can have \(OwnPlaylist.most) sounds.") }
                }
                groups
            }
            .scrollDismissesKeyboard(.immediately)
            .scrollContentBackground(.hidden)
            // As in ScreenView: a list must not touch the edge of the safe area.
            .contentMargins(.horizontal, 15, for: .scrollContent)
            .padding(.horizontal, 1)
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle("Add sounds")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark") { dismiss() }
                }
            }
        }
    }

    @ViewBuilder
    private var groups: some View {
        let all = OwnPlaylist.offered(device.state.sounds)
        let wanted = search.trimmingCharacters(in: .whitespaces)
        if wanted.isEmpty {
            ForEach(all) { group in
                let kind = SoundKind.shared(by: group.sounds)
                Section {
                    ForEach(group.sounds, id: \.self) { sound in soundRow(sound, hasPicture: kind == nil) }
                } header: {
                    HStack(spacing: 10) {
                        if let kind { SoundPicture(kind: kind, size: 32) }
                        Text(group.name).textCase(nil)
                    }
                }
                .asRows()
            }
        } else {
            Section {
                let found = Self.found(wanted, in: all)
                if found.isEmpty { Text("No sound with that name.").foregroundStyle(Color.dim) }
                ForEach(found, id: \.self) { sound in soundRow(sound) }
            }
            .asRows()
        }
    }

    /// Some sounds are in two groups.
    private static func found(_ wanted: String, in groups: [SoundGroup]) -> [String] {
        var names: [String] = []
        for sound in groups.flatMap({ $0.sounds }) where sound.localizedCaseInsensitiveContains(wanted) && !names.contains(sound) {
            names.append(sound)
        }
        return names
    }

    private func soundRow(_ sound: String, hasPicture: Bool = true) -> some View {
        let isAdded = added.contains(sound)
        return Button { choose(sound) } label: {
            HStack(spacing: 12) {
                if hasPicture { SoundPicture(sound: sound, size: 40) }
                Text(sound).foregroundStyle(Color.bright)
                Spacer()
                if isAdded { Text("Added").font(.subheadline).foregroundStyle(Color.coral) }
                Image(systemName: isAdded ? "checkmark.circle.fill" : "plus.circle")
                    .foregroundStyle(isAdded ? Color.coral : Color.dim).accessibilityHidden(true)
            }
            .contentShape(Rectangle())
        }
        .disabled(isFull && !isAdded)
        .accessibilityLabel(isAdded ? "Take \(sound) out again" : "Add \(sound)")
    }

    /// A second tap takes it back.
    private func choose(_ sound: String) {
        if added.contains(sound) {
            added.removeAll { $0 == sound }
            takeBack(sound)
        } else if !isFull {
            added.append(sound)
            add(sound)
        }
    }
}
