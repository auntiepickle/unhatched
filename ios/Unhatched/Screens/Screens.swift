import SwiftUI

/// The screens that open from the home.
enum Screen: Hashable {
    case light, clock
    case sounds, soundGroup(String), timer, packs
    case player, playlist(String), newPlaylist, editPlaylist(String)
    case schedule, bedtimeLight, wakeLight, zones
    case scenes, newScene, editScene(String)
    case settings, buttons, music, hatch

    /// It has changes that must not get lost: no Full screen, no swipe back, no tap on the lamp.
    var isEditor: Bool {
        switch self {
        case .newScene, .editScene, .newPlaylist, .editPlaylist: true
        default: false
        }
    }

    /// On an upright iPhone the lamp stays above it: what is chosen here shows on the lamp. Lists need all of the page.
    var keepsLamp: Bool {
        switch self {
        case .light, .clock, .player: true
        default: false
        }
    }

    /// It brings its own `pageBar` or `editorBar`, and says itself what waits for the Hatch (`needsHatch`).
    var hasOwnBar: Bool {
        switch self {
        case .player, .playlist: true
        default: isEditor
        }
    }

    var title: String {
        switch self {
        case .light: "Light"
        case .clock: "Clock"
        case .sounds: "Sounds"
        case .soundGroup(let name): name
        case .timer: "Sleep timer"
        case .packs: "Sound packs"
        case .player: "Player"
        case .playlist(let id): id.hasPrefix("pack-") ? "Sound pack" : "Playlist"
        case .newPlaylist: "New playlist"
        case .editPlaylist: "Edit playlist"
        case .schedule: "Schedule"
        case .bedtimeLight: "Light at bedtime"
        case .wakeLight: "Light at wake-up"
        case .zones: "Time zone"
        case .scenes: "Scenes"
        case .newScene: "New scene"
        case .editScene: "Edit scene"
        case .settings: "Settings"
        case .buttons: "Buttons"
        case .music: "Music"
        case .hatch: "This Hatch"
        }
    }
}

struct ScreenView: View {
    let device: Device
    let screen: Screen
    @Environment(AppModel.self) private var model

    var body: some View {
        page
            .scrollContentBackground(.hidden)
            // 16 points at each side, as the panels of the home and the player's head. One of them lies outside the list: a list
            // that touches the edge of the safe area reaches below it, and its cards then end under the iPhone Duo's column.
            .contentMargins(.horizontal, 15, for: .scrollContent)
            .padding(.horizontal, 1)
            .clearLowerEdge()
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle(screen.title)
            .navigationBarTitleDisplayMode(.inline)
            .withNotes(of: device)
    }

    @ViewBuilder
    private var page: some View {
        if screen.hasOwnBar {
            content
        } else if screen == .settings {
            content.pageBar(device)
        } else {
            content.needsHatch(device).pageBar(device, screen == .sounds ? soundActions : [])
        }
    }

    private var soundActions: [BarItem] {
        guard Shelf.hasScreens, let shelf = model.shelf else { return [] }
        let new = BarItem(title: "New playlist", symbol: "plus") { model.open(.newPlaylist) }.needing(device)
        let player = BarItem(title: "Player", symbol: "music.note.list") { model.open(.player) }
        return shelf.canKeepOwn ? [new, player] : [player]
    }

    @ViewBuilder
    private var content: some View {
        switch screen {
        case .light: LightScreen(device: device)
        case .clock: ClockScreen(device: device)
        case .sounds: SoundsScreen(device: device)
        case .soundGroup(let name): SoundGroupScreen(device: device, name: name)
        case .timer: TimerScreen(device: device)
        case .packs: if let packs = model.packs { PacksScreen(device: device, packs: packs) }
        case .schedule: ScheduleScreen(device: device)
        case .bedtimeLight: ScheduleLightScreen(device: device, isMorning: false)
        case .wakeLight: ScheduleLightScreen(device: device, isMorning: true)
        case .zones: ZoneScreen(device: device)
        case .scenes: ScenesScreen(device: device)
        case .newScene: SceneEditor(device: device, scene: newScene, savedName: nil, from: nil)
        case .editScene(let name): SceneEditor(device: device, scene: scene(name), savedName: device.kept.scene(named: name)?.name, from: name)
        case .settings: SettingsScreen(device: device)
        case .buttons: ButtonsScreen(device: device)
        case .music: MusicScreen(device: device)
        case .hatch: HatchScreen(device: device)
        case .player: withShelf { PlayerScreen(device: device, shelf: $0, id: nil) }
        case .playlist(let id): withShelf { PlayerScreen(device: device, shelf: $0, id: id) }
        case .newPlaylist: withShelf { PlaylistEditor(device: device, shelf: $0, id: nil) }
        case .editPlaylist(let id): withShelf { PlaylistEditor(device: device, shelf: $0, id: id) }
        }
    }

    /// It is there as long as the Hatch is.
    @ViewBuilder
    private func withShelf<Page: View>(@ViewBuilder _ page: (Shelf) -> Page) -> some View {
        if let shelf = model.shelf { page(shelf) }
    }

    /// What the Hatch does now, with a name that is free.
    private var newScene: HatchScene {
        let names = device.scenes.map(\.name)
        var scene = device.state.asScene
        scene.name = "My scene"
        var number = 2
        while names.contains(scene.name) {
            scene.name = "My scene \(number)"
            number += 1
        }
        return scene
    }

    private func scene(_ name: String) -> HatchScene {
        device.scenes.first { $0.name == name } ?? HatchScene(name: name)
    }
}

/// A row that opens the next screen, with what is set there.
struct LinkRow: View {
    let name: String
    var detail = ""
    /// The picture of a sound that is behind it.
    var picture: SoundKind?
    let screen: Screen

    var body: some View {
        NavigationLink(value: screen) {
            LabeledContent {
                Text(detail).foregroundStyle(Color.dim)
            } label: {
                HStack(spacing: 12) {
                    if let picture { SoundPicture(kind: picture, size: 40) }
                    Text(name).foregroundStyle(Color.bright)
                }
            }
        }
    }
}

extension View {
    /// A line of explanation under a group.
    func asFootnote() -> some View { font(.footnote).foregroundStyle(Color.dim) }

    /// The ground of the rows in every list.
    func asRows() -> some View { listRowBackground(Color.surface) }
}

// MARK: - Light

struct LightScreen: View {
    let device: Device

    var body: some View {
        List {
            Section { colours }.asRows()
            if device.state.hasTimer {
                Section { LinkRow(name: "Sleep timer", detail: timer, screen: .timer) }.asRows()
            }
            Section {
                Picker("Effect", selection: Binding(get: { device.state.light.effect }, set: { device.setEffect($0) })) {
                    ForEach(effects, id: \.self) { Text(LightEffect.label($0)).tag($0) }
                }
                .pickerStyle(.inline)
                .labelsHidden()
                effectLevels
            } header: {
                Text("Effect").textCase(nil)
            } footer: {
                Text(effectNote)
            }
            .asRows()
        }
    }

    @ViewBuilder
    private var colours: some View {
        let state = device.state, light = state.light
        HatchToggle("Light", isOn: light.isOn) { isOn in
            if isOn { device.lightOn() } else { device.lightOff() }
        }
        LevelRow(device: device, name: "Brightness", key: ID.light, now: light.isOn ? Double(light.percent) : 1, range: 1...100,
                 isOff: !light.isOn) { device.setBrightness($0) }
        Swatches(presets: LightPreset.all, isChosen: { state.isLit(as: $0) }, own: light.colour, isOwn: isOwn,
                 pick: { device.use($0) }, pickOwn: { device.setColour($0) })
    }

    private var timer: String {
        let left = device.state.minutesLeft
        return left > 0 ? "Off in \(left) min" : "Off"
    }

    @ViewBuilder
    private var effectLevels: some View {
        let effect = device.state.light.effect
        if effect == LightEffect.sound { LevelRow.number(device, "Softness", ID.softness) }
        if effect == LightEffect.sound || effect == LightEffect.beat { LevelRow.number(device, "How much", ID.depth) }
        if effect == LightEffect.beat {
            LevelRow.number(device, "How often", ID.beatOften)
            howLong
        }
    }

    private var effectNote: String {
        switch device.state.light.effect {
        case LightEffect.sound: "Works while the clock is on. For some sounds it also picks the color."
        case LightEffect.beat: "Works while the clock is on."
        default: ""
        }
    }

    private var isOwn: Bool {
        let state = device.state
        return state.light.isOn && !LightPreset.all.contains { state.isLit(as: $0) }
    }

    private var effects: [String] {
        let known = device.state[ID.light]?.options ?? []
        return LightEffect.all.filter { known.isEmpty || known.contains($0) }
    }

    /// The Hatch counts it in milliseconds, 40 to 600.
    @ViewBuilder
    private var howLong: some View {
        if let time = device.state.number(ID.beatLong) {
            LevelRow(device: device, name: "How long", key: ID.beatLong, now: ((time - 40) / 5.6).rounded(), by: 5) {
                device.setNumber(ID.beatLong, to: 40 + $0 * 5.6)
            }
        }
    }
}

// MARK: - Clock

struct ClockScreen: View {
    let device: Device

    var body: some View {
        let state = device.state, isOn = state.isOn(ID.clock), face = state.value(ID.face, or: "Clock")
        List {
            Section {
                HatchToggle("Clock", isOn: isOn) { device.turnClock(on: $0) }
                if isOn { LevelRow.number(device, "Brightness", ID.clockBrightness, within: 1...100) }
            } footer: {
                if !isOn {
                    Text("The clock is off. Pick a face to turn it on. While it is off, light effects hold still and messages don't show.")
                }
            }
            .asRows()
            ForEach(FaceGroup.all) { group in
                let faces = offered(group, face)
                if !faces.isEmpty {
                    Section {
                        ForEach(faces, id: \.self) { one in
                            ChoiceRow(name: FaceGroup.label(one), isOn: isOn && one == face) { device.pickFace(one) }
                        }
                        if faces.contains(face) { words(face) }
                    } header: {
                        Text(group.name).textCase(nil)
                    } footer: {
                        if faces.contains(face), face != "Clock" { Text("After a restart the Hatch shows the time again.") }
                    }
                    .asRows()
                }
            }
            if state.has(ID.message) {
                Section {
                    SendText(name: "Message", prompt: "Up to 40 letters", limit: 40, start: "") { text in
                        if !text.trimmingCharacters(in: .whitespaces).isEmpty { device.write(ID.message, text) }
                    }
                } header: {
                    Text("Show a message once").textCase(nil)
                }
                .asRows()
            }
        }
    }

    private func offered(_ group: FaceGroup, _ face: String) -> [String] {
        let known = device.state[ID.face]?.options ?? []
        return group.faces.filter { known.contains($0) && ($0 != "Custom" || face == "Custom") }
    }

    /// What a face needs to know.
    @ViewBuilder
    private func words(_ face: String) -> some View {
        let text = device.state.value(ID.faceText)
        switch face {
        case "Ticker":
            SendText(name: "Moving text", prompt: "Text to show", limit: 60, start: text) { device.write(ID.faceText, $0) }
            if let pause = device.state.number(ID.tickerSpeed) {
                LevelRow(device: device, name: "Speed", key: ID.tickerSpeed, now: ((1000 - pause) / 9).rounded(), by: 5) {
                    device.setNumber(ID.tickerSpeed, to: 1000 - $0 * 9)
                }
            }
        case "Text":
            SendText(name: "Still text", prompt: "Up to 4 letters", limit: 4, start: String(text.prefix(4))) { device.write(ID.faceText, $0) }
        case "Talk":
            if let expression = device.state[ID.expression] {
                Picker("Expression", selection: Binding(get: { expression.value }, set: { device.choose(ID.expression, $0) })) {
                    ForEach(expression.options, id: \.self) { Text($0 == "Talk" ? "Follows the voice" : $0).tag($0) }
                }
            }
        default:
            EmptyView()
        }
    }
}

/// One of several, with a mark at the one that is chosen.
struct ChoiceRow: View {
    let name: String
    let isOn: Bool
    let choose: () -> Void

    var body: some View {
        Button(action: choose) {
            HStack {
                Text(name).foregroundStyle(Color.bright)
                Spacer()
                if isOn { Image(systemName: "checkmark").foregroundStyle(Color.coral).accessibilityHidden(true) }
            }
            .contentShape(Rectangle())
        }
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

/// Words for the clock. They go to the Hatch with Show, not while they are typed.
private struct SendText: View {
    let name: String
    let prompt: String
    let limit: Int
    let send: (String) -> Void
    @State private var text: String
    @FocusState private var isFocused: Bool

    init(name: String, prompt: String, limit: Int, start: String, send: @escaping (String) -> Void) {
        self.name = name
        self.prompt = prompt
        self.limit = limit
        self.send = send
        _text = State(initialValue: start)
    }

    var body: some View {
        HStack {
            TextField(name, text: $text, prompt: Text(prompt).foregroundStyle(Color.dim))
                .focused($isFocused)
                .submitLabel(.done)
                .onSubmit(show)
                .onChange(of: text) { _, new in
                    if new.count > limit { text = String(new.prefix(limit)) }
                }
            Button("Show", action: show).buttonStyle(.bordered)
        }
    }

    private func show() {
        isFocused = false
        send(text)
    }
}
