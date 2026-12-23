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
                Text("Plug it in and make sure that it is on your home Wi-Fi, the same one as this iPhone.").asDetail()
                Text("Your iPhone will ask if Unhatched may find devices on your local network. Tap Allow: that is how the app finds your Hatch and talks to it. Only Spotify playlists use the internet, for their names and covers.").asDetail()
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
            } else if model.finder.found.isEmpty {
                ProgressView()
                if isSlow {
                    Text("Nothing yet, still looking. Is the Hatch plugged in, and is this iPhone on your home Wi-Fi?").asDetail()
                    Text("If the Hatch's clock shows ---- and no time, it is not on your Wi-Fi yet. In Settings, join the Wi-Fi network that starts with hatch-rest (on older ones: Hatch-Rest Fallback), pick your own Wi-Fi on the page that opens, then come back here. No such network? Unplug the Hatch and plug it in again.").asDetail()
                }
            }
            if isTyping {
                AddressField()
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
        case 0: "Looking for your Hatch"
        case 1: "Found it"
        default: "Which one is yours?"
        }
    }
}

private struct AddressField: View {
    @Environment(AppModel.self) private var model
    @State private var text = ""
    @State private var problem: LocalizedStringKey?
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
        }
        Button(isAsking ? "Asking the Hatch" : "Connect", action: connect)
            .buttonStyle(WideButton())
            .disabled(isAsking || text.isEmpty)
    }

    private func connect() {
        guard !isAsking else { return }
        guard let address = HatchAddress(typed: text) else {
            problem = "Type its name, like hatch-rest-1a2b3c, or its number, like 192.168.1.20."
            return
        }
        problem = nil
        isAsking = true
        Task {
            switch await model.add(address) {
            case .done, .wrongLogin: break
            case .noAnswer: problem = "Nothing answered at \(address.text). Check the address, and that the Hatch is plugged in."
            case .notAHatch: problem = "Something answered at \(address.text), but it is not a Hatch with Unhatched on it."
            }
            isAsking = false
        }
    }
}
