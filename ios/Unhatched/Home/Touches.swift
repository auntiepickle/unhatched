import SwiftUI
import UIKit
import UIKit.UIGestureRecognizerSubclass

extension View {
    /// Hears of every touch in the window, the bars' buttons too, and changes nothing about any.
    func onAnyTouch(_ touched: @escaping @MainActor () -> Void) -> some View {
        background(TouchWatch(touched: touched).allowsHitTesting(false).accessibilityHidden(true))
    }
}

private struct TouchWatch: UIViewRepresentable {
    let touched: @MainActor () -> Void

    func makeUIView(context: Context) -> WatchView { WatchView() }
    func updateUIView(_ view: WatchView, context: Context) { view.watch.touched = touched }

    final class WatchView: UIView {
        let watch = TouchRecognizer(target: nil, action: nil)

        override func didMoveToWindow() {
            super.didMoveToWindow()
            watch.view?.removeGestureRecognizer(watch)
            window?.addGestureRecognizer(watch)
        }
    }
}

/// Hears of a touch when it begins and then gives up, so that everything else gets it as always.
private final class TouchRecognizer: UIGestureRecognizer {
    var touched: @MainActor () -> Void = {}

    override init(target: Any?, action: Selector?) {
        super.init(target: target, action: action)
        cancelsTouchesInView = false
        delaysTouchesBegan = false
        delaysTouchesEnded = false
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesBegan(touches, with: event)
        touched()
        state = .failed
    }
}
