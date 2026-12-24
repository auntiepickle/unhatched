import SwiftUI

/// The quick controls of one tool, beside the lamp or below it. All the rest is one tap further, on its screen.
struct PanelView: View {
    let device: Device
    let panel: Panel
    /// Once is enough where several stand below each other.
    var hasNotice = true

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if hasNotice { ZoneNotice(device: device) }
            Group {
                switch panel {
                case .light: LightPanel(device: device)
                case .sound: SoundPanel(device: device)
                case .clock: ClockPanel(device: device)
                case .scenes: ScenesPanel(device: device)
                }
            }
            .needsHatch(device)
        }
        .foregroundStyle(Color.bright)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The name of a panel; for Light and Clock their switch, which says the same.
private struct Heading: ViewModifier {
    func body(content: Content) -> some View {
        content.font(.title2.weight(.semibold)).frame(minHeight: 44).accessibilityAddTraits(.isHeader)
    }
}

/// Opens a screen.
private struct PanelLink: View {
    let name: String
    let screen: Screen
    let detail: String
    @Environment(AppModel.self) private var model

    init(_ name: String, _ screen: Screen, detail: String = "") {
        self.name = name
        self.screen = screen
        self.detail = detail
    }

    var body: some View {
        Button { model.open(screen) } label: {
            HStack {
                Text(name)
                Spacer(minLength: 8)
                if !detail.isEmpty { Text(detail).foregroundStyle(Color.dim) }
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.dim).accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

private struct LightPanel: View {
    let device: Device
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let state = device.state, light = state.light
        let isOwn = light.isOn && !LightPreset.all.contains { state.isLit(as: $0) }
        HatchToggle("Light", isOn: light.isOn) { isOn in
            if isOn { device.lightOn() } else { device.lightOff() }
        }
        .modifier(Heading())
        if typeSize > .xLarge {
            Swatches(presets: LightPreset.home, isChosen: { state.isLit(as: $0) }, own: light.colour, isOwn: isOwn,
                     pick: { device.use($0) }, pickOwn: { device.setColour($0) })
        } else {
            SwatchRow(presets: LightPreset.home, isChosen: { state.isLit(as: $0) }, own: light.colour, isOwn: isOwn,
                      pick: { device.use($0) }, pickOwn: { device.setColour($0) })
        }
        LevelRow(device: device, name: "Brightness", key: ID.light, now: light.isOn ? Double(light.percent) : 1, range: 1...100,
                 isOff: !light.isOn) { device.setBrightness($0) }
        PanelLink("More colors and effects", .light)
    }
}

private struct SoundPanel: View {
    let device: Device
    @Environment(AppModel.self) private var model
    /// The sounds one is likely to want. Their order stays while one is looking at them.
    @State private var offered: [String] = []

    var body: some View {
        let playing = device.state.nowPlaying
        HStack(spacing: 16) {
            Text("Sound").modifier(Heading()).layoutPriority(1)
            Spacer(minLength: 0)
            if let playing {
                Button { model.open(Screen.player) } label: {
                    HStack(spacing: 8) {
                        Text(playing.name).lineLimit(1)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.dim).accessibilityHidden(true)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityHint("Opens the player")
            } else {
                Text("Not playing").foregroundStyle(Color.dim)
            }
        }
        .onAppear { offered = likely }
        LevelRow.number(device, "Volume", ID.volume, by: 2)
        ChipGrid(minimum: 100) {
            ForEach(lists) { list in
                let isOn = model.shelf?.current == list.id
                Button {
                    device.once("list") {
                        guard let shelf = model.shelf else { return }
                        if isOn { shelf.resumeIfPaused() } else { shelf.play(list.id) }
                    }
                } label: {
                    Label(list.name, systemImage: "music.note.list").frame(maxWidth: .infinity)
                }
                .buttonStyle(ChipStyle(isOn: isOn))
                .accessibilityAddTraits(isOn ? .isSelected : [])
            }
            ForEach(offered.prefix(6 - lists.count), id: \.self) { sound in
                let isOn = playing?.kind == .sound && playing?.name == sound
                Button { if !isOn { device.play(sound) } } label: { Text(sound).frame(maxWidth: .infinity) }
                    .buttonStyle(ChipStyle(isOn: isOn))
                    .accessibilityAddTraits(isOn ? .isSelected : [])
            }
        }
        PanelLink("All sounds", .sounds)
        if device.state.hasTimer {
            let left = device.state.minutesLeft
            PanelLink("Sleep timer", .timer, detail: left > 0 ? "Off in \(left) min" : "")
        }
    }

    /// The playlist that was on last, and the one for bedtime. They take the place of two sounds.
    private var lists: [ShelfList] {
        guard let shelf = model.shelf else { return [] }
        let known = [shelf.lastToPlay, shelf.reply.flatMap { shelf.list($0.bedtime) }].compactMap { $0 }
        return known.count == 2 && known[0].id == known[1].id ? [known[0]] : known
    }

    /// The family's favorites, then what played last, then the usual ones.
    private var likely: [String] {
        let known = Set(device.state.sounds)
        var names: [String] = []
        for name in device.kept.favourites + device.kept.recentSounds + SoundGroup.usual(device.state.sounds) where known.contains(name) && !names.contains(name) {
            names.append(name)
        }
        return Array(names.prefix(6))
    }
}

private struct ClockPanel: View {
    let device: Device
    @State private var offered: [String] = []

    var body: some View {
        let state = device.state, isOn = state.isOn(ID.clock), face = state.value(ID.face, or: "Clock")
        HatchToggle("Clock", isOn: isOn) { device.turnClock(on: $0) }
            .modifier(Heading())
            .onAppear { offered = likely }
        if isOn { LevelRow.number(device, "Clock brightness", ID.clockBrightness, within: 1...100) }
        ChipGrid(minimum: 100) {
            ForEach(offered, id: \.self) { one in
                let isChosen = isOn && one == face
                Button { device.pickFace(one) } label: { Text(FaceGroup.label(one)).frame(maxWidth: .infinity) }
                    .buttonStyle(ChipStyle(isOn: isChosen))
                    .accessibilityAddTraits(isChosen ? .isSelected : [])
            }
        }
        PanelLink("All faces", .clock)
    }

    /// The time, the face that is chosen, and the quiet ones; not those that need words first.
    private var likely: [String] {
        let known = device.state[ID.face]?.options ?? [], face = device.state.value(ID.face, or: "Clock")
        var names: [String] = []
        for name in ["Clock", face] + FaceGroup.all.flatMap(\.faces) where known.contains(name) && !names.contains(name) {
            if name == face || !FaceGroup.needWords.contains(name) { names.append(name) }
        }
        return Array(names.prefix(6))
    }
}

private struct ScenesPanel: View {
    let device: Device

    var body: some View {
        Text("Scenes").modifier(Heading())
        ChipGrid(minimum: 140) {
            ForEach(device.scenes, id: \.name) { SceneChip(device: device, scene: $0) }
        }
        PanelLink("Edit scenes", .scenes)
    }
}

/// One tap starts the scene; two, when it would light a dark room.
private struct SceneChip: View {
    let device: Device
    let scene: HatchScene

    var body: some View {
        let isOn = device.runningScene == scene.name
        TwiceButton(needsAsking: device.state.rouses(scene)) {
            device.once("scene \(scene.name)") { device.start(scene) }
        } label: { isAsking in
            HStack(spacing: 9) {
                SceneDot(light: scene.light, size: 14)
                Text(isAsking ? "Bright. Tap again" : scene.name)
                Spacer(minLength: 0)
            }
        }
        .buttonStyle(ChipStyle(isOn: isOn))
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}
