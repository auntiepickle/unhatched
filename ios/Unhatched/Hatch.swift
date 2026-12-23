import Foundation

/// One Hatch that this phone knows.
struct Hatch: Codable, Identifiable, Equatable, Sendable {
    var id = UUID()
    var name: String
    var address: HatchAddress
    /// From the network announcement. It stays the same when the Hatch gets another address or name.
    var mac: String?
    /// Where it answered before: at home it has its name, and over a VPN a number. The app tries both.
    var other: HatchAddress?

    /// It answers at another address now. The one before is kept.
    func moved(to new: HatchAddress) -> Hatch {
        guard new != address else { return self }
        var hatch = self
        hatch.other = address
        hatch.address = new
        return hatch
    }
}

/// Where a Hatch answers. Always plain http on the home network.
struct HatchAddress: Codable, Hashable, Sendable {
    let host: String
    let port: Int

    init(host: String, port: Int = 80) {
        self.host = host
        self.port = port
    }

    /// What a person types or pastes: "192.168.1.20", "http://nursery-hatch.local/", "nursery-hatch", "10.0.0.5:8080".
    /// A name without a dot is the Hatch's own name, which the network knows with ".local" behind it. Any other name is
    /// refused here, because iOS would refuse plain http to it (see Info.plist).
    init?(typed: String) {
        var text = typed.lowercased().filter { !$0.isWhitespace }
        for scheme in ["http://", "https://"] where text.hasPrefix(scheme) {
            text.removeFirst(scheme.count)
        }
        text = String(text.prefix { !"/?#".contains($0) })

        let parts = text.split(separator: ":", omittingEmptySubsequences: false)
        guard let name = parts.first, !name.isEmpty, parts.count <= 2 else { return nil }
        var port = 80
        if parts.count == 2 {
            guard let number = Int(parts[1]), (1...65535).contains(number) else { return nil }
            port = number
        }

        let labels = name.split(separator: ".", omittingEmptySubsequences: false)
        let allowed = Set("abcdefghijklmnopqrstuvwxyz0123456789-")
        guard labels.allSatisfy({ !$0.isEmpty && $0.allSatisfy(allowed.contains) }) else { return nil }
        if labels.allSatisfy({ $0.allSatisfy(\.isNumber) }) {       // numbers only: a whole address or a mistake
            guard labels.count == 4, labels.allSatisfy({ $0.count <= 3 && Int($0)! <= 255 }) else { return nil }
        } else if labels.count > 1, labels.last != "local" {
            return nil
        }
        let isShort = labels.count == 1 && name != "localhost"
        self.init(host: isShort ? "\(name).local" : String(name), port: port)
    }

    /// As it is shown, and as it can be typed again.
    var text: String { port == 80 ? host : "\(host):\(port)" }

    var origin: String { "http://\(text)" }

    /// `path` starts with a slash and is percent-encoded already.
    func url(_ path: String) -> URL { URL(string: origin + path)! }

    /// Is it this Hatch that asks for a login? Nobody else ever gets it.
    func asksForLogin(in space: URLProtectionSpace) -> Bool {
        [NSURLAuthenticationMethodDefault, NSURLAuthenticationMethodHTTPBasic, NSURLAuthenticationMethodHTTPDigest]
            .contains(space.authenticationMethod) && space.host.lowercased() == host && space.port == port
    }
}

struct Login: Codable, Equatable, Sendable {
    var user: String
    var password: String
}

/// The Hatches this phone knows and the one on the screen. The app and its Siri actions both read it.
struct HatchStore {
    private let defaults: UserDefaults

    init(_ defaults: UserDefaults = .standard) { self.defaults = defaults }

    var hatches: [Hatch] {
        get { read([Hatch].self, "hatches") ?? [] }
        nonmutating set { write(newValue, "hatches") }
    }

    var currentID: UUID? {
        get { read(UUID.self, "current") }
        nonmutating set { write(newValue, "current") }
    }

    var current: Hatch? { hatches.first { $0.id == currentID } ?? hatches.first }

    /// What this phone keeps for a Hatch: scenes, favorites, sounds played last.
    func kept(for id: UUID) -> KeptOnPhone? { read(KeptOnPhone.self, "kept-\(id)") }
    func keep(_ kept: KeptOnPhone?, for id: UUID) { write(kept, "kept-\(id)") }

    private func read<T: Decodable>(_ type: T.Type, _ key: String) -> T? {
        defaults.data(forKey: key).flatMap { try? JSONDecoder().decode(type, from: $0) }
    }

    private func write<T: Encodable>(_ value: T?, _ key: String) {
        defaults.set(value.flatMap { try? JSONEncoder().encode($0) }, forKey: key)
    }
}
