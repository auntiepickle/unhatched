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
    @Environment(AppModel.self) private var model

    init(_ name: String, _ screen: Screen) {
        self.name = name
        self.screen = screen
    }

    var body: some View {
        Button { model.open(screen) } label: {
            HStack {
                Text(name)
                Spacer(minLength: 8)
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
    /// The sounds one is likely to want. Their order stays while one is looking at them.
    @State private var offered: [String] = []

    var body: some View {
        let playing = device.state.nowPlaying
        Text("Sound").modifier(Heading()).onAppear { offered = likely }
        if Shelf.hasScreens, let playing {
            PanelLink(playing.name, .player)
        } else {
            Text(playing?.name ?? "Not playing").foregroundStyle(playing == nil ? Color.dim : Color.bright).frame(minHeight: 44)
        }
        LevelRow.number(device, "Volume", ID.volume, by: 2)
        ChipGrid(minimum: 100) {
            ForEach(offered, id: \.self) { sound in
                let isOn = playing?.kind == .sound && playing?.name == sound
                Button { if !isOn { device.play(sound) } } label: { Text(sound).frame(maxWidth: .infinity) }
                    .buttonStyle(ChipStyle(isOn: isOn))
                    .accessibilityAddTraits(isOn ? .isSelected : [])
            }
        }
        PanelLink("All sounds", .sounds)
    }

    /// The family's favorites, then what played last, then the usual ones.
    private var likely: [String] {
        let known = Set(device.state.sounds)
        var names: [String] = []
        for name in device.kept.favourites + device.kept.recentSounds + SoundGroup.usual where known.contains(name) && !names.contains(name) {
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
