import SwiftUI
import os

/// Where the lamp stands, and where the page beside it or below it, for any window and any place of iOS's bars. Arithmetic
/// only. Everything is measured from the corner of the whole window, because the lamp lies above the pages.
struct Pose: Equatable {
    /// What a page knows of itself: the window it fills, and what iOS's bars leave of it.
    struct Room: Equatable, Sendable {
        var window: CGSize
        var free: CGRect
        var folds: [CGRect] = []
    }

    enum Moment: Equatable {
        case rest                       // the lamp, and one line
        case panel
        case screen(withLamp: Bool)     // does it leave room for the lamp, where there is little?
    }

    /// The lamp is never smaller than this. Then the page has to scroll.
    static let smallestLamp: CGFloat = 160
    /// Nothing to tap lies closer to the fold.
    static let fromFold: CGFloat = 20
    private static let gap: CGFloat = 12
    private static let highestLamp: CGFloat = 720

    let window: CGSize
    /// Without iOS's bars.
    let free: CGRect
    /// A line across the middle where the screen folds, or nil.
    let fold: CGRect?

    var isWide: Bool { window.width > window.height }

    init(_ room: Room) {
        window = room.window
        free = room.free
        fold = Self.fold(in: room.window, room.folds)
    }

    /// For the lamp. `room` is what the page in front has said; right after the phone was turned that may still be about the
    /// window as it was, and then the bars count as large as they usually are.
    init(window: CGSize, insets: EdgeInsets, column: HorizontalEdge?, room: Room?) {
        if let room, abs(room.window.width - window.width) < 1, abs(room.window.height - window.height) < 1 {
            self.init(room)
            return
        }
        let isWide: Bool = window.width > window.height
        let top: CGFloat = insets.top + (column == nil ? 50 : 0)
        let bottom: CGFloat = insets.bottom + (column == nil && !isWide ? 50 : 0)
        let left: CGFloat = insets.leading + (column == .leading ? 64 : 0)
        let right: CGFloat = insets.trailing + (column == .trailing ? 64 : 0)
        self.init(Room(window: window, free: CGRect(x: left, y: top, width: max(0, window.width - left - right),
                                                    height: max(0, window.height - top - bottom))))
    }

    /// Sideways it stands upright between two pages, upright it lies between two halves. A window as large as the open iPhone
    /// Duo's that says nothing about a fold is taken to have it in the middle.
    private static func fold(in window: CGSize, _ known: [CGRect]) -> CGRect? {
        let isWide: Bool = window.width > window.height
        if let one = known.first(where: { isWide ? $0.height > $0.width : $0.width > $0.height }) { return one }
        guard min(window.width, window.height) >= 600 else { return nil }
        return isWide ? CGRect(x: window.width / 2, y: 0, width: 0, height: window.height)
            : CGRect(x: 0, y: window.height / 2, width: window.width, height: 0)
    }

    // MARK: - What stands where

    func isLampSeen(_ moment: Moment) -> Bool {
        if case .screen(let withLamp) = moment { return withLamp || isWide || fold != nil }
        return true
    }

    /// The lamp itself, without its light on the table. `need` is how high the page's content is.
    func lamp(_ moment: Moment, need: CGFloat = 0) -> CGRect {
        let room = lampRoom(moment, need: need).insetBy(dx: 16, dy: 8)
        guard room.width > 0, room.height > 0 else { return .zero }     // before iOS has said how large the window is
        let height: CGFloat = min(room.height, room.width * LampPlace.ratio, Self.highestLamp)
        let width: CGFloat = height / LampPlace.ratio
        return CGRect(x: room.midX - width / 2, y: room.midY - height / 2, width: width, height: height)
    }

    /// For the panel, the line at rest, or the screen that is open.
    func page(_ moment: Moment, need: CGFloat = 0) -> CGRect {
        guard isLampSeen(moment) else { return free }
        let beside = lampRoom(moment, need: need)
        if isWide {
            let left: CGFloat = fold.map { $0.maxX + Self.fromFold } ?? beside.maxX + Self.gap
            return CGRect(x: left, y: free.minY, width: max(0, free.maxX - left), height: free.height)
        }
        let isBelowFold: Bool = fold != nil && moment != .rest
        let top: CGFloat = isBelowFold ? (fold?.maxY ?? 0) + Self.fromFold : beside.maxY + Self.gap
        return CGRect(x: free.minX, y: top, width: free.width, height: max(0, free.maxY - top))
    }

    /// The same as a distance from the edges that iOS leaves to the page. Padding and not a safe area: a list must not
    /// scroll below the lamp or across the fold.
    func padding(_ moment: Moment, need: CGFloat = 0) -> EdgeInsets {
        let page = page(moment, need: need)
        return EdgeInsets(top: max(0, page.minY - free.minY), leading: max(0, page.minX - free.minX),
                          bottom: max(0, free.maxY - page.maxY), trailing: max(0, free.maxX - page.maxX))
    }

    /// Sideways the lamp has the same place in each moment. Upright it gives way to what is open.
    private func lampRoom(_ moment: Moment, need: CGFloat) -> CGRect {
        if isWide {
            let right: CGFloat = fold.map { $0.minX - Self.fromFold } ?? free.minX + free.width * 0.4
            return CGRect(x: free.minX, y: free.minY, width: max(0, right - free.minX), height: free.height)
        }
        let least: CGFloat = Self.smallestLamp + 16         // with the edge around it
        let left: CGFloat = free.height - need - Self.gap   // over the page
        let height: CGFloat
        switch moment {
        case .rest:
            height = max(least, min(left, free.height - 52 - Self.gap))
        case .panel, .screen:
            if let fold {
                height = max(0, fold.minY - Self.fromFold - free.minY)
            } else if moment == .panel {
                height = max(least, min(left, free.height * 0.45))
            } else {
                height = max(least, free.height * 0.32)
            }
        }
        return CGRect(x: free.minX, y: free.minY, width: free.width, height: height)
    }
}

extension Pose.Room {
    init(_ page: GeometryProxy) {
        let insets = page.safeAreaInsets, size = page.size
        self.init(window: CGSize(width: size.width + insets.leading + insets.trailing, height: size.height + insets.top + insets.bottom),
                  free: CGRect(x: insets.leading, y: insets.top, width: size.width, height: size.height),
                  folds: page.folds.map { $0.offsetBy(dx: insets.leading, dy: insets.top) })
    }
}

extension Pose.Room {
    /// Before iOS has said how large a page is, there can be numbers in it that are none.
    var isKnown: Bool { numbers.allSatisfy { $0.isFinite } && window.width > 0 && window.height > 0 }

    /// The same to the eye. Less than half a point is iOS's rounding.
    func isClose(to other: Pose.Room) -> Bool {
        let mine = numbers, others = other.numbers
        return mine.count == others.count && zip(mine, others).allSatisfy { abs($0 - $1) < 0.5 }
    }

    private var numbers: [CGFloat] {
        [window.width, window.height] + ([free] + folds).flatMap { [$0.minX, $0.minY, $0.width, $0.height] }
    }
}

/// What a page has told of its room. The page draws itself anew for each new room, and iOS then measures it again, so this has
/// to come to an end: the same room is told once, and one that jumps to and fro only until it is clear that it does.
@MainActor
final class RoomMemory {
    private static let log = Logger(subsystem: "io.github.auntiepickle.unhatched", category: "room")
    private var last: Pose.Room?
    private var recent: [(room: Pose.Room, at: TimeInterval)] = []

    /// The room to go by now, or nil when nothing has changed.
    func take(_ new: Pose.Room, at now: TimeInterval = ProcessInfo.processInfo.systemUptime) -> Pose.Room? {
        guard new.isKnown else { return nil }
        if let last, last.isClose(to: new) { return nil }
        recent.removeAll { now - $0.at > 1 }
        if recent.filter({ $0.room.isClose(to: new) }).count >= 2 {
            // The smaller one fits in both cases.
            guard let last, new.free.width * new.free.height < last.free.width * last.free.height else { return nil }
            Self.log.notice("jumps to and fro, stays with \(String(describing: new), privacy: .public)")
        } else {
            recent.append((new, now))
            #if DEBUG
            Self.log.notice("\(String(describing: new), privacy: .public)")
            #endif
        }
        last = new
        return new
    }
}

private struct RoomReader: ViewModifier {
    let action: (Pose.Room) -> Void
    @State private var memory = RoomMemory()

    func body(content: Content) -> some View {
        // As large as iOS lets the page be, whatever stands in it: what the page does with its room must not change the room.
        content
            .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity, alignment: .top)
            .background {
                Color.clear
                    .onGeometryChange(for: Pose.Room.self, of: { Pose.Room($0) }) { new in
                        if let room = memory.take(new) { action(room) }
                    }
                    .ignoresSafeArea(.keyboard)
            }
    }
}

extension View {
    /// Tells what iOS's bars leave for this page, whatever the keyboard covers of it for a while.
    func onRoomChange(_ action: @escaping (Pose.Room) -> Void) -> some View { modifier(RoomReader(action: action)) }

    /// Tells how high this is.
    func onHeightChange(_ action: @escaping (CGFloat) -> Void) -> some View {
        onGeometryChange(for: CGFloat.self, of: { $0.size.height }) { new in action(new) }
    }
}
