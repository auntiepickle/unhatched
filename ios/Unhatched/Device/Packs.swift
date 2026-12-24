import Foundation
import Observation

// Sound packs: folders of stories that the Hatch loads onto its card by itself. The contract is. The Hatch
// gets the stories; the phone only reads what a link offers. On the Hatch a pack is a playlist, so it is played in Shelf.swift.

/// The answer to GET /packs, and to every POST that worked.
struct PacksReply: Decodable, Equatable, Sendable {
    struct Pack: Decodable, Hashable, Identifiable, Sendable {
        let id: String
        let name: String
        var by: String?
        let n: Int                  // stories; 0 while the Hatch has not read the pack yet
        let on: Int                 // how many of them are on the card
        var bytes: Int64?
        let state: String           // ready, loading, waiting, error
        /// error: offline, not-found, not-a-pack, full, damaged. waiting: sound (it plays) or turn (another pack is first).
        var why: String?

        /// As a playlist (`ShelfReply.Own`).
        var list: String { "pack-" + id }
        var isUnderWay: Bool { state == "loading" || state == "waiting" }
        /// It was stopped, or something is wrong: the rest can be asked for again.
        var isPart: Bool { !isUnderWay && !isWhole }
        var isWhole: Bool { n > 0 && on >= n }
    }

    var packs: [Pack]
    var free: Int64?                // bytes; nil: nobody has counted yet
    var max: Int?
}

/// A pack that somebody offers.
struct PackOffer: Hashable, Identifiable, Sendable {
    let id: String
    let name: String
    var about: String?
    var by: String?
    var licence: String?
    var stories: Int?
    var seconds: Int?
    var bytes: Int64?
    var cover: URL?
    /// The folder that the Hatch loads from.
    let place: URL
}

/// What is behind a link: one pack, or a collection of them.
struct PackCollection: Hashable, Identifiable, Sendable {
    let link: URL
    let name: String
    let packs: [PackOffer]
    var id: URL { link }
}

/// Reads what a link offers. Everything in the file is relative to the link.
enum PackLink {
    enum Problem: Error, Equatable { case notALink, notSecure, noAnswer, nothingThere }

    /// The folder that is meant: "example.org/packs", a link to its packs.json or pack.txt, or a page of GitHub.
    static func folder(_ text: String) throws -> URL {
        var text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.contains("://") { text = "https://" + text }
        guard text.count <= 280, var parts = URLComponents(string: text), let host = parts.host?.lowercased(), !host.isEmpty,
              host.contains(".") || host == "localhost", parts.user == nil, parts.password == nil else { throw Problem.notALink }
        switch parts.scheme?.lowercased() {
        case "https": parts.scheme = "https"
        case "http" where isAtHome(host): parts.scheme = "http"
        case "http": throw Problem.notSecure
        default: throw Problem.notALink
        }
        parts.host = host
        parts.query = nil
        parts.fragment = nil
        for file in ["packs.json", "pack.txt"] where parts.path.hasSuffix("/" + file) { parts.path.removeLast(file.count) }
        if host == "github.com" || host == "www.github.com" { try toFiles(&parts) }
        if !parts.path.hasSuffix("/") { parts.path += "/" }
        guard let url = parts.url, isPlain(url) else { throw Problem.notALink }
        return url
    }

    /// The page of a repository, or of a folder in it, as the place of its files.
    private static func toFiles(_ parts: inout URLComponents) throws {
        var path = parts.path.split(separator: "/").map(String.init)
        guard path.count >= 2 else { throw Problem.notALink }
        if path[1].hasSuffix(".git") { path[1].removeLast(4) }
        var place = [path[0], path[1], "HEAD"]
        if path.count >= 4, path[2] == "tree" || path[2] == "blob" { place = [path[0], path[1]] + path[3...] }
        parts.host = "raw.githubusercontent.com"
        parts.path = "/" + place.joined(separator: "/") + "/"
    }

    /// Without the s only from a computer at home. The Hatch refuses anything else, too.
    static func isAtHome(_ host: String) -> Bool {
        if host == "localhost" || host.hasSuffix(".local") { return true }
        let numbers = host.split(separator: ".", omittingEmptySubsequences: false).map { Int($0) }
        guard numbers.count == 4, let a = numbers[0], let b = numbers[1], numbers.allSatisfy({ $0.map { 0...255 ~= $0 } ?? false }) else { return false }
        return a == 10 || (a == 172 && 16...31 ~= b) || (a == 192 && b == 168)
    }

    /// The Hatch takes no other letters in an address.
    private static func isPlain(_ url: URL) -> Bool {
        let text = url.absoluteString
        return text.count <= 300 && text.utf8.allSatisfy { $0 > 0x20 && $0 < 0x7F } && !text.contains { "\"'<>\\?#@".contains($0) }
    }

    /// What the Hatch calls a pack: at most 32 of a-z, 0-9 and "-".
    static func name(for text: String) -> String {
        let plain = text.lowercased().map { $0.isASCII && ($0.isLetter || $0.isNumber) ? $0 : "-" }
        let words = String(plain).split(separator: "-").joined(separator: "-")
        return String(words.prefix(32)).trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    }

    /// packs.json
    private struct File: Decodable {
        struct Entry: Decodable {
            let id: String?
            let name: String
            let url: String
            var about: String?
            var by: String?
            var licence: String?
            var n: Int?
            var seconds: Int?
            var bytes: Int64?
            var cover: String?
        }

        let unhatched_packs: Int
        var name: String?
        let packs: [Entry]
    }

    static func collection(_ data: Data, at link: URL) -> PackCollection? {
        guard let file = try? JSONDecoder().decode(File.self, from: data), file.unhatched_packs == 1 else { return nil }
        var offers: [PackOffer] = []
        for one in file.packs.prefix(100) {
            guard let there = URL(string: one.url, relativeTo: link)?.absoluteURL, let place = try? folder(there.absoluteString) else { continue }
            let id = name(for: one.id ?? one.name)
            if id.isEmpty || offers.contains(where: { $0.id == id }) { continue }
            let cover = one.cover.flatMap { URL(string: $0, relativeTo: link)?.absoluteURL }.flatMap { $0.scheme == "https" ? $0 : nil }
            offers.append(PackOffer(id: id, name: one.name, about: one.about, by: one.by, licence: one.licence, stories: one.n,
                                    seconds: one.seconds, bytes: one.bytes, cover: cover, place: place))
        }
        return offers.isEmpty ? nil : PackCollection(link: link, name: file.name ?? link.host() ?? "Sound packs", packs: offers)
    }

    /// pack.txt: "unhatched-pack<TAB>1<TAB>name<TAB>by", then "path<TAB>bytes<TAB>crc<TAB>seconds<TAB>title" for each story.
    static func single(_ data: Data, at link: URL) -> PackCollection? {
        let lines = String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline)
        guard let head = lines.first?.split(separator: "\t", omittingEmptySubsequences: false), head.count >= 3,
              head[0] == "unhatched-pack", head[1] == "1", !head[2].isEmpty else { return nil }
        let stories = lines.dropFirst().map { $0.split(separator: "\t", omittingEmptySubsequences: false) }.filter { $0.count >= 5 }
        guard !stories.isEmpty else { return nil }
        let title = String(head[2]), folder = name(for: link.lastPathComponent), id = folder.isEmpty || folder == "head" ? name(for: title) : folder
        guard !id.isEmpty else { return nil }
        let seconds: [Int] = stories.map { Int($0[3]) ?? 0 }, bytes: [Int64] = stories.map { Int64($0[1]) ?? 0 }
        let by = head.count > 3 && !head[3].isEmpty ? String(head[3]) : nil
        let offer = PackOffer(id: id, name: title, by: by, stories: stories.count, seconds: seconds.reduce(0, +), bytes: bytes.reduce(0, +), place: link)
        return PackCollection(link: link, name: title, packs: [offer])
    }
}

/// The way to what a link offers: not the Hatch, but the internet. The tests put their own in its place.
protocol PackShop: Sendable {
    /// nil: there is no such file. Throws when nobody answers.
    func file(_ address: URL) async throws -> Data?
}

struct OnlineShop: PackShop {
    func file(_ address: URL) async throws -> Data? {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.timeoutIntervalForRequest = 15
        configuration.timeoutIntervalForResource = 30
        let session = URLSession(configuration: configuration)
        defer { session.finishTasksAndInvalidate() }
        let (data, response) = try await session.data(from: address)
        guard (response as? HTTPURLResponse)?.statusCode == 200, data.count <= 1_000_000 else { return nil }
        return data
    }
}

/// The sound packs of the Hatch on the screen. It lives as long as its `Device`.
@MainActor
@Observable
final class Packs {
    /// Our own collection. nil until there is one that everybody may see.
    static let ours: URL? = nil

    /// nil: not read yet, or a firmware without packs.
    private(set) var reply: PacksReply?
    /// What the links offer that this phone knows, in the order in which they were added.
    private(set) var collections: [PackCollection] = []
    /// The packs that were tapped and are not in the Hatch's answer yet.
    private(set) var asking: Set<String> = []

    @ObservationIgnored let device: Device
    @ObservationIgnored private let way: any ShelfWay
    @ObservationIgnored private let shop: any PackShop
    @ObservationIgnored private let pause: Duration

    init(device: Device, way: (any ShelfWay)? = nil, shop: any PackShop = OnlineShop(), pause: Duration = .seconds(3)) {
        self.device = device
        if let way { self.way = way } else { self.way = device.client }
        self.shop = shop
        self.pause = pause
    }

    var packs: [PacksReply.Pack] { reply?.packs ?? [] }
    func pack(_ id: String) -> PacksReply.Pack? { packs.first { $0.id == id } }

    /// What a link of this phone says about it.
    func offer(_ id: String) -> PackOffer? { collections.lazy.flatMap(\.packs).first { $0.id == id } }

    /// Until the Hatch has read the pack it knows only its id, and the link knows the name.
    func title(_ pack: PacksReply.Pack) -> String { pack.n > 0 ? pack.name : offer(pack.id)?.name ?? pack.name }

    /// The words under its name.
    func state(_ pack: PacksReply.Pack) -> String {
        PackWords.state(pack, after: packs.first { $0.state == "loading" }.map { title($0) })
    }

    /// The Hatch keeps 200 MB of its card free. Nobody knows when it has not counted, or the link does not say.
    func hasRoom(for offer: PackOffer) -> Bool {
        guard let free = reply?.free, let bytes = offer.bytes else { return true }
        return bytes < free - 200_000_000        // the link's number can be any: nothing is added to it
    }
    var isFull: Bool { packs.count >= reply?.max ?? 8 }

    // MARK: - The Hatch

    func refresh() async { take(try? await way.ask("GET", "/packs", form: [])) }

    /// While the screen is open.
    func watch() async {
        while !Task.isCancelled {
            await refresh()
            let isBusy = packs.contains { $0.isUnderWay } || reply?.free == nil
            try? await Task.sleep(for: isBusy ? pause : pause * 5)
        }
    }

    func add(_ offer: PackOffer) async {
        guard await ask(for: offer.id, from: offer.place) else { return }          // also the rest of one, from a new place
        device.say("The Hatch loads \(offer.name) whenever no sound plays. You can put the phone away.")
    }

    /// The same pack again, from where it came: the Hatch gets what is missing, and looks for changes.
    func addAgain(_ pack: PacksReply.Pack) async {
        if await ask(for: pack.id, from: nil) { device.speak(state(self.pack(pack.id) ?? pack)) }
    }

    private func ask(for id: String, from place: URL?) async -> Bool {
        guard asking.insert(id).inserted else { return false }
        defer { asking.remove(id) }
        let form: [(String, String)] = [("do", "add"), ("id", id)] + (place.map { [("url", $0.absoluteString)] } ?? [])
        let answer = try? await way.ask("POST", "/packs", form: form)
        if take(answer) { return true }
        switch answer?.code {
        case 400 where place == nil: device.say("The Hatch doesn't know where this pack came from. Look at its link below, and load the rest there.")
        case 409: device.say("The Hatch has room for \(reply?.max ?? 8) sound packs. Remove one first.")
        case 507: device.say("There is not enough room on the Hatch's card.")
        case 500: device.say("The Hatch is still looking at its card. Try again in a moment.")
        default: complain(answer)
        }
        return false
    }

    /// What is on the card stays and can be played.
    func stop(_ id: String) async { await ask("stop", id) }

    /// Its stories are deleted from the card.
    func remove(_ id: String) async { await ask("remove", id) }

    private func ask(_ what: String, _ id: String) async {
        let answer = try? await way.ask("POST", "/packs", form: [("do", what), ("id", id)])
        if !take(answer) { complain(answer) }
    }

    @discardableResult
    private func take(_ answer: HatchAnswer?) -> Bool {
        guard let answer else { return false }
        if answer.code == 404 { reply = nil }
        guard answer.code == 200, let new = try? JSONDecoder().decode(PacksReply.self, from: answer.data) else { return false }
        if new != reply { reply = new }
        return true
    }

    private func complain(_ answer: HatchAnswer?) {
        guard device.listening.isOnline != false else { return }        // the line on the screen says it already
        device.say(answer == nil ? "The Hatch isn't answering. Try again in a moment." : "The Hatch didn't get that. Try again.")
    }

    // MARK: - What there is to add

    /// The collections that this phone knows. A link that does not answer now is left out, not forgotten.
    func readCollections() async {
        let links = [Self.ours].compactMap { $0 } + device.kept.packLinks.compactMap { try? PackLink.folder($0) }
        for link in links {                         // also the known ones: a collection grows
            if let found = try? await look(at: link) { show(found) }
        }
    }

    /// Reads a link and keeps it.
    func open(_ text: String) async throws -> PackCollection {
        let found = try await look(at: PackLink.folder(text))
        show(found)
        device.keepPackLink(found.link.absoluteString, isKept: true)
        return found
    }

    func forget(_ collection: PackCollection) {
        collections.removeAll { $0.link == collection.link }
        device.keepPackLink(collection.link.absoluteString, isKept: false)
    }

    private func show(_ new: PackCollection) {
        if let at = collections.firstIndex(where: { $0.link == new.link }) { collections[at] = new } else { collections.append(new) }
    }

    private func look(at link: URL) async throws -> PackCollection {
        do {
            if let data = try await shop.file(link.appending(path: "packs.json")), let found = PackLink.collection(data, at: link) { return found }
            if let data = try await shop.file(link.appending(path: "pack.txt")), let found = PackLink.single(data, at: link) { return found }
        } catch {
            throw PackLink.Problem.noAnswer
        }
        throw PackLink.Problem.nothingThere
    }
}

// MARK: - The words

enum PackWords {
    static func stories(_ count: Int) -> String { count == 1 ? "1 story" : "\(count) stories" }

    /// "155 MB", "1.2 GB"
    static func size(_ bytes: Int64) -> String {
        if bytes >= 1_000_000_000 { return String(format: "%.1f GB", Double(bytes) / 1_000_000_000) }
        return "\(max(1, Int((Double(bytes) / 1_000_000).rounded()))) MB"
    }

    /// "5 h 24 min"
    static func length(_ seconds: Int) -> String {
        let minutes = max(1, seconds / 60)
        return minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h \(minutes % 60) min"
    }

    /// Under the name of a pack on the Hatch, as on its own page (packState in hatch-config.js). `first` is the pack that loads now.
    static func state(_ pack: PacksReply.Pack, after first: String? = nil) -> String {
        let count = pack.n == 0 ? "" : "\(pack.on) of \(stories(pack.n))"
        switch pack.state {
        case "loading": return count.isEmpty ? "Starting to load..." : "\(count), loading..."
        case "waiting": return count.isEmpty ? waiting("Loads", pack.why, first) : count + ". " + waiting("Goes on", pack.why, first)
        case "error": return (count.isEmpty ? "" : count + ". ") + problem(pack.why ?? "")
        default:
            if pack.isPart { return count.isEmpty ? "Not loaded" : count + ". Stopped." }
            return ([stories(pack.n)] + (pack.bytes.map { [size($0)] } ?? [])).joined(separator: ", ")
        }
    }

    private static func waiting(_ verb: String, _ why: String?, _ first: String?) -> String {
        if why == "sound" { return verb + " when no sound plays." }
        if why == "turn", let first { return "Next, after \(first)." }
        return verb + " in a moment."
    }

    static func problem(_ why: String) -> String {
        switch why {
        case "offline": "The Hatch can't reach the pack's server. It tries again every few minutes."
        case "not-found": "Something is not at the link any more. What is on the Hatch still plays."
        case "not-a-pack": "There is no sound pack at this link."
        case "full": "Not enough room on the Hatch's card. Remove a pack, and this one goes on."
        case "damaged": "A file arrived damaged. Load the rest to try again."
        default: "The pack couldn't be loaded."
        }
    }

    /// Under the name of a pack to add.
    static func about(_ offer: PackOffer) -> String {
        let parts = [offer.stories.map { stories($0) }, offer.seconds.flatMap { $0 > 0 ? length($0) : nil }, offer.bytes.flatMap { $0 > 0 ? size($0) : nil }]
        return parts.compactMap { $0 }.joined(separator: ", ")
    }

    static func words(_ problem: PackLink.Problem) -> String {
        switch problem {
        case .notALink: "That is not a link to a website."
        case .notSecure: "The link has to begin with https."
        case .noAnswer: "Nobody answers at this link. Check it, and this iPhone's internet."
        case .nothingThere: "There is no sound pack at this link."
        }
    }
}
