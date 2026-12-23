import SwiftUI

/// The very first screen. It says what iOS is about to ask, before iOS asks it.
struct FirstRunView: View {
    @State private var isLooking = false

    var body: some View {
        if isLooking {
            FindHatchView()
        } else {
            LampScreen {
                Text("Let's find your Hatch").asTitle()
                Points(["Plug the Hatch in.", "Put this iPhone on the same Wi-Fi as the Hatch.",
                        "When iOS asks about devices on your local network, tap Allow."], isNumbered: true)
                Button("Find my Hatch") { isLooking = true }
                    .buttonStyle(WideButton())
            }
        }
    }
}

/// The same search for one more Hatch, from the app's settings.
struct AddHatchView: View {
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            FindHatchView()
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Close", systemImage: "xmark") { dismiss() }
                    }
                }
        }
    }
}

struct FindHatchView: View {
    @Environment(AppModel.self) private var model
    @State private var isTyping = false
    @State private var isSlow = false
    @State private var hasNoTime = false
    @State private var network = HomeNetwork()

    var body: some View {
        LampScreen {
            Text(title).asTitle()
            ForEach(model.finder.found) { hatch in
                Button { model.add(hatch) } label: {
                    VStack(spacing: 2) {
                        Text(hatch.name)
                        Text(hatch.address.text).font(.footnote).opacity(0.7)
                    }
                }
                .buttonStyle(WideButton())
                .accessibilityHint("Opens this Hatch")
            }
            if model.finder.isRefused {
                RefusedNote()
            } else if model.finder.found.isEmpty, !isTyping {
                ProgressView()
                if network.isAway {
                    Points(["This iPhone is not on Wi-Fi. The app finds a Hatch only on the Wi-Fi that both are on.",
                            "Away from home with a VPN? Type the address, once. The app remembers it."])
                } else if hasNoTime {
                    Text("The Hatch is not on your Wi-Fi yet:").asDetail()
                    Points(["In Settings, Wi-Fi, join the network that starts with hatch-rest.", "Pick your own Wi-Fi on the page that opens.",
                            "Come back here."], isNumbered: true)
                    Text("No such network? Unplug the Hatch and plug it in again.").asDetail()
                } else if isSlow {
                    Text("Nothing yet, still looking. Please check:").asDetail()
                    Points(["The Hatch is plugged in.", "This iPhone is on your home Wi-Fi.", "The Hatch's clock shows the time."])
                    Button("Its clock shows ----") { hasNoTime = true }
                        .buttonStyle(WideButton(isQuiet: true))
                }
            }
            if isTyping {
                AddressField(isAway: network.isAway) { await model.add($0) }
            } else {
                Button("Type its address instead") { isTyping = true }
                    .buttonStyle(WideButton(isQuiet: true))
            }
        }
        .onAppear { model.finder.start() }
        .onDisappear { model.finder.stop() }
        .task {
            try? await Task.sleep(for: .seconds(8))
            isSlow = true
        }
    }

    private var title: LocalizedStringKey {
        switch model.finder.found.count {
        case 0: isTyping ? "Where is your Hatch?" : "Looking for your Hatch"
        case 1: "Found it"
        default: "Which one is yours?"
        }
    }
}

/// For an address that is typed. `reach` tries it.
struct AddressField: View {
    let isAway: Bool
    let reach: @MainActor (HatchAddress) async -> AppModel.Attempt
    @State private var text = ""
    @State private var problem: LocalizedStringKey?
    @State private var checks: [LocalizedStringKey] = []
    @State private var isAsking = false
    @FocusState private var isFocused: Bool

    var body: some View {
        TextField("Address", text: $text, prompt: Text(verbatim: "192.168.1.20").foregroundStyle(Color.dim))
            .keyboardType(.URL)
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled()
            .submitLabel(.go)
            .accessibilityIdentifier("address")
            .focused($isFocused)
            .onSubmit(connect)
            .padding(.horizontal, 16)
            .frame(minHeight: 52)
            .background(Color.surface2, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .onAppear { isFocused = true }
        if let problem {
            Text(problem).font(.callout).foregroundStyle(Color.coral)
            if !checks.isEmpty { Points(checks) }
        }
        Button(isAsking ? "Asking the Hatch" : "Connect", action: connect)
            .buttonStyle(WideButton())
            .disabled(isAsking || text.isEmpty)
    }

    private func connect() {
        guard !isAsking else { return }
        guard let address = HatchAddress(typed: text) else {
            checks = []
            problem = "Type its name, like hatch-rest-1a2b3c, or its number, like 192.168.1.20."
            return
        }
        problem = nil
        checks = []
        isAsking = true
        Task {
            switch await reach(address) {
            case .done, .wrongLogin: break
            case .noAnswer:
                problem = "Nothing answered at \(address.text)."
                checks = isAway ? ["Is your VPN on, and do other things at home answer?", "Is the address right?"]
                    : ["Is the address right?", "Is the Hatch plugged in?"]
            case .notAHatch: problem = "Something answered at \(address.text), but it is not a Hatch with Unhatched on it."
            }
            isAsking = false
        }
    }
}
