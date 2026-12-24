import SwiftUI

/// One button of iOS's bars. On the iPhone Duo the bars stand in the column beside the screen, so each needs a title and a
/// symbol, and nothing else.
struct BarItem: Identifiable {
    enum Place { case leading, confirming, pinned, bottom }

    let title: String
    let symbol: String
    var place = Place.bottom
    /// Stays longest when there is no room for all.
    var isImportant = false
    /// The open one: its symbol has the color of the app, the others are white.
    var isOn = false
    /// Another one is open: this one steps back.
    var isQuiet = false
    /// It shares a piece of glass with the one before it.
    var isJoined = false
    var isEnabled = true
    /// Beside the title in "More".
    var detail = ""
    let act: @MainActor () -> Void

    var id: String { title }

    /// For what the Hatch has to do: it waits until the Hatch answers.
    @MainActor
    func needing(_ device: Device) -> BarItem {
        var new = self
        new.isEnabled = isEnabled && device.isCurrent
        return new
    }
}

extension BarItem {
    @MainActor
    static func fullScreen(_ model: AppModel, _ place: Place) -> BarItem {
        BarItem(title: "Full screen", symbol: "arrow.up.left.and.arrow.down.right", place: place, isImportant: true) { model.toLamp() }
    }

    /// The last one of every bar. It becomes Play when nothing plays or is about to, the sound has faded out, and the last tap on
    /// Stop is over. A playlist can take half a minute to begin: Stop is there from the first moment, and between two songs.
    @MainActor
    static func stop(_ device: Device, _ model: AppModel) -> BarItem {
        let playing = device.state.nowPlaying
        if playing == nil, !device.state.isFading, !model.isStopping, model.shelf?.isBusy != true {
            return BarItem(title: "Play", symbol: "play.fill", isImportant: true) {
                device.once("play") { device.playAgain() }
            }.needing(device)
        }
        let canStop = playing.map { device.state.canStop($0) } ?? true
        return BarItem(title: "Stop", symbol: "stop.fill", isImportant: true, isEnabled: canStop && device.takesStop) { model.stopSound() }
    }
}

extension View {
    /// The only toolbar of a screen: Full screen at the top, then what the page can do, Stop last. iOS adds Back.
    func pageBar(_ device: Device, _ actions: [BarItem] = []) -> some View { modifier(PageBar(device: device, actions: actions)) }

    /// The only toolbar of an editor. No Full screen and no swipe back: both would lose the changes. `cancel` asks if something
    /// has changed, and `save` closes the editor only when it worked: both are the editor's to do.
    func editorBar(canSave: Bool = true, _ actions: [BarItem] = [], cancel: @escaping @MainActor () -> Void,
                   save: @escaping @MainActor () -> Void) -> some View {
        let ends: [BarItem] = [
            BarItem(title: "Cancel", symbol: "xmark", place: .leading, isImportant: true, act: cancel),
            BarItem(title: "Save", symbol: "checkmark", place: .confirming, isImportant: true, isEnabled: canSave, act: save),
        ]
        return navigationBarBackButtonHidden(true).bars(ends + actions)
    }

    /// The part of a screen that waits until the Hatch answers. Below `pageBar`, or Full screen would wait, too.
    func needsHatch(_ device: Device) -> some View { disabled(!device.isCurrent).opacity(device.isCurrent ? 1 : 0.5) }
}

private struct PageBar: ViewModifier {
    let device: Device
    let actions: [BarItem]
    @Environment(AppModel.self) private var model

    func body(content: Content) -> some View {
        var items: [BarItem] = [BarItem.fullScreen(model, .pinned)]
        items.append(contentsOf: actions)
        // A page that has something to play itself has the only Play: a second one beside it would start another sound.
        let last = BarItem.stop(device, model)
        if last.symbol != "play.fill" || !actions.contains(where: { $0.symbol == last.symbol }) { items.append(last) }
        return content.bars(items)
    }
}
