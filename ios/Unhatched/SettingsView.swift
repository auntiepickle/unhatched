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
                                    Text(hatch.address.text).font(.footnote).foregroundStyle(Color.dim)
                                }
                                Spacer()
                                if hatch.id == model.current?.id { Image(systemName: "checkmark").accessibilityHidden(true) }
                            }
                        }
                        .accessibilityAddTraits(hatch.id == model.current?.id ? .isSelected : [])
                    }
                    Button(model.hatches.isEmpty ? "Add your Hatch" : "Add another Hatch") { model.sheet = .addHatch }
                } header: {
                    Text(model.hatches.count > 1 ? "Which Hatch" : "Your Hatch")
                }
                .listRowBackground(Color.surface)

                if let hatch = model.current {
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
                        .tint(Color.coral.opacity(0.75))
                        .foregroundStyle(Color.bright)
                } footer: {
                    Text(model.restsByItself
                         ? "The controls go away when nobody touches the phone for 20 seconds, and the lamp fills the screen. A tap on the lamp brings them back. On an open iPhone Duo they stay beside the lamp."
                         : "The controls stay until you tap \"Full screen\" or the lamp.")
                }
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

    private var restsByItself: Binding<Bool> {
        Binding<Bool>(get: { model.restsByItself }, set: { model.restsByItself = $0 })
    }

    private var version: String {
        let info = Bundle.main.infoDictionary
        return "\(info?["CFBundleShortVersionString"] as? String ?? "") (\(info?["CFBundleVersion"] as? String ?? ""))"
    }
}
