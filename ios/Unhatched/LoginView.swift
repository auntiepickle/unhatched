import SwiftUI

struct LoginView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var user = ""
    @State private var password = ""
    @State private var problem: LocalizedStringKey?
    @State private var isAsking = false
    @FocusState private var focus: Field?

    private enum Field { case user, password }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Name", text: $user)
                        .textContentType(.username)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.next)
                        .accessibilityIdentifier("login-name")
                        .focused($focus, equals: .user)
                        .onSubmit { focus = .password }
                    SecureField("Password", text: $password)
                        .textContentType(.password)
                        .submitLabel(.go)
                        .accessibilityIdentifier("login-password")
                        .focused($focus, equals: .password)
                        .onSubmit(logIn)
                } header: {
                    Text("\(model.current?.name ?? "Your Hatch") asks who you are.").textCase(nil)
                } footer: {
                    Text("The name and password that were set for this Hatch. They stay on this iPhone. If you forget a password that was set on the Hatch's page: hold Volume + and Brightness + on the Hatch together for ten seconds. That removes it.")
                }
                .listRowBackground(Color.surface)

                Section {
                    Button(isAsking ? "Asking the Hatch" : "Log in", action: logIn)
                        .disabled(isAsking || user.isEmpty)
                } footer: {
                    if let problem { Text(problem).font(.callout).foregroundStyle(Color.coral) }
                }
                .listRowBackground(Color.surface)
            }
            .scrollContentBackground(.hidden)
            .background(Color.ground)
            .navigationTitle("Log in")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close", systemImage: "xmark") { dismiss() }
                }
            }
        }
        .onAppear {
            if model.loginWasRefused { problem = "The Hatch no longer takes the name and password that this iPhone kept." }
            focus = .user
        }
    }

    private func logIn() {
        guard !isAsking, !user.isEmpty else { return }
        problem = nil
        isAsking = true
        Task {
            switch await model.logIn(user: user, password: password) {
            case .done: break
            case .wrongLogin: problem = "That name or password is not right."
            case .noAnswer, .notAHatch: problem = "The Hatch did not answer. Try again in a moment."
            }
            isAsking = false
        }
    }
}
