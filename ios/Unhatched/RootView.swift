import SwiftUI
import UIKit

struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        @Bindable var model = model
        ZStack {
            Color.ground.ignoresSafeArea()
            if let hatch = model.current {
                if let device = model.device, device.state.isKnown {
                    HomeView(device: device)
                        .id(ObjectIdentifier(device))
                        .accessibilityHidden(model.link != .shown)
                }
                switch model.link {
                case .shown:
                    if model.isNew, let device = model.device, device.zoneQuestion == .never {
                        ZoneStepView(device: device).transition(.opacity)
                    }
                case .connecting: ConnectingView(name: hatch.name).transition(.opacity)
                case .unreachable: UnreachableView(name: hatch.name).transition(.opacity)
                case .loginNeeded: LoginNeededView(name: hatch.name).transition(.opacity)
                }
            } else if model.isStarted {
                FirstRunView()
            }
        }
        .animation(.easeOut(duration: 0.25), value: model.link)
        .sheet(item: $model.sheet) { sheet in
            Group {
                switch sheet {
                case .login: LoginView()
                case .settings: SettingsView()
                case .addHatch: AddHatchView()
                }
            }
            .environment(model)
            .preferredColorScheme(.dark)
            .fontDesign(.rounded)
            .tint(.coral)
        }
        .task { await model.start() }
        .onChange(of: scenePhase) { _, phase in
            switch phase {
            case .background: model.left()
            case .active: model.cameBack()
            default: break
            }
        }
    }
}

/// Empty at first, like the launch screen: most of the time the lamp is there before anybody could read a word.
private struct ConnectingView: View {
    let name: String
    @Environment(AppModel.self) private var model
    @State private var isSlow = false

    var body: some View {
        ZStack {
            Color.ground.ignoresSafeArea()
            if isSlow {
                LampScreen(isLit: false) {
                    Text("Looking for \(name)").asTitle()
                    ProgressView()
                    Button("App settings") { model.sheet = .settings }
                        .buttonStyle(WideButton(isQuiet: true))
                }
                .transition(.opacity)
            }
        }
        .animation(.easeOut(duration: 0.4), value: isSlow)
        .task {
            try? await Task.sleep(for: .seconds(2))
            isSlow = true
        }
    }
}

private struct UnreachableView: View {
    let name: String
    @Environment(AppModel.self) private var model
    @State private var network = HomeNetwork()
    @State private var isTyping = false

    var body: some View {
        LampScreen(isLit: false) {
            Text("Can't reach \(name)").asTitle()
            if model.finder.isRefused {
                RefusedNote()
            } else {
                Points(network.isAway
                       ? ["This iPhone is not on Wi-Fi. Away from home the app needs a VPN: is it on?",
                          "Over a VPN the Hatch can have another address. Type it once, and the app tries both."]
                       : ["Is the Hatch plugged in? Its buttons still work.", "Is this iPhone on your home Wi-Fi?"])
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Still trying. The lamp comes back by itself.").asDetail()
                }
                .accessibilityElement(children: .combine)
                if isTyping {
                    AddressField(isAway: network.isAway) { await model.reach(at: $0) }
                } else {
                    Button("Try now") { model.connect() }
                        .buttonStyle(WideButton())
                    Button("Type another address") { isTyping = true }
                        .buttonStyle(WideButton(isQuiet: true))
                }
            }
            Button("App settings") { model.sheet = .settings }
                .buttonStyle(WideButton(isQuiet: true))
        }
    }
}

private struct LoginNeededView: View {
    let name: String
    @Environment(AppModel.self) private var model

    var body: some View {
        LampScreen(isLit: false) {
            Text("\(name) has a password").asTitle()
            Text("Enter it once and this iPhone remembers it.").asDetail()
            Button("Enter the password") { model.sheet = .login }
                .buttonStyle(WideButton())
            Button("App settings") { model.sheet = .settings }
                .buttonStyle(WideButton(isQuiet: true))
        }
    }
}

/// The last step for a new Hatch that nobody has told where it is.
private struct ZoneStepView: View {
    let device: Device
    @Environment(AppModel.self) private var model

    var body: some View {
        LampScreen {
            Text("What time is it there?").asTitle()
            Text("Your Hatch doesn't know its time zone yet. Its clock and the bedtime schedule go by it.").asDetail()
            if let note = device.note { Text(note).font(.callout).foregroundStyle(Color.coral) }
            Button("Use this iPhone's time, \(DayTime.text(DayTime.minutes(of: device.minute)))") { device.useZone() }
                .buttonStyle(WideButton())
            Button("Choose another time zone") {
                model.finishSetup()
                model.screens = [.zones]
            }
            .buttonStyle(WideButton(isQuiet: true))
            Button("Not now") { model.finishSetup() }
                .buttonStyle(WideButton(isQuiet: true))
        }
        .disabled(!device.isCurrent)
    }
}

/// iOS asks only once. After a "Don't Allow" only the owner can change it, in Settings.
struct RefusedNote: View {
    @Environment(\.openURL) private var openURL

    var body: some View {
        Text("This iPhone does not let Unhatched use your home network, so it cannot find or reach the Hatch.").asDetail()
        Text("In Settings, turn on Local Network for Unhatched, then come back here.").asDetail()
        Button("Open Settings") {
            if let settings = URL(string: UIApplication.openSettingsURLString) { openURL(settings) }
        }
        .buttonStyle(WideButton())
    }
}
