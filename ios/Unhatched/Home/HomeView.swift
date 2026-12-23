import SwiftUI
import UIKit

/// One place: the lamp, above everything. Each page says how much room iOS's bars leave it, and `Pose` works out from that
/// where the lamp and the page stand.
struct HomeView: View {
    let device: Device
    @Environment(AppModel.self) private var model
    @Environment(\.columnEdge) private var columnEdge
    @State private var rooms: [Place: Pose.Room] = [:]
    /// How high the panel's content is, or the line at rest.
    @State private var need: CGFloat = 0
    @State private var lastTouch = LastTouch()

    private enum Place: Hashable { case home, screen(Screen) }

    var body: some View {
        GeometryReader { window in
            let pose = self.pose(in: window), moment = self.moment
            NavigationStack(path: path) {
                HomePage(device: device, need: $need) { keep($0, of: .home) }
                    .navigationDestination(for: Screen.self) { screen in
                        ScreenPage(device: device, screen: screen) { keep($0, of: .screen(screen)) }
                    }
            }
            .overlay {
                LampStage(device: device, place: pose.lamp(moment, need: need), isSeen: pose.isLampSeen(moment))
            }
            .onChange(of: pose.fold != nil, initial: true) { _, isOpen in model.unfolded(isOpen) }
            .overlay { if model.screens.isEmpty { notes(in: pose.isWide ? pose.page(moment, need: need) : pose.free) } }
        }
        .onAnyTouch { lastTouch.at = .now }
        .task(id: model.panel) { await restByItself() }
    }

    /// Only what is new: each change draws the whole home again.
    private func keep(_ room: Pose.Room, of place: Place) {
        if let known = rooms[place], known.isClose(to: room) { return }
        rooms[place] = room
    }

    /// A panel that nobody has touched for a while goes away. A screen stays, and on the open iPhone Duo the panel, too.
    private func restByItself() async {
        let time = TestArguments.rest ?? 20
        lastTouch.at = .now
        while model.panel != nil {
            try? await Task.sleep(for: .seconds(1))
            if Task.isCancelled { return }
            if isBusy { lastTouch.at = .now }
            if Date.now.timeIntervalSince(lastTouch.at) >= time { model.toLamp() }
        }
    }

    /// Never under a finger, never below something that is open, and never for those who need longer to find a button.
    private var isBusy: Bool {
        if model.isUnfolded || !model.restsByItself || !model.screens.isEmpty || !device.drafts.isEmpty { return true }
        if UIAccessibility.isVoiceOverRunning || UIAccessibility.isSwitchControlRunning { return true }
        return UIApplication.shared.connectedScenes.contains { scene in         // a sheet, or iOS's choice of colors
            (scene as? UIWindowScene)?.keyWindow?.rootViewController?.presentedViewController != nil
        }
    }

    /// The Hatch's messages, above the lamp but never across the fold. A screen that is open shows them itself.
    private func notes(in place: CGRect) -> some View {
        GeometryReader { _ in
            Color.clear
                .withNotes(of: device)
                .frame(width: place.width, height: place.height)
                .offset(x: place.minX, y: place.minY)
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
    }

    private var path: Binding<[Screen]> {
        Binding<[Screen]>(get: { model.screens }, set: { model.screens = $0 })
    }

    private var moment: Pose.Moment {
        if let screen = model.screens.last { return .screen(withLamp: screen.keepsLamp) }
        return model.panel == nil ? .rest : .panel
    }

    private func pose(in window: GeometryProxy) -> Pose {
        let insets = window.safeAreaInsets
        let whole = CGSize(width: window.size.width + insets.leading + insets.trailing, height: window.size.height + insets.top + insets.bottom)
        let front: Place = model.screens.last.map { Place.screen($0) } ?? .home
        return Pose(window: whole, insets: insets, column: columnEdge, room: rooms[front] ?? rooms[.home])
    }
}

/// Not a value of the view: a touch must not draw anything anew.
@MainActor
private final class LastTouch {
    var at = Date.now
}

/// The lowest page: at rest an empty room for the lamp and one line, else a panel beside the lamp or below it.
private struct HomePage: View {
    let device: Device
    @Binding var need: CGFloat
    let measured: (Pose.Room) -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var isStill
    @State private var room: Pose.Room?

    var body: some View {
        let pose = room.map { Pose($0) }
        let moment: Pose.Moment = model.panel == nil ? .rest : .panel
        var least: CGFloat = 0
        if let pose, pose.isWide { least = pose.page(moment, need: need).height }
        return content(least: least)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
            .padding(pose?.padding(moment, need: need) ?? EdgeInsets())
            .animation(isStill ? nil : .easeInOut(duration: 0.25), value: model.panel)
            .onRoomChange { new in
                room = new
                measured(new)
            }
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle(device.name.isEmpty ? "Your Hatch" : device.name)
            .navigationBarTitleDisplayMode(.inline)
            .homeBar(device)
    }

    /// Beside the lamp it stands in the middle, `least` high; below the lamp it begins at the top. It scrolls only when the
    /// text is so large that not all of it fits.
    private func content(least: CGFloat) -> some View {
        ScrollViewReader { place in
            ScrollView {
                Group {
                    if let panel = model.panel {
                        if model.isUnfolded { allPanels } else { PanelView(device: device, panel: panel).id(panel) }
                    } else {
                        RestLine(device: device)
                    }
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 4)
                .frame(maxWidth: 520)
                .onHeightChange { new in if abs(new - need) >= 0.5 { need = new } }
                .frame(maxWidth: .infinity, minHeight: least)
            }
            .scrollBounceBehavior(.basedOnSize)
            .onChange(of: model.jumps) {
                guard model.isUnfolded, let panel = model.panel else { return }
                withAnimation(isStill ? nil : .easeInOut(duration: 0.25)) { place.scrollTo(panel, anchor: .top) }
            }
        }
    }

    /// The open iPhone Duo shows every tool at once. The buttons at the side go to theirs.
    private var allPanels: some View {
        VStack(alignment: .leading, spacing: 28) {
            ForEach(Panel.allCases) { panel in
                PanelView(device: device, panel: panel, hasNotice: panel == Panel.allCases.first).id(panel)
            }
        }
    }
}

/// What plays, and for how long: all there is beside the resting lamp.
private struct RestLine: View {
    let device: Device
    @Environment(AppModel.self) private var model

    var body: some View {
        VStack(spacing: 8) {
            ZoneNotice(device: device)
            Text(words)
                .font(.headline)
                .foregroundStyle(Color.bright)
                .multilineTextAlignment(.center)
                .frame(minHeight: 44)
                .accessibilityHidden(words.isEmpty)
                .accessibilityIdentifier("playing")
        }
    }

    private var words: String {
        let state = device.state, left = state.minutesLeft
        if state.nowPlaying == nil, state.isFading { return "Fading out" }
        if let line = model.shelf?.homeLine, !line.isEmpty { return line }      // knows playlists, and "Paused"
        if let playing = state.nowPlaying { return left > 0 ? "\(playing.name), \(left) min left" : playing.name }
        return left > 0 && state.timerTakesLight ? "Light off in \(left) min" : ""
    }
}

/// A screen that lies over the home, beside the lamp or below it.
private struct ScreenPage: View {
    let device: Device
    let screen: Screen
    let measured: (Pose.Room) -> Void
    @State private var room: Pose.Room?

    var body: some View {
        ScreenView(device: device, screen: screen)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .padding(room.map { Pose($0).padding(.screen(withLamp: screen.keepsLamp)) } ?? EdgeInsets())
            .onRoomChange { new in
                room = new
                measured(new)
            }
            .background(Color.ground.ignoresSafeArea())
    }
}
