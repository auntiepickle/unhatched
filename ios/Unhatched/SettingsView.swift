import SwiftUI

/// The app's own settings. Those of the Hatch itself are in Screens/SettingsScreen.swift.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var isForgetting = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(model.hatches) { hatch in
                        Button {
                            dismiss()
                            if hatch.id != model.current?.id { model.choose(hatch) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(hatch.name).foregroundStyle(Color.bright)
                                    Text(hatch.isDemo ? "Only in this iPhone, without sound" : hatch.address.text).font(.footnote).foregroundStyle(Color.dim)
                                }
                                Spacer()
                                if hatch.id == model.current?.id { Image(systemName: "checkmark").accessibilityHidden(true) }
                            }
                        }
                        .accessibilityAddTraits(hatch.id == model.current?.id ? .isSelected : [])
                    }
                    Button(model.hatches.allSatisfy(\.isDemo) ? "Add your Hatch" : "Add another Hatch") { model.sheet = .addHatch }
                } header: {
                    Text(model.hatches.count > 1 ? "Which Hatch" : "Your Hatch")
                }
                .listRowBackground(Color.surface)

                if let hatch = model.current, hatch.isDemo {
                    Section { Button("End the demo") { model.forget(hatch) } }
                        .listRowBackground(Color.surface)
                } else if let hatch = model.current {
                    Section {
                        if model.hasLogin {
                            Button("Log out") { model.signOut() }
                        }
                        Button("Forget \(hatch.name)") { isForgetting = true }
                            .confirmationDialog("Forget \(hatch.name)?", isPresented: $isForgetting, titleVisibility: .visible) {
                                Button("Forget it") { model.forget(hatch) }
                                Button("Keep it", role: .cancel) {}
                            } message: {
                                Text("This iPhone forgets its address, its password, and the scenes and favorites you saved here. The Hatch itself stays as it is.")
                            }
                    } footer: {
                        if model.hasLogin { Text("Logging out removes the password from this iPhone.") }
                    }
                    .listRowBackground(Color.surface)
                }

                Section {
                    Toggle("Full screen after 20 seconds", isOn: restsByItself)
                        .tint(Color.coral)
                        .foregroundStyle(Color.bright)
                } footer: {
                    Text(model.restsByItself
                         ? "The controls go away when nobody touches the phone. A tap on the lamp brings them back. On an open iPhone Duo they stay."
                         : "The controls stay until you tap \"Full screen\" or the lamp.")
                }
                .listRowBackground(Color.surface)

                Section {
                    NavigationLink("Sound and your baby") { NotePage(title: "Sound and your baby", points: Safety.points, more: Safety.more) }
                    NavigationLink("Privacy") { NotePage(title: "Privacy", points: Self.privacy, more: Self.privacyMore) }
                }
                .foregroundStyle(Color.bright)
                .listRowBackground(Color.surface)

                Section {
                    LabeledContent("Version", value: version)
                } footer: {
                    Text("Siri can help too: \"Turn on the Hatch light\", \"Start bedtime on Hatch\". More in the Shortcuts app.")
                }
                .listRowBackground(Color.surface)
            }
            .scrollContentBackground(.hidden)
            .background(Color.ground)
            .navigationTitle("App settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close", systemImage: "xmark") { dismiss() }
                }
            }
        }
    }

    /// The same as docs/privacy.md, in short.
    private static let privacy: [LocalizedStringKey] = [
        "No account, no ads, no tracking. Nothing you do here is sent to the makers of this app.",
        "The app talks to your Hatch, on your own network.",
        "The Hatch's password stays in this iPhone's Keychain.",
    ]
    private static let privacyMore: LocalizedStringKey = "For the covers of online music the app asks the music service for the picture. The service then sees your internet address and which song or playlist it is."

    private var restsByItself: Binding<Bool> {
        Binding<Bool>(get: { model.restsByItself }, set: { model.restsByItself = $0 })
    }

    private var version: String {
        let info = Bundle.main.infoDictionary
        return "\(info?["CFBundleShortVersionString"] as? String ?? "") (\(info?["CFBundleVersion"] as? String ?? ""))"
    }
}

/// A few points to read.
private struct NotePage: View {
    let title: LocalizedStringKey
    let points: [LocalizedStringKey]
    let more: LocalizedStringKey

    var body: some View {
        List {
            Section { Points(points).padding(.vertical, 6) } footer: { Text(more) }
                .listRowBackground(Color.surface)
        }
        .scrollContentBackground(.hidden)
        .background(Color.ground)
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }
}
