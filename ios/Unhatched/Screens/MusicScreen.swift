import SwiftUI

/// Online playlists: is the Hatch signed in, and how that is done. The folders of the memory card say nothing to anybody, so
/// they are not here; what is added to the card comes as a sound pack.
struct MusicScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model
    @State private var isSigningOut = false

    private var reply: ShelfReply? { model.shelf?.reply }

    var body: some View {
        List {
            if let source = reply?.source {
                online(source)
                if reply?.login == false { signingIn(source) }
            } else if reply != nil {
                without
            }
            if reply != nil { playlists }
            if device.state.has(ID.cardCopy) { copying }
        }
        .task {                                             // signing in is done in another app
            while !Task.isCancelled {
                model.shelf?.refresh()
                try? await Task.sleep(for: .seconds(5))
            }
        }
    }

    private func online(_ source: Source) -> some View {
        Section {
            Text(source.status.name).foregroundStyle(Color.bright)
            if let login = reply?.login { FactRow(name: "Online playlists", value: login ? "Signed in" : "Not signed in") }
            if reply?.login == true, source.canSignOut == true {
                Button("Sign the Hatch out") { isSigningOut = true }
                    .accessibilityIdentifier("sign-out")
                    .confirmationDialog("Sign the Hatch out of \(source.name)?", isPresented: $isSigningOut, titleVisibility: .visible) {
                        Button("Sign out") { Task { await model.shelf?.signOut() } }
                        Button("Stay signed in", role: .cancel) {}
                    } message: {
                        Text("Online playlists stop working until you sign it in again. That only works on the Hatch's own Wi-Fi, not over a VPN.")
                    }
            }
        } header: {
            Text(source.name).textCase(nil)
        } footer: {
            // Not signed in: how it is done stands right below.
            if reply?.login != false || source.receiver != "ready" { Text(source.status.does) }
        }
        .asRows()
    }

    private func signingIn(_ source: Source) -> some View {
        Section {
            Points(verbatim: source.signingIn, isNumbered: true)
        } header: {
            Text("Sign the Hatch in").textCase(nil)
        } footer: {
            if let note = source.note { Text(source.filled(note)) }
        }
        .asRows()
    }

    /// It is off, or the firmware is older and does not say.
    private var without: some View {
        Section {
            Points(["Online music is off.", "Turn it on on the Hatch's own page: Settings, \"Music\".", "Then online playlists show here and under Sounds."])
        }
        .asRows()
    }

    private var playlists: some View {
        let count = model.shelf?.lists.count ?? 0
        return Section {
            LinkRow(name: "Playlists", detail: count > 0 ? "\(count)" : "Add one", screen: .sounds)
        }
        .asRows()
    }

    private var copying: some View {
        let words = MusicWords.copying(device.state.value(ID.cardCopyStatus))
        return Section {
            Button("Copy new files to the card") { device.send(ID.cardCopy, "press") }
        } footer: {
            Text(words.isEmpty ? "Copies files from the home server that this Hatch is set up with." : words)
        }
        .asRows()
    }
}

// MARK: - The words

/// As the web page says it (`cardStatus` in hatch-config.js).
enum MusicWords {
    /// "syncing 3/40", "done: 40/40", "stopped: 3/40"; "" while there is nothing to say.
    static func copying(_ status: String) -> String {
        if status.isEmpty || status == "idle" { return "" }
        if status == "fetching index" { return "Looking for new files..." }
        if status.hasPrefix("error: no index") { return "No files to copy were found. Is your home server on?" }
        if status.hasPrefix("error: SD") { return "The Hatch can't find its memory card." }
        guard let count = status.range(of: "[0-9]+/[0-9]+", options: .regularExpression) else { return status }
        let parts: [String] = status[count].split(separator: "/").map(String.init)
        guard parts.count == 2 else { return status }
        if status.hasPrefix("syncing") { return "Copying file \(parts[0]) of \(parts[1])..." }
        if status.hasPrefix("stopped") { return "Stopped. \(parts[0]) of \(parts[1]) files are on the card." }
        guard status.hasPrefix("done") else { return status }
        if parts[0] == parts[1] { return "All \(parts[1]) files are on the card." }
        return "\(parts[0]) of \(parts[1]) files are on the card. Try again for the rest."
    }
}
