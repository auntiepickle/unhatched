import SwiftUI
import UIKit

// The colours of the Hatch's web page (T in hatch-config.js): a dark room, lit by the lamp. No red and no orange, also not for errors
// and for "forget": the app is used next to a sleeping child.
extension Color {
    static let ground = Color(uiColor: .ground)
    static let surface = Color(red: 0x22 / 255, green: 0x1f / 255, blue: 0x29 / 255)
    static let surface2 = Color(red: 0x2f / 255, green: 0x2b / 255, blue: 0x38 / 255)
    static let bright = Color(red: 0xf3 / 255, green: 0xee / 255, blue: 0xf6 / 255)
    static let dim = Color(red: 0xb9 / 255, green: 0xb1 / 255, blue: 0xc1 / 255)
    static let coral = Color(red: 0xff / 255, green: 0xc3 / 255, blue: 0xd6 / 255)
}

/// Every movement of the app: one curve that ends softly and never swings past its end, and three lengths. The lamp's own
/// fading and turning is in LampMotion.
extension Animation {
    /// An answer to a finger: a note, a row that moves.
    static let answer = Animation.easeOut(duration: 0.2)
    /// Another panel or screen.
    static let change = Animation.easeOut(duration: 0.25)
    /// The lamp and its light: slower, as light is in a dark room.
    static let light = Animation.easeOut(duration: 0.4)
}

extension UIColor {
    /// #16141b, also on the launch screen.
    static let ground = UIColor(named: "Ground") ?? .black
}

/// The app's button: bright glass for the one thing to do, clear glass for the others.
struct WideButton: ButtonStyle {
    var isQuiet = false
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .multilineTextAlignment(.center)
            .foregroundStyle(isQuiet ? Color.bright : Color.ground)
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity, minHeight: 52)
            .glassButton(tint: isQuiet ? nil : Color.bright, in: RoundedRectangle(cornerRadius: 26, style: .continuous))
            .opacity(isEnabled ? 1 : 0.45)
    }
}

/// The lamp and something to read or do. In a wide window they stand side by side and leave the very middle free: that
/// is where the open iPhone Duo folds. The middle is the window's, whichever side the bars stand on.
struct LampScreen<Content: View>: View {
    var isLit = true
    @ViewBuilder let content: Content
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var whole = CGSize.zero              // the window without its bars, also while the keyboard is up

    private let halfGap: CGFloat = 32

    var body: some View {
        GeometryReader { window in
            let height = window.size.height
            let insets = window.safeAreaInsets
            let middle = (window.size.width + insets.leading + insets.trailing) / 2
            // The keyboard makes the window low, not wide: it must not turn the open Duo's upright screen around. And the
            // content is the same view in both, so that turning the phone does not lose what was typed.
            let isWide = window.size.width > (whole == .zero ? height : whole.height) && middle > 280
            HStack(spacing: 0) {
                if isWide {
                    lamp.frame(width: max(0, middle - halfGap - insets.leading), height: min(height * 0.8, 320))
                    Color.clear.frame(width: halfGap * 2, height: 1)
                }
                column(height: height, withLamp: !isWide && !typeSize.isAccessibilitySize)
                    .frame(width: isWide ? max(0, middle - halfGap - insets.trailing) : window.size.width)
            }
            .frame(height: height)
        }
        .background {
            GeometryReader { window in
                Color.clear.onChange(of: window.size, initial: true) { _, size in whole = size }
            }
            .ignoresSafeArea(.keyboard)
        }
        .foregroundStyle(Color.bright)
        .background(Color.ground.ignoresSafeArea())
    }

    private func column(height: CGFloat, withLamp: Bool) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if withLamp {
                    lamp.frame(height: min(height * 0.34, 260)).frame(maxWidth: .infinity)
                }
                content
            }
            .frame(maxWidth: 440)
            .padding(.horizontal, 24)
            .padding(.vertical, 20)
            .frame(maxWidth: .infinity, minHeight: height)
        }
        .scrollBounceBehavior(.basedOnSize)
    }

    private var lamp: some View {
        Image(decorative: isLit ? "LampOn" : "LampOff").resizable().scaledToFit()
    }
}

extension Text {
    /// The one line that says what a screen is about.
    func asTitle() -> some View {
        font(.title.weight(.semibold)).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
    }

    func asDetail() -> some View {
        font(.body).foregroundStyle(Color.dim).fixedSize(horizontal: false, vertical: true)
    }
}
