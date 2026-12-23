import Foundation

/// When to give up on the stream and when to try again, without a clock or a network of its own.
///
/// The Hatch says something at least every 10 seconds. One that is unplugged does not hang up, so silence has to count:
/// after 25 seconds the app connects again, quietly, and says so only if that fails.
struct Listening: Equatable, Sendable {
    static let silence: TimeInterval = 25
    static let patience: TimeInterval = 6           // for a new connection to open
    static let pause: TimeInterval = 3              // before the next try
    static let long: TimeInterval = 15              // gone for so long that it is worth more than one line

    enum Phase: Equatable, Sendable {
        case closed
        case opening(since: Date)
        case open(heardAt: Date)
        case resting(until: Date)
    }

    enum Verdict: Equatable, Sendable {
        case fine
        case connect            // now
        case lost               // it has not opened: treat it as an error
    }

    private(set) var phase = Phase.closed
    /// nil: nothing heard yet. True: reports arrive. False: the connection is down.
    private(set) var isOnline: Bool?
    private(set) var offlineSince: Date?

    mutating func connecting(at now: Date) { phase = .opening(since: now) }

    /// Returns true when the Hatch is back after it was gone.
    mutating func heard(at now: Date) -> Bool {
        phase = .open(heardAt: now)
        let isBack = isOnline == false
        isOnline = true
        offlineSince = nil
        return isBack
    }

    mutating func lost(at now: Date) {
        phase = .resting(until: now.addingTimeInterval(Self.pause))
        if isOnline != false { offlineSince = now }
        isOnline = false
    }

    mutating func closed() { phase = .closed }

    func check(at now: Date) -> Verdict {
        switch phase {
        case .closed: .fine
        case .opening(let since): now.timeIntervalSince(since) > Self.patience ? .lost : .fine
        case .open(let heardAt): now.timeIntervalSince(heardAt) > Self.silence ? .connect : .fine
        case .resting(let until): now >= until ? .connect : .fine
        }
    }

    func isLongGone(at now: Date) -> Bool {
        guard let offlineSince else { return false }
        return now.timeIntervalSince(offlineSince) >= Self.long
    }
}
