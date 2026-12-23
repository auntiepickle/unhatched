import Foundation

/// How far a song is.
struct SongTime: Equatable, Sendable {
    let length: Double              // seconds
    let played: Double

    /// `left` is what the Hatch said `passed` seconds ago.
    init?(length: Int?, left: Int?, passed: TimeInterval) {
        guard let length, let left, length > 0, left >= 0 else { return nil }
        self.length = Double(length)
        played = min(Double(length), max(0, Double(length - left) + max(0, passed)))
    }

    static func words(_ seconds: Double) -> String {
        let all = Int(seconds)
        if all >= 3600 { return String(format: "%d:%02d:%02d", all / 3600, all / 60 % 60, all % 60) }
        return String(format: "%d:%02d", all / 60, all % 60)
    }
}

/// The picture of a song or a playlist. The Hatch does not know it, but the music service tells it to anybody who knows the
/// number, without an account. The phone asks for that and nothing else, and once for each.
enum SongPicture {
    private struct Card: Decodable { var thumbnail_url: String? }

    /// Where to ask. `id` is what the Hatch calls the song: "track:" or "episode:", a list is "playlist:", and 22 letters and digits.
    static func question(for id: String) -> URL? {
        let parts = id.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 2, ["track", "episode", "playlist"].contains(parts[0]), parts[1].count == 22,
              parts[1].allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber) }) else { return nil }
        return URL(string: "https://open.spotify.com/oembed?url=https://open.spotify.com/\(parts[0])/\(parts[1])")
    }

    /// The answer names a picture. Only one of the service's own, and only by https.
    static func address(in answer: Data) -> URL? {
        guard let text = (try? JSONDecoder().decode(Card.self, from: answer))?.thumbnail_url, let url = URL(string: text),
              url.scheme == "https", let host = url.host()?.lowercased(),
              [".spotifycdn.com", ".scdn.co"].contains(where: { host.hasSuffix($0) }) else { return nil }
        return url
    }

    @MainActor private static var known: [String: URL] = [:]
    /// No picture: a private playlist, for example. Not asked again until the app starts anew.
    @MainActor private static var without: Set<String> = []

    /// The picture of the first of these that has one.
    @MainActor
    static func find(_ ids: [String]) async -> URL? {
        for id in ids where !without.contains(id) {
            if let address = known[id] { return address }
            guard let question = question(for: id), let (answer, response) = try? await URLSession.shared.data(from: question),
                  let code = (response as? HTTPURLResponse)?.statusCode else { continue }
            if let address = code == 200 ? address(in: answer) : nil {
                known[id] = address
                return address
            }
            if (400..<500).contains(code), code != 429 { without.insert(id) }
        }
        return nil
    }
}
