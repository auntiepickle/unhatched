import SwiftUI

/// In a choice of sounds that has playlists, too: the web page writes them the same way.
enum SoundTag {
    static func of(_ list: String) -> String { "list:" + list }
    static func name(_ list: String?) -> String { list.map { "Playlist: " + $0 } ?? "A playlist" }
    /// The playlist's id; nil when it is a sound.
    static func list(in tag: String) -> String? { tag.hasPrefix("list:") ? String(tag.dropFirst("list:".count)) : nil }
}

struct ScenesScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model

    var body: some View {
        let scenes = device.scenes, own = scenes.filter { !HatchScene.isBuiltIn($0.name) }
        List {
            Section {
                ForEach(scenes.filter { HatchScene.isBuiltIn($0.name) }, id: \.name) { SceneRow(device: device, scene: $0, summary: summary(of: $0)) }
            } footer: {
                Text("Tap a scene to start it. Your changes to them stay on this iPhone.")
            }
            .asRows()
            if !own.isEmpty {
                Section {
                    ForEach(own, id: \.name) { SceneRow(device: device, scene: $0, summary: $0.summary) }
                } header: {
                    Text("Your scenes").textCase(nil)
                }
                .asRows()
            }
            Section {
                NavigationLink("Save what's on now as a scene", value: Screen.newScene).foregroundStyle(Color.bright)
            }
            .asRows()
        }
    }

    /// The Hatch starts its own bedtime with the playlist that is set under Schedule.
    private func summary(of scene: HatchScene) -> String {
        guard scene.name == HatchScene.bedtime.name, device.kept.scene(named: scene.name) == nil, device.state.has(ID.startBedtime),
              let shelf = model.shelf, let reply = shelf.reply, let list = shelf.list(reply.bedtime) else { return scene.summary }
        var shown = scene
        shown.use(list: HatchScene.List(id: list.id, name: list.name))
        return shown.summary
    }
}

/// A tap starts the scene; the button at the end changes it.
private struct SceneRow: View {
    let device: Device
    let scene: HatchScene
    let summary: String
    @Environment(AppModel.self) private var model

    var body: some View {
        let isOn = device.runningScene == scene.name
        HStack(spacing: 14) {
            TwiceButton(needsAsking: device.state.rouses(scene)) {
                device.once("scene \(scene.name)") { device.start(scene) }
            } label: { isAsking in
                HStack(spacing: 14) {
                    SceneDot(light: scene.light, size: 18)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(isAsking ? "Tap again, it is bright" : scene.name).foregroundStyle(isAsking ? Color.coral : Color.bright)
                        Text(summary).asFootnote()
                    }
                    Spacer(minLength: 0)
                    if isOn { Image(systemName: "checkmark").foregroundStyle(Color.coral).accessibilityHidden(true) }
                }
                .contentShape(Rectangle())
            }
            .accessibilityAddTraits(isOn ? .isSelected : [])
            Button { model.screens.append(.editScene(scene.name)) } label: {
                Image(systemName: "slider.horizontal.3").frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityLabel("Change \(scene.name)")
        }
        .buttonStyle(.borderless)           // or a tap anywhere in the row would press both
    }
}

/// A scene names what it changes and leaves the rest alone. This phone keeps it with Save, and not before.
struct SceneEditor: View {
    let device: Device
    /// The name under which this phone keeps it already.
    let savedName: String?
    /// The scene it was opened from; nil for a new one.
    let from: String?
    @Environment(AppModel.self) private var model
    @State private var scene: HatchScene
    /// As it was opened. Kept here, because `scene` in `init` is what the Hatch does by now.
    @State private var before: HatchScene
    @State private var isAsking = false
    @State private var isReplacing = false

    init(device: Device, scene: HatchScene, savedName: String?, from: String?) {
        self.device = device
        self.savedName = savedName
        self.from = from
        _scene = State(initialValue: scene)
        _before = State(initialValue: scene)
    }

    private enum Part: String, CaseIterable, Identifiable {
        case leave = "Leave as it is", on = "On", off = "Off"
        var id: String { rawValue }
    }

    private static let leave = "Leave as it is"
    private static let lightKey = "scene-light"
    private static let volumeKey = "scene-volume"

    private var canSave: Bool { !name.isEmpty && device.isCurrent && (from == nil || scene != before) }

    var body: some View {
        rows
            .disabled(!device.isCurrent)
            .editorBar(canSave: canSave, cancel: { cancel() }, save: { save() })
            .alert("Leave without saving?", isPresented: $isAsking) {
                Button("Leave") { close() }
                Button("Stay", role: .cancel) {}
            }
            .alert("Replace \(name)?", isPresented: $isReplacing) {
                Button("Replace it") { keep() }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("Another scene has this name.")
            }
            .onAppear { model.shelf?.refresh() }
    }

    private var rows: some View {
        List {
            Section {
                TextField("Name of the scene", text: $scene.name)
                    .foregroundStyle(Color.bright)
                    .autocorrectionDisabled()
                    .submitLabel(.done)
                    .onChange(of: scene.name) { _, new in
                        if new.count > 30 { scene.name = String(new.prefix(30)) }
                    }
            } header: {
                Text("Name").textCase(nil)
            }
            .asRows()
            Section { lightRows }.asRows()
            Section { soundRows }.asRows()
            Section { clockRows }.asRows()
            Section {
                TwiceButton(needsAsking: device.state.rouses(scene)) { tryIt() } label: { isAsking in
                    Text(isAsking ? "Tap again, it is bright" : "Try it")
                }
            } footer: {
                Text("\"Try it\" runs the scene on the Hatch now.")
            }
            .asRows()
            if let savedName {
                let isBuiltIn = HatchScene.isBuiltIn(savedName)
                Section {
                    TwiceButton { remove(savedName) } label: { isAsking in
                        Text(isAsking ? (isBuiltIn ? "Tap again to bring it back" : "Tap again to delete")
                             : (isBuiltIn ? "Bring back the original" : "Delete scene"))
                    }
                }
                .asRows()
            }
        }
    }

    // MARK: - Its parts

    private var lightPart: Part {
        guard let light = scene.light else { return .leave }
        return light.isOn ? .on : .off
    }

    @ViewBuilder
    private var lightRows: some View {
        partPicker("Light", lightPart) { part in
            guard part != .leave else {
                scene.light = nil
                return
            }
            change { $0.on = part == .on }
        }
        if let light = scene.light, light.isOn {
            LevelRow(device: device, name: "Brightness", key: Self.lightKey, now: Double(light.percent), range: 1...100) { percent in
                change { $0.brightness = percent }
            }
            Swatches(presets: LightPreset.all, isChosen: { $0.matches(light.colour, isWhite: light.isWhite) }, own: light.colour,
                     isOwn: !LightPreset.all.contains { $0.matches(light.colour, isWhite: light.isWhite) },
                     pick: { preset in change { $0.use(preset) } },
                     pickOwn: { colour in change { $0.use(LightPreset(name: "", colour: colour)) } })
        }
    }

    private func change(_ edit: (inout HatchScene.Light) -> Void) {
        var light = scene.light ?? HatchScene.Light(on: true)
        edit(&light)
        scene.light = light
    }

    @ViewBuilder
    private var soundRows: some View {
        Picker("Sound", selection: Binding<String>(get: { soundTag }, set: { choose($0) })) {
            Text(Self.leave).tag(Self.leave)
            Text("Turn it off").tag("Off")
            ForEach(lists, id: \.id) { list in Text(SoundTag.name(list.name)).tag(SoundTag.of(list.id)) }
            ForEach(sounds, id: \.self) { sound in Text(sound).tag(sound) }
        }
        .pickerStyle(.navigationLink)
        .foregroundStyle(Color.bright)
        if isGone { Text("This playlist isn't on the Hatch any more.").asFootnote() }
        if scene.plays {
            LevelRow(device: device, name: "Volume", key: Self.volumeKey, now: (scene.volume ?? 25).rounded(),
                     range: device.state.limits(ID.volume), by: 2) { scene.volume = $0 }
        }
    }

    private var soundTag: String {
        if let list = scene.list { return SoundTag.of(list.id) }
        return scene.sound ?? Self.leave
    }

    private var sounds: [String] {
        var known = device.state.sounds.filter { $0 != "Off" }
        if let mine = scene.sound, mine != "Off", !known.contains(mine) { known.append(mine) }
        return known
    }

    /// The Hatch's playlists, and the one that the scene has already.
    private var lists: [HatchScene.List] {
        let known: [ShelfList] = model.shelf?.lists ?? []
        var all: [HatchScene.List] = known.map { HatchScene.List(id: $0.id, name: $0.name) }
        if let mine = scene.list, !all.contains(where: { $0.id == mine.id }) { all.insert(mine, at: 0) }
        return all
    }

    private var isGone: Bool {
        guard let list = scene.list, let shelf = model.shelf, shelf.reply != nil else { return false }
        return shelf.list(list.id) == nil
    }

    private func choose(_ tag: String) {
        if let id = SoundTag.list(in: tag) {
            if let list = lists.first(where: { $0.id == id }) { scene.use(list: list) }
        } else {
            scene.use(sound: tag == Self.leave ? nil : tag)
        }
    }

    private var clockPart: Part {
        guard let isOn = scene.clockDisplay else { return .leave }
        return isOn ? .on : .off
    }

    @ViewBuilder
    private var clockRows: some View {
        partPicker("Clock", clockPart) { part in
            scene.clockDisplay = part == .leave ? nil : part == .on
            if part != .on { scene.display = nil }
        }
        if scene.clockDisplay == true {
            Picker("Clock face", selection: Binding<String>(get: { scene.display ?? Self.leave },
                                                            set: { scene.display = $0 == Self.leave ? nil : $0 })) {
                Text(Self.leave).tag(Self.leave)
                ForEach(faces, id: \.self) { Text(FaceGroup.label($0)).tag($0) }
            }
            .foregroundStyle(Color.bright)
        }
    }

    private var faces: [String] {
        FaceGroup.all.flatMap { $0.faces }.filter { $0 != "Custom" || scene.display == "Custom" }
    }

    private func partPicker(_ name: String, _ now: Part, _ choose: @escaping @MainActor (Part) -> Void) -> some View {
        Picker(name, selection: Binding<Part>(get: { now }, set: { choose($0) })) {
            ForEach(Part.allCases) { part in Text(part.rawValue).tag(part) }
        }
        .foregroundStyle(Color.bright)
    }

    // MARK: - What is done with it

    private var name: String { scene.name.trimmingCharacters(in: .whitespaces) }

    /// Another scene has this name.
    private var isTaken: Bool { !name.isEmpty && name != from && device.scenes.contains { $0.name == name } }

    /// Plus and minus count a moment later: what was tapped last belongs to the scene, too.
    private func settle() {
        device.settle(Self.lightKey) { percent in change { $0.brightness = percent } }
        device.settle(Self.volumeKey) { scene.volume = $0 }
    }

    private func cancel() {
        settle()
        if scene != before { isAsking = true } else { close() }
    }

    private func save() {
        settle()
        guard canSave else { return }
        if isTaken { isReplacing = true } else { keep() }
    }

    /// Closes only when this phone has it.
    private func keep() {
        var new = scene
        new.name = name
        device.save(new, insteadOf: savedName)
        guard device.kept.scene(named: name) == new else {
            return device.say("This iPhone couldn't keep the scene. Try again.")
        }
        close()
    }

    private func tryIt() {
        settle()
        var now = scene
        // Under a name of its own: the Hatch runs "Bedtime" by its schedule, not by what is written here.
        now.name = name.isEmpty || name == HatchScene.bedtime.name ? "this scene" : name
        device.start(now)
    }

    private func remove(_ name: String) {
        device.removeScene(name)
        close()
    }

    private func close() {
        guard let last = model.screens.last, last.isEditor else { return }
        model.screens.removeLast()
    }
}
