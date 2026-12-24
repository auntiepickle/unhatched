import SwiftUI
import UIKit

/// One place: the lamp, above all pages, and the home's panel over the lamp's light. Each page says how much room iOS's bars
/// leave it, and `Pose` works out from that where the lamp, the panel and the page stand.
struct HomeView: View {
    let device: Device
    @Environment(AppModel.self) private var model
    @Environment(\.columnEdge) private var columnEdge
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var rooms: [Place: Pose.Room] = [:]
    /// How high the panel's content is, or the line at rest.
    @State private var need: CGFloat = 0
    /// The highest panel since the window has this size: the lamp does not grow and shrink from tool to tool.
    @State private var highest: CGFloat = 0
    @State private var lastTouch = LastTouch()

    private enum Place: Hashable { case home, screen(Screen) }

    var body: some View {
        GeometryReader { window in
            let pose = self.pose(in: window), moment = self.moment, need = model.panel == nil ? self.need : max(self.need, highest)
            NavigationStack(path: path) {
                HomePage(device: device) { keep($0, of: .home) }
                    .navigationDestination(for: Screen.self) { screen in
                        ScreenPage(device: device, screen: screen) { keep($0, of: .screen(screen)) }
                    }
            }
            .overlay {
                if TestArguments.front != "nolamp" { LampStage(device: device, place: pose.lamp(moment, need: need), isSeen: pose.isLampSeen(moment)) }
            }
            .overlay { if TestArguments.front != "none" { HomeFront(device: device, pose: pose, room: need, need: $need) } }
            .onChange(of: self.need) { _, new in if model.panel != nil, !model.isUnfolded, new > highest { highest = new } }
            .onChange(of: model.panel == nil) { highest = 0 }
            .onChange(of: window.size) { highest = 0 }
            .onChange(of: typeSize) { highest = 0 }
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

/// The lowest page: iOS's bars, and an empty room for what lies over it.
private struct HomePage: View {
    let device: Device
    let measured: (Pose.Room) -> Void

    var body: some View {
        Color.clear
            .onRoomChange { measured($0) }
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle(device.name.isEmpty ? "Your Hatch" : device.name)
            .navigationBarTitleDisplayMode(.inline)
            .homeBar(device)
    }
}

/// What lies on the home beside the lamp or below it: at rest one line, else a panel. It is above the lamp and not in the page,
/// because glass shows only what is behind it, and here that is the lamp's light. A screen that opens takes its place.
private struct HomeFront: View {
    let device: Device
    let pose: Pose
    /// How much of the height it has beside the lamp.
    let room: CGFloat
    /// How high it is, for the lamp to give way.
    @Binding var need: CGFloat
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var isStill
    @Namespace private var glass

    var body: some View {
        let page = pose.page(model.panel == nil ? .rest : .panel, need: room)
        GeometryReader { _ in
            ZStack {
                if TestArguments.front == "noscroll" {
                    RestLine(device: device, glass: glass)
                } else if model.screens.isEmpty {
                    switch TestArguments.front {
                    case "inset": content(least: pose.isWide ? page.height : 0).padding(.horizontal, 1).transition(.opacity)
                    case "clip": content(least: pose.isWide ? page.height : 0).clipped().contentShape(Rectangle()).transition(.opacity)
                    case "edges": content(least: pose.isWide ? page.height : 0).ignoresSafeArea().transition(.opacity)
                    default: content(least: pose.isWide ? page.height : 0).transition(.opacity)
                    }
                }
            }
            .frame(width: page.width, height: page.height, alignment: .top)
            .offset(x: page.minX, y: page.minY)
        }
        .ignoresSafeArea()
        .animation(isStill ? nil : .easeInOut(duration: 0.25), value: model.panel)
        .animation(isStill ? nil : .easeInOut(duration: 0.25), value: model.screens.isEmpty)
    }

    /// Beside the lamp it stands in the middle, `least` high; below the lamp it begins at the top. It scrolls only when the
    /// text is so large that not all of it fits.
    private func content(least: CGFloat) -> some View {
        ScrollViewReader { place in
            ScrollView {
                GlassGroup {
                    VStack(spacing: 0) {
                        if let panel = model.panel {
                            if model.isUnfolded {
                                allPanels
                            } else {
                                PanelView(device: device, panel: panel).id(panel).onGlass().sameGlass("front", in: glass)
                            }
                        } else {
                            RestLine(device: device, glass: glass)
                        }
                    }
                }
                .padding(.horizontal, 16)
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
        VStack(spacing: 12) {
            ForEach(Panel.allCases) { panel in
                PanelView(device: device, panel: panel, hasNotice: panel == Panel.allCases.first).onGlass().id(panel)
            }
        }
    }
}

private extension View {
    func onGlass() -> some View { padding(.horizontal, 16).padding(.vertical, 10).glassPanel() }
}

/// What plays, and for how long: all there is beside the resting lamp. A tap leads to it.
private struct RestLine: View {
    let device: Device
    let glass: Namespace.ID
    @Environment(AppModel.self) private var model
    /// It takes longer than usual to connect. A moment is not worth a word.
    @State private var isSlow = false

    var body: some View {
        VStack(spacing: 8) {
            ZoneNotice(device: device, isAlone: true)
            if device.isDemo { DemoNotice() }
            if words.isEmpty {
                Color.clear.frame(height: 44)
            } else {
                Button { if Shelf.hasScreens { model.open(Screen.player) } else { model.open(Panel.sound) } } label: {
                    Text(words)
                        .font(.headline)
                        .foregroundStyle(isIdle ? Color.dim : Color.bright)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 20)
                        .padding(.vertical, 8)
                        .frame(minHeight: 44)
                        .glassButton(in: RoundedRectangle(cornerRadius: 22, style: .continuous))
                }
                .buttonStyle(.plain)
                .disabled(!device.isCurrent)
                .sameGlass("front", in: glass)
                .accessibilityIdentifier("playing")
            }
        }
        .task(id: device.isConnecting) {
            isSlow = false
            guard device.isConnecting else { return }
            try? await Task.sleep(for: .seconds(1.5))
            if !Task.isCancelled { isSlow = true }
        }
    }

    /// Nothing plays: the line says what Play would start.
    private var isIdle: Bool { device.state.nowPlaying == nil && words.hasPrefix("Play ") }

    private var words: String {
        let state = device.state, left = state.minutesLeft
        if isSlow, device.isConnecting { return "Connecting..." }
        if state.nowPlaying == nil, state.isFading { return "Fading out" }
        if let line = model.shelf?.homeLine, !line.isEmpty { return line }      // knows playlists, and "Paused"
        if let playing = state.nowPlaying { return left > 0 ? "\(playing.name), \(left) min left" : playing.name }
        if left > 0, state.timerTakesLight { return "Light off in \(left) min" }
        guard device.isCurrent, !model.isStopping else { return "" }
        return "Play starts \(model.shelf?.playStarts ?? device.lastSound)"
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
