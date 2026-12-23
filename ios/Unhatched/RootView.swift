import SwiftUI
import UIKit
import WebKit

struct RootView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        @Bindable var model = model
        ZStack {
            Color.ground.ignoresSafeArea()
            if let hatch = model.current {
                PageView(page: model.page)
                    .ignoresSafeArea()
                    .accessibilityHidden(model.link != .shown)
                switch model.link {
                case .shown: EmptyView()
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

/// The page's web view stays the same one for as long as the app lives.
private struct PageView: UIViewRepresentable {
    let page: Page

    func makeUIView(context: Context) -> WKWebView { page.webView }
    func updateUIView(_ webView: WKWebView, context: Context) {}
}

/// Empty at first, like the launch screen: most of the time the page is there before anybody could read a word.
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

    var body: some View {
        LampScreen(isLit: false) {
            Text("Can't reach \(name)").asTitle()
            if model.finder.isRefused {
                RefusedNote()
            } else {
                Text("Is it plugged in? Is this iPhone on your home Wi-Fi?").asDetail()
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Still trying. The page comes back by itself.").asDetail()
                }
                .accessibilityElement(children: .combine)
                Button("Try now") { model.connect() }
                    .buttonStyle(WideButton())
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
