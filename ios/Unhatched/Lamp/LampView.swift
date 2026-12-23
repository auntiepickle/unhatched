import SwiftUI
import UIKit

/// The lamp, as large as its room allows, in the light and with the clock that it is given. It knows nothing of the screen
/// round it. A finger that moves sideways turns it; a tap says what was touched, and switches nothing by itself. Its light
/// on the table goes beyond the room it is given, so do not clip it closely.
struct LampView: View {
    enum Part: Equatable { case lamp, clock }

    let lamp: Lamp
    let light: LampLight
    let clock: LampClock
    /// The room is dark: with the light off the picture is dark, too.
    var isNight = false
    /// What a tap on the lamp does, for VoiceOver.
    var hint = ""
    /// VoiceOver, up (true) or down on the lamp.
    var adjust: @MainActor (Bool) -> Void = { _ in }
    let touched: @MainActor (Part) -> Void

    @State private var isTurning = false
    @State private var lastX: CGFloat = 0
    @GestureState private var isDragging = false

    var body: some View {
        GeometryReader { room in
            let place = LampPlace.fit(in: room.size)
            ZStack(alignment: .topLeading) {
                Color.clear
                picture(place)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
                // The gestures below know where the finger was; these two are for VoiceOver.
                spoken("lamp", "Lamp", place, .lamp)
                    .accessibilityValue(light.isOn ? "On, \(light.percent) percent" : "Off")
                    .accessibilityHint(hint)
                    .accessibilityAdjustableAction { direction in
                        if direction == .increment { adjust(true) } else if direction == .decrement { adjust(false) }
                    }
                if isClockInFront { spoken("clock", clock.words, LampPlace.clock(of: place), .clock) }
            }
            .contentShape(Path(LampPlace.touch(of: place)))
            .gesture(SpatialTapGesture().onEnded { tap in
                touched(isClockInFront && LampPlace.clock(of: place).contains(tap.location) ? .clock : .lamp)
            })
            .simultaneousGesture(turning(place))
        }
        .task { await lamp.load() }
        .onChange(of: light, initial: true) { _, light in lamp.show(light, isNight: isNight) }
        .onChange(of: isNight) { _, isNight in lamp.show(light, isNight: isNight) }
        .onChange(of: clock, initial: true) { _, clock in lamp.show(clock) }
        .onChange(of: isDragging) { _, isDragging in
            if !isDragging, isTurning {             // iOS has taken the finger away
                lamp.letGo(speed: 0)
                isTurning = false
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.didBecomeActiveNotification)) { _ in lamp.refresh() }
    }

    @ViewBuilder
    private func picture(_ place: CGRect) -> some View {
        if lamp.picture == .failed {
            Image(decorative: light.isOn ? "LampOn" : "LampOff").resizable().scaledToFit()
                .frame(width: place.width, height: place.height)
                .offset(x: place.minX, y: place.minY)
        } else {
            let whole = LampPlace.picture(of: place)
            LampPicture(lamp: lamp)
                .frame(width: whole.width, height: whole.height)
                .offset(x: whole.minX, y: whole.minY)
                .opacity(lamp.picture == .ready ? 1 : 0)
                .animation(.easeOut(duration: 0.5), value: lamp.picture)
        }
    }

    private func spoken(_ id: String, _ label: String, _ frame: CGRect, _ part: Part) -> some View {
        Color.clear
            .frame(width: frame.width, height: frame.height)
            .contentShape(Rectangle())
            .accessibilityElement()
            .accessibilityLabel(label)
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier(id)
            .accessibilityAction { touched(part) }
            .offset(x: frame.minX, y: frame.minY)
    }

    private var isClockInFront: Bool { abs(lamp.angle) < 72 }

    /// Only a movement that begins sideways turns it, so that a list or a sheet round it can still be moved.
    private func turning(_ place: CGRect) -> some Gesture {
        DragGesture(minimumDistance: 8)
            .updating($isDragging) { _, isDragging, _ in isDragging = true }
            .onChanged { finger in
                let across = finger.translation.width, down = finger.translation.height
                if !isTurning {
                    guard abs(across) >= abs(down) else { return }
                    isTurning = true
                    lastX = across
                    lamp.hold()
                }
                lamp.drag(by: LampPlace.degrees(across - lastX, on: place))
                lastX = across
            }
            .onEnded { finger in
                guard isTurning else { return }
                let speed = LampPlace.degrees(finger.velocity.width, on: place) / 1000
                lamp.letGo(speed: abs(speed) < 0.02 ? 0 : speed)
                isTurning = false
            }
    }
}

/// Where the parts of the lamp are, in the room that it is given.
enum LampPlace {
    /// The lamp is this much higher than wide.
    static let ratio: CGFloat = LampPack.box.height / LampPack.box.width

    /// As large as it can be, in the middle.
    static func fit(in room: CGSize) -> CGRect {
        let height: CGFloat = max(0, min(room.height, room.width * ratio))
        let width: CGFloat = height / ratio
        return CGRect(x: (room.width - width) / 2, y: (room.height - height) / 2, width: width, height: height)
    }

    /// The whole picture, with the light on the table round the lamp.
    static func picture(of lamp: CGRect) -> CGRect {
        let scale: CGFloat = lamp.width / LampPack.box.width
        return CGRect(x: lamp.minX - LampPack.box.minX * scale, y: lamp.minY - LampPack.box.minY * scale,
                      width: CGFloat(LampPack.width) * scale, height: CGFloat(LampPack.height) * scale)
    }

    /// The front of the base, and never smaller than a finger.
    static func clock(of lamp: CGRect) -> CGRect {
        let width: CGFloat = max(lamp.width * 0.48, 60), height: CGFloat = max(lamp.height * 0.21, 44)
        return CGRect(x: lamp.midX - width / 2, y: lamp.maxY - lamp.height * 0.21, width: width, height: height)
    }

    /// Where a finger reaches the lamp: with the clock's place, which can be larger than a small lamp's foot.
    static func touch(of lamp: CGRect) -> CGRect { lamp.union(clock(of: lamp)) }

    /// How far a finger turns it: the front of the lamp stays under the finger.
    static func degrees(_ points: CGFloat, on lamp: CGRect) -> Double {
        let radius = Double(max(1, lamp.width / 2))
        return Double(points) / radius * 180 / Double.pi
    }
}
