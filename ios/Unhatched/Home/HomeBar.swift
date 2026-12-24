import SwiftUI

extension View {
    /// The bar of the home. The tools stay where they are; Full screen joins them while a panel is open. An upright iPhone
    /// has only Controls and Stop at rest: there the bar lies below the lamp, and the less the better.
    func homeBar(_ device: Device) -> some View { modifier(HomeBar(device: device)) }
}

private struct HomeBar: ViewModifier {
    let device: Device
    @Environment(AppModel.self) private var model
    @Environment(\.columnEdge) private var columnEdge
    @Environment(\.horizontalSizeClass) private var width
    @Environment(\.verticalSizeClass) private var height

    func body(content: Content) -> some View { content.bars(items, more: more) }

    private var isUprightPhone: Bool { columnEdge == nil && width == .compact && height == .regular }

    private var items: [BarItem] {
        if model.panel == nil, isUprightPhone {
            let controls = BarItem(title: "Controls", symbol: "slider.horizontal.3", isImportant: true) { model.open(model.lastPanel) }
            return [controls.needing(device), BarItem.stop(device, model)]
        }
        var items: [BarItem] = model.panel == nil ? [] : [BarItem.fullScreen(model, .leading)]
        for panel in Panel.allCases {
            let isImportant = panel == .sound || (panel == .light && model.panel == nil)
            let hasOne = model.panel != nil && !model.isUnfolded, isOn = hasOne && panel == model.panel
            items.append(BarItem(title: panel.title, symbol: panel.symbol, isImportant: isImportant, isOn: isOn, isQuiet: hasOne && !isOn,
                                 isJoined: panel != Panel.allCases.first) {
                model.open(panel)
            }.needing(device))
        }
        if TestArguments.bar == "crowded" {         // which ones stay when there is no room for all?
            for number in 1...4 { items.append(BarItem(title: "Extra \(number)", symbol: "\(number).circle") {}) }
        }
        items.append(BarItem.stop(device, model))
        return items
    }

    private var more: [BarItem] {
        let state = device.state, left = state.minutesLeft
        var items: [BarItem] = []
        if Shelf.hasScreens { items.append(link(.player, "music.note.list")) }
        if state.hasTimer { items.append(link(.timer, "timer", left > 0 ? "Off in \(left) min" : "")) }
        if state.has(ID.schedule) { items.append(link(.schedule, "calendar.badge.clock")) }
        if state.has(HatchButton.tap.entity) { items.append(link(.buttons, "hand.tap")) }
        items.append(link(.settings, "gearshape", state.hasUpdate ? "Update ready" : ""))
        return items
    }

    private func link(_ screen: Screen, _ symbol: String, _ detail: String = "") -> BarItem {
        BarItem(title: screen.title, symbol: symbol, detail: detail) { model.open(screen) }
    }
}
