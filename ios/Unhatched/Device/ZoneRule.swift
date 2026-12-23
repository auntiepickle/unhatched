import Foundation

/// A time zone as the POSIX rule that the firmware reads: "<STD>8<DST>7,M3.2.0/2,M11.1.0/2". iOS has only names, so the
/// rule is worked out from the clock changes of the next years, exactly as the web page does it (phoneTimeZone() in
/// hatch-config.js): the Hatch keeps the text, and both have to come to the same one. A zone without a yearly rule gets its
/// present offset.
enum ZoneRule {
    private struct Turn {
        let year: Int, month: Int, day: Int, weekday: Int       // weekday: 0 is Sunday
        let week: Int                                           // the first, second ... of its weekday in the month
        let isLast: Bool                                        // of its weekday in the month
        let at: Int                                             // minutes of that day, on the clock before the change
        let standard: Int, summer: Int                          // minutes west of UTC, as in POSIX
    }

    static func text(for zone: TimeZone, now: Date = .now) -> String {
        let day: TimeInterval = 86_400
        func west(_ time: Date) -> Int { -zone.secondsFromGMT(for: time) / 60 }

        var local = Calendar(identifier: .gregorian)
        local.timeZone = zone
        let year = local.component(.year, from: now)
        var toSummer: [Turn] = [], toStandard: [Turn] = []
        for y in year..<(year + 7) {
            guard let start = local.date(from: DateComponents(year: y, month: 1, day: 1)),
                  let end = local.date(from: DateComponents(year: y + 1, month: 1, day: 1)) else { continue }
            var time = start
            while time < end {
                var before = time, after = time + day
                time = after
                let old = west(before)
                guard old != west(after) else { continue }
                while after.timeIntervalSince(before) > 60 {        // to the minute
                    let middle = before + (after.timeIntervalSince(before) / 120).rounded(.down) * 60
                    if west(middle) == old { before = middle } else { after = middle }
                }
                let new = west(after)
                // The moment of the change on the clock that was right until then, read as if it were UTC.
                let found = turn(at: after - TimeInterval(old * 60), standard: max(old, new), summer: min(old, new))
                if new < old { toSummer.append(found) } else { toStandard.append(found) }
            }
        }
        guard let first = toSummer.first, let on = either(toSummer), let off = either(toStandard) else {
            return "<STD>\(hours(west(now)))"
        }
        return "<STD>\(hours(first.standard))<DST>\(hours(first.summer)),\(on),\(off)"
    }

    private static let utc: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0) ?? .current
        return calendar
    }()

    private static func turn(at wall: Date, standard: Int, summer: Int, isEveBefore: Bool = false) -> Turn {
        let date = isEveBefore ? wall - 86_400 : wall
        let parts = utc.dateComponents([.year, .month, .day, .weekday, .hour, .minute], from: date)
        let day = parts.day ?? 1, days = utc.range(of: .day, in: .month, for: date)?.count ?? 31
        return Turn(year: parts.year ?? 0, month: parts.month ?? 1, day: day, weekday: (parts.weekday ?? 1) - 1,
                    week: (day + 6) / 7, isLast: day + 7 > days,
                    at: (parts.hour ?? 0) * 60 + (parts.minute ?? 0) + (isEveBefore ? 1440 : 0), standard: standard, summer: summer)
    }

    /// The same weekday of the same week in every year, or nil.
    private static func rule(_ turns: [Turn]) -> String? {
        guard let first = turns.first, turns.count >= 6,
              turns.allSatisfy({ $0.month == first.month && $0.weekday == first.weekday && $0.at == first.at }) else { return nil }
        let isSameWeek = turns.allSatisfy({ $0.week == first.week })
        guard turns.allSatisfy({ $0.isLast }) || isSameWeek else { return nil }
        let week = turns.allSatisfy({ $0.isLast }) ? 5 : first.week
        return "M\(first.month).\(week).\(first.weekday)/\(hours(first.at))"
    }

    /// A change at midnight belongs to the evening before in some zones (Chile: the first Saturday, 24:00).
    private static func either(_ turns: [Turn]) -> String? {
        if let plain = rule(turns) { return plain }
        guard !turns.isEmpty, turns.allSatisfy({ $0.at == 0 }) else { return nil }
        var eves: [Turn] = []
        for one in turns {
            guard let midnight = utc.date(from: DateComponents(year: one.year, month: one.month, day: one.day)) else { return nil }
            eves.append(turn(at: midnight, standard: one.standard, summer: one.summer, isEveBefore: true))
        }
        return rule(eves)
    }

    /// "8", "-5:30"
    private static func hours(_ minutes: Int) -> String {
        let size = abs(minutes), rest = size % 60
        return (minutes < 0 ? "-" : "") + "\(size / 60)" + (rest == 0 ? "" : ":" + (rest < 10 ? "0" : "") + "\(rest)")
    }
}
