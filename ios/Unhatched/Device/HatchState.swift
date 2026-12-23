import Foundation

/// Everything the Hatch has reported, and what this phone has asked for and not seen done yet.
///
/// What a tap asks for is shown at once, as a wish that lies over the report. It goes when the Hatch reports that control
/// after it has answered the command, when the command does not arrive, or when the Hatch says nothing about it for two
/// seconds. Then the control shows again what the Hatch last said: nothing here stays true only because it was tapped.
struct HatchState: Equatable, Sendable {
    /// For the answer to a command: which wishes it made.
    struct Ticket: Equatable, Sendable {
        fileprivate let wishes: [String: Int]
    }

    struct Change: Equatable, Sendable {
        let before: Entity?
        let now: Entity
    }

    private struct Wish: Equatable, Sendable {
        let number: Int
        let patch: Patch
        var isHeard = false             // the Hatch has reported this control since
        var until: Date?                // it has answered the command: how long the wish may still stand
    }

    private var reported: [String: Entity] = [:]
    private var wishes: [String: Wish] = [:]
    private var claims: [String: Int] = [:]             // the latest wish for each control, also after it has been met
    private var count = 0
    private var fresh: Set<String> = []

    /// After the phone was asleep: what is shown is old until the light and the sound have been reported again.
    private(set) var isStale = false

    /// Never show a Hatch that nobody has reported.
    var isKnown: Bool { reported[ID.light] != nil && reported[ID.sound] != nil }

    /// With what has been asked for.
    subscript(id: String) -> Entity? {
        guard let entity = reported[id] else { return nil }
        return wishes[id].map { entity.with($0.patch) } ?? entity
    }

    func isWished(_ id: String) -> Bool { wishes[id] != nil }

    // MARK: - What the Hatch says

    /// The data of one "state" event.
    mutating func take(_ text: String) -> Change? {
        guard let report = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any],
              let id = report["id"] as? String else { return nil }
        let before = reported[id]
        guard var now = before ?? Entity(report) else { return nil }
        if before != nil { now.merge(report) }
        reported[id] = now
        if var wish = wishes[id] {
            wish.isHeard = true
            wishes[id] = wish.until == nil ? wish : nil
        }
        fresh.insert(id)
        if isStale, fresh.contains(ID.light), fresh.contains(ID.sound) { isStale = false }
        return Change(before: before, now: now)
    }

    /// The connection is a new one, or the phone was away: everything has to be reported again.
    mutating func grewOld() {
        fresh = []
        isStale = isKnown
    }

    // MARK: - What this phone asks for

    mutating func expect(_ patches: [String: Patch]) -> Ticket {
        count += 1
        for (id, patch) in patches {
            wishes[id] = Wish(number: count, patch: patch)
            claims[id] = count
        }
        return Ticket(wishes: patches.mapValues { _ in count })
    }

    /// Nobody has asked for something else since.
    func stands(_ ticket: Ticket) -> Bool {
        ticket.wishes.allSatisfy { claims[$0.key] == $0.value }
    }

    mutating func answered(_ ticket: Ticket, arrived: Bool, at now: Date) {
        for (id, number) in ticket.wishes {
            guard var wish = wishes[id], wish.number == number else { continue }
            if !arrived || wish.isHeard {
                wishes[id] = nil
            } else {
                // Music and streams need a moment to let go of the speaker.
                wish.until = now.addingTimeInterval(id == ID.nowPlaying ? 6 : 2)
                wishes[id] = wish
            }
        }
    }

    /// Is there a wish whose time is over?
    func isExpiring(at now: Date) -> Bool {
        wishes.values.contains { wish in wish.until.map { $0 <= now } ?? false }
    }

    mutating func expire(at now: Date) {
        wishes = wishes.filter { item in item.value.until.map { $0 > now } ?? true }
    }
}
