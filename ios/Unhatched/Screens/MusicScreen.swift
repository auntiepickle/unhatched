import SwiftUI

/// Online playlists: is the Hatch signed in, and how that is done. The folders of the memory card say nothing to anybody, so
/// they are not here; what is added to the card comes as a sound pack.
struct MusicScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model
    /// What the Hatch is called in the Spotify app. That is not always its own name.
    @State private var receiver = ""
    @State private var isSigningOut = false

    private var status: String { device.state.value(ID.receiver) }
    private var reply: ShelfReply? { model.shelf?.reply }

    private var hatch: String {
        if !receiver.isEmpty { return receiver }
        return device.name.isEmpty ? "Hatch" : device.name
    }

    var body: some View {
        List {
            online
            if reply?.login == false { signingIn }
            if reply != nil { playlists }
            if device.state.has(ID.cardCopy) { copying }
        }
        .onAppear { model.shelf?.refresh() }
        .onChange(of: status) { model.shelf?.refresh() }        // signing in is done in the other app
        .task { await askName() }
    }

    private var online: some View {
        let words = MusicWords.status(device.state.has(ID.receiver) ? status : nil, hatch: hatch)
        return Section {
            Text(words.name).foregroundStyle(Color.bright)
            if let login = reply?.login { FactRow(name: "Online playlists", value: login ? "Signed in" : "Not signed in") }
            if reply?.login == true {
                Button("Sign the Hatch out") { isSigningOut = true }
                    .accessibilityIdentifier("sign-out")
                    .confirmationDialog("Sign the Hatch out of Spotify?", isPresented: $isSigningOut, titleVisibility: .visible) {
                        Button("Sign out") { Task { await model.shelf?.signOut() } }
                        Button("Stay signed in", role: .cancel) {}
                    } message: {
                        Text("Online playlists stop working until you sign it in again. That only works on the Hatch's own Wi-Fi, not over a VPN.")
                    }
            }
        } header: {
            Text("Spotify").textCase(nil)
        } footer: {
            // Not signed in: how it is done stands right below.
            if reply?.login != false || status != "ready" { Text(words.does) }
        }
        .asRows()
    }

    private var signingIn: some View {
        Section {
            Points(["Turn the volume down.", "On the Hatch's own Wi-Fi, open the Spotify app and play anything.", "Tap the speaker icon and pick \"\(hatch)\"."],
                   isNumbered: true)
        } header: {
            Text("Sign the Hatch in").textCase(nil)
        } footer: {
            Text("Once is enough. You need Spotify Premium. It doesn't work over a VPN: the Spotify app can't find the Hatch there.")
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
            Text(words.isEmpty ? "Needs Home Assistant with files for the Hatch." : words)
        }
        .asRows()
    }

    private struct Receiver: Decodable {
        let remoteName: String
    }

    private func askName() async {
        guard receiver.isEmpty, device.state.has(ID.receiver) else { return }
        guard let answer = try? await device.client.ask("GET", "/spotify_info?action=getInfo"), answer.code == 200 else { return }
        if let known = try? JSONDecoder().decode(Receiver.self, from: answer.data) { receiver = known.remoteName }
    }
}

// MARK: - The words

/// As the web page says it (`spotifyPart`, `playlistsScreen` and `cardStatus` in hatch-config.js).
enum MusicWords {
    /// `status` is the Hatch's own word; nil: this one cannot play from there at all.
    static func status(_ status: String?, hatch: String) -> ButtonWords.Line {
        guard let status else { return ButtonWords.Line(name: "Not available", does: "This Hatch can't play Spotify.") }
        switch status {
        case "starting":
            return ButtonWords.Line(name: "Getting ready", does: "It takes about a minute and a half after you plug the Hatch in.")
        case "ready":
            return ButtonWords.Line(name: "Ready", does: "Start a playlist here. Or pick \"\(hatch)\" in the Spotify app, on the same Wi-Fi.")
        case "connected":
            return ButtonWords.Line(name: "Connected", does: "Press play in the Spotify app.")
        case "playing":
            return ButtonWords.Line(name: "Playing", does: "Choose music in the Spotify app, or a playlist here.")
        case "off-after-crash":
            return ButtonWords.Line(name: "Turned off", does: "Spotify ran into trouble. To get it back, restart the Hatch: Settings, \"This Hatch\".")
        default:
            return ButtonWords.Line(name: "Not ready yet", does: "The Hatch hasn't said yet whether Spotify is ready.")
        }
    }

    /// "syncing 3/40", "done: 40/40", "stopped: 3/40"; "" while there is nothing to say.
    static func copying(_ status: String) -> String {
        if status.isEmpty || status == "idle" { return "" }
        if status == "fetching index" { return "Looking for new files..." }
        if status.hasPrefix("error: no index") { return "No files to copy were found. Is Home Assistant on?" }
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
