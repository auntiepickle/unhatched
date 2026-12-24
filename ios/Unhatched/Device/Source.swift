import Foundation

/// The online source of music that an add-on has brought to the Hatch (docs/addons.md in the firmware). Everything the app shows or
/// says about one comes from the Hatch, so a new one needs no new app.
struct Source: Decodable, Equatable, Sendable {
    /// Where pictures are. `list` takes a playlist's `image`; `song` is a question, and its answer names the picture.
    struct Pictures: Decodable, Equatable, Sendable {
        var list: String?           // "https://.../{image}"
        var song: String?           // "https://...{kind}/{id}"
    }

    let id: String
    let name: String
    /// What it is doing: "starting", "ready", "connected", "playing", "off-after-crash".
    var receiver: String?
    /// What the Hatch is called there. That is not always its own name.
    var called: String?
    /// How it is signed in, one after the other.
    var steps: [String]?
    var note: String?
    var canSignOut: Bool?
    /// A sentence for each word of `receiver`.
    var help: [String: String]?
    var pictures: Pictures?

    private enum CodingKeys: String, CodingKey {
        case id, name, receiver, steps, note, canSignOut, help, pictures
        case called = "as"
    }

    func filled(_ text: String) -> String { text.replacingOccurrences(of: "{as}", with: called ?? "Hatch") }

    var signingIn: [String] { (steps ?? []).map { filled($0) } }

    /// One word for what it is doing, and what can be done.
    var status: ButtonWords.Line {
        let words = ["starting": "Getting ready", "ready": "Ready", "connected": "Connected", "playing": "Playing", "off-after-crash": "Turned off"]
        let now = receiver ?? ""
        return ButtonWords.Line(name: words[now] ?? "Not ready yet", does: filled(help?[now] ?? ""))
    }

    /// The picture of a playlist, by the number that the Hatch has for it.
    func picture(_ image: String) -> URL? {
        guard let pattern = pictures?.list, image.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber) }) else { return nil }
        return Self.safe(pattern.replacingOccurrences(of: "{image}", with: image))
    }

    /// Only by https, and only to a place that has a name.
    static func safe(_ text: String) -> URL? {
        guard let url = URL(string: text), url.scheme == "https", let host = url.host(), host.contains(".") else { return nil }
        return url
    }
}
