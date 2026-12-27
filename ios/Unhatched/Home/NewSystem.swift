import SwiftUI

// What iOS has only since version 26 or 27, in one place, each with what the app does without it. Nothing else in the app asks
// for a version. The bars are drawn from plain data (`BarItem`), because a toolbar's builder takes "if #available" only since iOS
// 17.5, and the app starts at 17.0: a view's builder takes it, so the choice is made there.

extension EnvironmentValues {
    /// The side on which iOS stacks the bars' buttons (the iPhone Duo), or nil where bars lie across the screen.
    var columnEdge: HorizontalEdge? {
        if #available(iOS 27.1, *) { return toolbarVerticalEdge }
        return nil
    }
}

extension GeometryProxy {
    /// Where the screen folds, in the coordinates of this view; empty when nothing folds here, and before iOS 27.1.
    var folds: [CGRect] {
        if #available(iOS 27.1, *) { return reservedRegions(kind: .division).map { $0.frame } }
        return []
    }
}

// MARK: - Glass

// Glass is for what lies over the lamp or takes a finger. Lists stay plain, and glass never lies on glass: a chip on a panel is
// only a lighter spot. iOS itself makes it solid for those who have asked for less transparency.

/// Pieces of glass that belong together: they flow into each other when one takes the place of another.
struct GlassGroup<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        if #available(iOS 26.0, *) {
            GlassEffectContainer(spacing: 8) { content }
        } else {
            content
        }
    }
}

extension View {
    /// A panel over the lamp's light. A little of the room's dark is in it, so that words stay easy to read over a bright lamp.
    @ViewBuilder
    func glassPanel(radius: CGFloat = 30) -> some View {
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        if #available(iOS 26.0, *) {
            glassEffect(.regular.tint(Color.ground.opacity(0.35)), in: shape)
        } else {
            background(.ultraThinMaterial, in: shape)
        }
    }

    /// Something to tap, or to type into: it answers the finger. `tint` fills it for the one thing to do; `isDark` is for
    /// words over the lit lamp.
    @ViewBuilder
    func glassButton(tint: Color? = nil, isDark: Bool = false, in shape: some Shape = Capsule()) -> some View {
        if #available(iOS 26.0, *) {
            contentShape(shape).glassEffect(.regular.tint(isDark ? Color.ground.opacity(0.5) : tint).interactive(), in: shape)
        } else {
            contentShape(shape).background(tint ?? Color.surface2, in: shape)
        }
    }

    /// What stands still over a list: the rows go under it and fade there. Not with iOS's own `safeAreaBar`: its blur reached far
    /// below the head and hid the first rows (seen on the iPhone Duo, iOS 27.1).
    func listHead<Head: View>(@ViewBuilder _ head: () -> Head) -> some View {
        safeAreaInset(edge: .top, spacing: 0) {
            head().background {
                LinearGradient(stops: [.init(color: .ground, location: 0), .init(color: .ground, location: 0.9), .init(color: .ground.opacity(0), location: 1)],
                               startPoint: .top, endPoint: .bottom)
                    .allowsHitTesting(false)
            }
        }
    }

    /// The rows fade out before the buttons of the lower bar: words that show between them disturb. In the page's own dark, not with
    /// iOS's hard edge: that is a lighter strip across the screen, also where nothing scrolls.
    @ViewBuilder
    func clearLowerEdge() -> some View {
        if #available(iOS 26.0, *) { scrollEdgeEffectHidden(true, for: .bottom).overlay { LowerEdge() } } else { self }
    }

    /// The same piece of glass, whatever shape it has at the moment.
    @ViewBuilder
    func sameGlass(_ name: String, in space: Namespace.ID) -> some View {
        if #available(iOS 26.0, *) { glassEffectID(name, in: space) } else { self }
    }
}

private struct LowerEdge: View {
    var body: some View {
        GeometryReader { page in
            LinearGradient(stops: [.init(color: .ground.opacity(0), location: 0), .init(color: .ground, location: 0.45), .init(color: .ground, location: 1)],
                           startPoint: .top, endPoint: .bottom)
                .frame(height: page.safeAreaInsets.bottom + 20)
                .frame(maxHeight: .infinity, alignment: .bottom)
                .ignoresSafeArea()                 // also below the keyboard
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

// MARK: - Bars

extension View {
    /// The buttons of the bars, in their order, and what is always behind "More".
    func bars(_ items: [BarItem], more: [BarItem] = []) -> some View { modifier(Bars(items: items, more: more)) }
}

private struct Bars: ViewModifier {
    let items: [BarItem]
    let more: [BarItem]
    @Environment(\.columnEdge) private var columnEdge
    @Environment(\.verticalSizeClass) private var height

    func body(content: Content) -> some View {
        // Across an upright screen the buttons spread over the lower bar. An iPhone on its side is too low for two bars: all
        // of them go to the upper one, Stop at the end. In the column iOS stacks them by itself.
        let isOneBar = columnEdge == nil && height == .compact
        let isSpread = (columnEdge == nil && !isOneBar) || TestArguments.bar == "spacers"
        if #available(iOS 27.0, *) {
            content.toolbar { NewBar(items: items, more: more, isSpread: isSpread, isOneBar: isOneBar) }
        } else {
            content.toolbar { OldBar(items: items, more: more, isSpread: isSpread, isOneBar: isOneBar) }
        }
    }
}

private struct BarButton: View {
    let item: BarItem

    var body: some View {
        // Only a plain button with a title and a symbol: iOS leaves any other view lying across.
        Button(item.title, systemImage: item.symbol, action: item.act)
            .symbolVariant(.fill)
            .fontWeight(.semibold)
            .tint(item.isOn || item.place == .confirming ? Color.coral : item.isQuiet ? Color.dim : Color.bright)
            .disabled(!item.isEnabled)
            .accessibilityAddTraits(item.isOn ? .isSelected : [])
    }
}

private struct MoreItems: View {
    let items: [BarItem]

    var body: some View {
        ForEach(items) { item in
            Button(action: item.act) {
                Text(item.title)
                if !item.detail.isEmpty { Text(item.detail) }       // a menu shows it below the title
                Image(systemName: item.symbol)
            }
            .disabled(!item.isEnabled)
        }
    }
}

private extension [BarItem] {
    /// Between two buttons of the lower bar that do not belong together.
    func hasSpacer(before at: Int) -> Bool {
        guard at > 0, at < count, !self[at].isJoined else { return false }
        return self[at].place == .bottom && self[at - 1].place == .bottom
    }

    /// The only button of the lower bar. It stands at the end: Stop and Play have the same place on every screen.
    func isAlone(_ at: Int) -> Bool {
        at < count && self[at].place == .bottom && filter { $0.place == .bottom }.count == 1
    }
}

// Ten places, not a loop: ForEach in a toolbar is newer than the oldest iOS that the app runs on.

@available(iOS 27.0, *)
private struct NewBar: ToolbarContent {
    let items: [BarItem]
    let more: [BarItem]
    let isSpread: Bool
    let isOneBar: Bool

    var body: some ToolbarContent {
        firstHalf
        secondHalf
        if !more.isEmpty {
            ToolbarOverflowMenu { MoreItems(items: more) }
        }
    }

    @ToolbarContentBuilder
    private var firstHalf: some ToolbarContent {
        place(0)
        place(1)
        place(2)
        place(3)
        place(4)
    }

    @ToolbarContentBuilder
    private var secondHalf: some ToolbarContent {
        place(5)
        place(6)
        place(7)
        place(8)
        place(9)
    }

    @ToolbarContentBuilder
    private func place(_ at: Int) -> some ToolbarContent {
        if isSpread, items.hasSpacer(before: at) || items.isAlone(at) {
            ToolbarSpacer(.flexible, placement: .bottomBar)
        } else if !isSpread, !isOneBar, at > 1, at == items.count - 1, items.hasSpacer(before: at) {
            ToolbarSpacer(.fixed, placement: .bottomBar)            // in the column Stop has a piece of glass of its own, too
        }
        if at < items.count {
            ToolbarItem(placement: placement(items[at].place)) { BarButton(item: items[at]) }
                .visibilityPriority(items[at].isImportant ? .high : .automatic)
        }
    }

    private func placement(_ place: BarItem.Place) -> ToolbarItemPlacement {
        switch place {
        case .leading: .cancellationAction
        case .confirming: .confirmationAction
        case .pinned: .topBarPinnedTrailing
        case .bottom: isOneBar ? .topBarTrailing : .bottomBar
        }
    }
}

private struct OldBar: ToolbarContent {
    let items: [BarItem]
    let more: [BarItem]
    let isSpread: Bool
    let isOneBar: Bool

    var body: some ToolbarContent {
        firstHalf
        secondHalf
        if !more.isEmpty {
            ToolbarItem(placement: .topBarTrailing) {
                Menu("More", systemImage: "ellipsis") { MoreItems(items: more) }
            }
        }
    }

    @ToolbarContentBuilder
    private var firstHalf: some ToolbarContent {
        place(0)
        place(1)
        place(2)
        place(3)
        place(4)
    }

    @ToolbarContentBuilder
    private var secondHalf: some ToolbarContent {
        place(5)
        place(6)
        place(7)
        place(8)
        place(9)
    }

    @ToolbarContentBuilder
    private func place(_ at: Int) -> some ToolbarContent {
        if isSpread, items.hasSpacer(before: at) || items.isAlone(at) {
            ToolbarItem(placement: .bottomBar) { Spacer() }
        }
        if at < items.count {
            ToolbarItem(placement: placement(items[at].place)) { BarButton(item: items[at]) }
        }
    }

    private func placement(_ place: BarItem.Place) -> ToolbarItemPlacement {
        switch place {
        case .leading: .cancellationAction
        case .confirming: .confirmationAction
        case .pinned: .topBarTrailing
        case .bottom: isOneBar ? .topBarTrailing : .bottomBar
        }
    }
}
