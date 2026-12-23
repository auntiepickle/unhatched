import SwiftUI

/// The lamp above all pages: it neither slides away with them nor loads again. Only its outline takes a finger.
struct LampStage: View {
    let device: Device
    /// In the whole window.
    let place: CGRect
    let isSeen: Bool
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var isStill

    var body: some View {
        GeometryReader { _ in
            LampView(lamp: model.lamp, light: shownLight, clock: clock, isNight: device.state.isDark, hint: hint,
                     adjust: { brighten($0) }) { touched($0) }
                .frame(width: place.width, height: place.height)
                .offset(x: place.minX, y: place.minY)
        }
        .ignoresSafeArea()
        .opacity(isSeen ? 1 : 0)
        .allowsHitTesting(isSeen)
        .accessibilityHidden(!isSeen)
        .accessibilitySortPriority(1)
        .animation(isStill ? nil : .easeInOut(duration: 0.35), value: place)
        .animation(.easeInOut(duration: 0.25), value: isSeen)
    }

    private var isResting: Bool { model.screens.isEmpty && model.panel == nil }

    private var hint: String {
        if model.screens.last?.isEditor == true { return "" }
        return isResting ? "Opens its controls" : "Full screen"
    }

    /// At rest a tap opens the light, or the clock for a tap on the clock; otherwise it leads back to rest.
    private func touched(_ part: LampView.Part) {
        if model.screens.last?.isEditor == true { return }          // the changes would be lost
        if part == .clock, model.panel != .clock || !model.screens.isEmpty {
            guard device.isCurrent else { return }
            model.toLamp()
            model.open(Panel.clock)
        } else if isResting {
            guard device.isCurrent else { return }
            model.open(Panel.light)
        } else {
            model.toLamp()
        }
    }

    /// VoiceOver, up or down on the lamp: ten percent. It never turns the light off, and from off it begins dim.
    private func brighten(_ isUp: Bool) {
        let light = device.state.light
        guard device.isCurrent, light.isOn || isUp else { return }
        let now: Double = device.drafts[ID.light] ?? (light.isOn ? Double(light.percent) : 0)
        let tens: Double = isUp ? (now / 10).rounded(.down) + 1 : (now / 10).rounded(.up) - 1
        device.step(ID.light, to: min(100, max(1, tens * 10))) { device.setBrightness($0) }
    }

    private var clock: LampClock {
        device.state.lampClock(at: DayTime.minutes(of: device.minute), knowsTime: device.zoneQuestion == .none)
    }

    /// The Hatch's light, or the one under the finger while the slider is moved.
    private var shownLight: LampLight {
        var light = device.state.light
        if let percent = device.drafts[ID.light] {
            light.isOn = true
            light.level = percent / 100
        }
        return light
    }
}
