import Accessibility
import SwiftUI
import UIKit

// The pieces that the screens are made of. All of them show what the Hatch has reported; none keeps a value of its own.

extension Color {
    init(_ colour: RGB) { self.init(red: colour.r / 255, green: colour.g / 255, blue: colour.b / 255) }
}

/// How bright, how loud: a slider with plus and minus beside it, for one thumb in the dark. While a finger holds it the
/// screen follows the finger, and the Hatch gets the value when the finger lets go. A touch on the bar changes nothing:
/// next to a sleeping child that could be the volume at 97 percent.
struct LevelSlider: View {
    let device: Device
    let name: String
    /// The control's id, for `Device.drafts`.
    let key: String
    let now: Double
    var range: ClosedRange<Double> = 0...100
    var by: Double = 1
    var symbols = (less: "minus", more: "plus")
    let send: @MainActor (Double) -> Void
    @State private var isHeld = false

    private var value: Double { clamped(device.drafts[key] ?? now) }

    var body: some View {
        HStack(spacing: 4) {
            button(symbols.less, "\(name) down", -by)
            Slider(value: Binding(get: { value }, set: { moved(to: $0.rounded()) }), in: range) {
                Text(name)
            } onEditingChanged: { held in
                isHeld = held
                if !held { device.settle(key, send) }
            }
            .accessibilityValue("\(Int(value)) percent")
            button(symbols.more, "\(name) up", by)
        }
    }

    private func button(_ symbol: String, _ label: String, _ step: Double) -> some View {
        Button { device.step(key, to: clamped(value + step), send) } label: {
            Image(systemName: symbol).font(.body.weight(.medium)).frame(width: 44, height: 44).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .buttonRepeatBehavior(.enabled)         // holding it goes on
        .accessibilityLabel(label)
    }

    private func moved(to new: Double) {
        if isHeld { device.draft(key, clamped(new)) } else { device.step(key, to: clamped(new), send) }
    }

    private func clamped(_ value: Double) -> Double { min(range.upperBound, max(range.lowerBound, value)) }
}

/// The same in a list, with its name and its value over it.
struct LevelRow: View {
    let device: Device
    let name: String
    let key: String
    let now: Double
    var range: ClosedRange<Double> = 0...100
    var by: Double = 1
    var isOff = false
    let send: @MainActor (Double) -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(name)
                Spacer()
                Text(isOff && device.drafts[key] == nil ? "Off" : "\(Int(device.drafts[key] ?? now))%")
                    .foregroundStyle(Color.dim)
                    .monospacedDigit()
            }
            .accessibilityHidden(true)
            LevelSlider(device: device, name: name, key: key, now: now, range: range, by: by, send: send)
        }
        .foregroundStyle(Color.bright)
    }

    /// One of the Hatch's own numbers, with the limits it reports; nothing when it has no such number.
    @ViewBuilder
    static func number(_ device: Device, _ name: String, _ id: String, by: Double = 5, within widest: ClosedRange<Double> = 0...100) -> some View {
        if let now = device.state.number(id) {
            LevelRow(device: device, name: name, key: id, now: now.rounded(), range: device.state.limits(id, within: widest), by: by) { value in
                device.setNumber(id, to: value)
            }
        }
    }
}

/// A switch of the Hatch: it shows the Hatch's state, and a tap asks for the other one.
struct HatchToggle: View {
    let name: String
    let isOn: Bool
    let flip: @MainActor (Bool) -> Void

    init(_ name: String, isOn: Bool, flip: @escaping @MainActor (Bool) -> Void) {
        self.name = name
        self.isOn = isOn
        self.flip = flip
    }

    var body: some View {
        Toggle(name, isOn: Binding(get: { isOn }, set: { flip($0) }))
            .tint(Color.coral)
            .foregroundStyle(Color.bright)
    }

    /// nothing when this Hatch has no such switch.
    @ViewBuilder
    static func of(_ device: Device, _ name: String, _ id: String) -> some View {
        if device.state.has(id) {
            HatchToggle(name, isOn: device.state.isOn(id)) { device.turn(id, on: $0) }
        }
    }
}

/// One of several short choices. It lies on a panel of glass or in a list, so it is not glass itself.
struct ChipStyle: ButtonStyle {
    var isOn = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.subheadline.weight(.semibold))
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .foregroundStyle(isOn ? Color.ground : Color.bright)
            .padding(.horizontal, 12)
            .frame(minWidth: 46, minHeight: 46)
            .background(isOn ? Color.coral : Color.white.opacity(0.1), in: Capsule())
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

/// As many beside each other as there is room for. Nothing to push sideways: the page stands still. With larger text fewer
/// fit into a line.
struct ChipGrid<Content: View>: View {
    @ScaledMetric(relativeTo: .subheadline) private var scale: CGFloat = 1
    private let minimum: CGFloat
    private let content: Content

    init(minimum: CGFloat, @ViewBuilder content: () -> Content) {
        self.minimum = minimum
        self.content = content()
    }

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: min(300, minimum * scale)), spacing: 8)], spacing: 8) { content }
    }
}

/// What would light a dark room, or cannot be undone, asks twice: the first tap changes the words on the button.
struct TwiceButton<Label: View>: View {
    var needsAsking = true
    let action: @MainActor () -> Void
    @ViewBuilder let label: (Bool) -> Label
    @State private var askedAt: Date? = nil

    var body: some View {
        Button {
            guard needsAsking else { return action() }
            guard let last = askedAt else {
                askedAt = .now
                AccessibilityNotification.Announcement("Tap again to confirm.").post()
                return
            }
            // A double tap is one tap: nobody has read the question yet.
            guard Date.now.timeIntervalSince(last) > 0.6 else { return }
            askedAt = nil
            action()
        } label: {
            label(askedAt != nil)
        }
        .task(id: askedAt) {
            guard askedAt != nil else { return }
            try? await Task.sleep(for: .seconds(6))
            if !Task.isCancelled { askedAt = nil }
        }
    }
}

/// The colours to choose from, each with its name.
struct Swatches: View {
    let presets: [LightPreset]
    let isChosen: (LightPreset) -> Bool
    let own: RGB
    /// The colour is on, and it is none of these.
    var isOwn = false
    let pick: @MainActor (LightPreset) -> Void
    /// nil: no colour of one's own here.
    let pickOwn: (@MainActor (RGB) -> Void)?
    @ScaledMetric(relativeTo: .caption) private var scale: CGFloat = 1

    var body: some View {
        // Fewer in a line with larger text, or a name would break in the middle of a word.
        LazyVGrid(columns: [GridItem(.adaptive(minimum: min(125, 72 * max(1, scale))), spacing: 4, alignment: .top)], spacing: 8) {
            ForEach(presets) { preset in
                let isOn = isChosen(preset)
                Button { pick(preset) } label: { Swatch(name: preset.name, colour: Color(preset.colour), isOn: isOn) }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isOn ? .isSelected : [])
            }
            if let pickOwn { OwnColour(colour: own, isOn: isOwn, pick: pickOwn) }
        }
        .padding(.vertical, 6)
    }
}

/// The same in one line, for a panel: as many as there is room for, and the colour of one's own at the end.
struct SwatchRow: View {
    let presets: [LightPreset]
    let isChosen: (LightPreset) -> Bool
    let own: RGB
    let isOwn: Bool
    let pick: @MainActor (LightPreset) -> Void
    let pickOwn: @MainActor (RGB) -> Void

    var body: some View {
        ViewThatFits(in: .horizontal) {
            row(6)
            row(5)
            row(4)
            row(3)
        }
    }

    private func row(_ count: Int) -> some View {
        HStack(alignment: .top, spacing: 4) {
            ForEach(Array(presets.prefix(count))) { preset in
                let isOn = isChosen(preset)
                Button { pick(preset) } label: { Swatch(name: preset.name, colour: Color(preset.colour), isOn: isOn) }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isOn ? .isSelected : [])
                    .frame(minWidth: 60, idealWidth: 60, maxWidth: .infinity)
            }
            OwnColour(colour: own, isOn: isOwn, pick: pickOwn)
                .frame(minWidth: 60, idealWidth: 60, maxWidth: .infinity)
        }
    }
}

private struct Swatch: View {
    let name: String
    let colour: Color
    let isOn: Bool

    var body: some View {
        VStack(spacing: 7) {
            Circle().fill(colour).frame(width: 36, height: 36).padding(5)
                .overlay { if isOn { Circle().strokeBorder(Color.bright, lineWidth: 2) } }
            Text(name).font(.caption).multilineTextAlignment(.center).foregroundStyle(isOn ? Color.bright : Color.dim)
                .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        }
        .frame(maxWidth: .infinity, minHeight: 72, alignment: .top)
        .contentShape(Rectangle())
    }
}

/// iOS's own colour picker. It reports every step on the way, and the Hatch gets the one that stands for a moment.
private struct OwnColour: View {
    let colour: RGB
    let isOn: Bool
    let pick: @MainActor (RGB) -> Void
    @State private var chosen: Color?

    var body: some View {
        VStack(spacing: 7) {
            ColorPicker("Your own color", selection: Binding(get: { chosen ?? Color(colour) }, set: { chosen = $0 }), supportsOpacity: false)
                .labelsHidden()
                .frame(width: 46, height: 46)
                .overlay { cover.allowsHitTesting(false).accessibilityHidden(true) }
            Text("Your own").font(.caption).foregroundStyle(isOn ? Color.bright : Color.dim).accessibilityHidden(true)
                .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        }
        .frame(maxWidth: .infinity, minHeight: 72, alignment: .top)
        .task(id: chosen) {
            guard let chosen else { return }
            try? await Task.sleep(for: .milliseconds(400))
            if Task.isCancelled { return }
            pick(RGB(chosen))
            self.chosen = nil
        }
    }

    /// iOS draws its button as a ring of all colours, red and orange too, which must not shine in a child's room.
    private var cover: some View {
        ZStack {
            Circle().fill(Color.surface).padding(2)
            Circle().fill(isOn ? chosen ?? Color(colour) : Color.surface2).frame(width: 36, height: 36)
            if isOn {
                Circle().strokeBorder(Color.bright, lineWidth: 2)
            } else {
                Image(systemName: "eyedropper").font(.system(size: 17, weight: .semibold)).foregroundStyle(Color.bright)      // the disc does not grow either
            }
        }
    }
}

extension RGB {
    init(_ colour: Color) {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        UIColor(colour).getRed(&r, green: &g, blue: &b, alpha: &a)
        func byte(_ part: CGFloat) -> Double {
            let whole: Double = min(1, max(0, Double(part)))
            return (whole * 255).rounded()
        }
        self.init(r: byte(r), g: byte(g), b: byte(b))
    }
}

/// One line for the owner: a message, or that the Hatch cannot be reached.
private struct NoteBanner: View {
    let device: Device

    var body: some View {
        if let text = device.note ?? device.standingNote {
            Text(text)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Color.bright)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .frame(maxWidth: 420, alignment: .leading)
                // Not glass: it often lies on glass, and what is below would show through its words.
                .background(Color.surface2, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                .allowsHitTesting(false)
                .transition(.opacity)
                .accessibilityIdentifier("note")
        }
    }
}

extension View {
    /// The Hatch's messages, over whatever stands here.
    func withNotes(of device: Device) -> some View {
        overlay(alignment: .top) {
            NoteBanner(device: device).padding(8).animation(.answer, value: device.note)
        }
    }
}

/// A row that does something, with its symbol: it looks like none that only says something.
struct ActionLabel: View {
    let name: String
    let symbol: String

    init(_ name: String, _ symbol: String) {
        self.name = name
        self.symbol = symbol
    }

    var body: some View {
        Label {
            Text(name).foregroundStyle(Color.bright)
        } icon: {
            Image(systemName: symbol).fontWeight(.semibold).foregroundStyle(Color.coral)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// The colour a scene's light has, or a ring for a light that is off or left alone.
struct SceneDot: View {
    let light: HatchScene.Light?
    let size: CGFloat

    var body: some View {
        Group {
            if let light, light.isOn { Circle().fill(Color(light.colour)) } else { Circle().strokeBorder(Color.dim, lineWidth: 1.5) }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

private struct NoticeGround: ViewModifier {
    let isGlass: Bool
    let shape: RoundedRectangle

    func body(content: Content) -> some View {
        if isGlass { content.glassButton(in: shape) } else { content.background(Color.white.opacity(0.1), in: shape) }
    }
}

/// Nobody has told the Hatch which time it is here.
struct ZoneNotice: View {
    let device: Device
    /// Beside the lamp, not on a panel or in a list.
    var isAlone = false

    var body: some View {
        if device.zoneQuestion == .never {
            let shape = RoundedRectangle(cornerRadius: 20, style: .continuous)
            Button { device.useZone() } label: {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Set the Hatch's clock to \(DayTime.text(DayTime.minutes(of: device.minute)))").font(.subheadline.weight(.semibold))
                    Text("Tap once, even if it is right already.").font(.subheadline).foregroundStyle(Color.dim)
                }
                .multilineTextAlignment(.leading)
                .foregroundStyle(Color.bright)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
                .modifier(NoticeGround(isGlass: isAlone, shape: shape))
            }
            .buttonStyle(.plain)
            .disabled(!device.isCurrent)
        }
    }
}

/// Over the lamp of the demo: what it is, and the way out of it.
struct DemoNotice: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(spacing: 12) {
            Text("Demo without sound").font(.subheadline).foregroundStyle(Color.dim)
            Button { if let hatch = model.current, hatch.isDemo { model.forget(hatch) } } label: {
                Text("Find my Hatch")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color.bright)
                    .padding(.horizontal, 16)
                    .frame(minHeight: 44)
                    .glassButton(in: Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Ends the demo")
        }
    }
}
