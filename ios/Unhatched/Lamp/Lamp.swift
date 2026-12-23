import MetalKit
import Observation
import SwiftUI
import UIKit

/// The lamp on the screen: one for as long as the app lives. It draws only while something about it changes.
@MainActor
@Observable
final class Lamp {
    enum Picture { case loading, ready, failed }

    private(set) var picture = Picture.loading
    /// Degrees from the front, -180 to 180, for the place where the clock can be touched.
    private(set) var angle = 0.0

    @ObservationIgnored fileprivate let view = MTKView(frame: .zero, device: nil)
    @ObservationIgnored private let artist = Artist()
    @ObservationIgnored private var renderer: LampRenderer?
    @ObservationIgnored private var motion = LampMotion()
    @ObservationIgnored private var lastFrame: CFTimeInterval = 0
    @ObservationIgnored private var clock = ClockFrame.blank
    @ObservationIgnored private var reel: [ClockFrame] = []
    @ObservationIgnored private var shownClock = LampClock()
    @ObservationIgnored private var playing: Task<Void, Never>?
    @ObservationIgnored private var hasStarted = false

    init() {
        artist.paint = { [weak self] in self?.paint() }
        view.delegate = artist
        view.colorPixelFormat = LampRenderer.format
        view.clearColor = MTLClearColor(red: 0, green: 0, blue: 0, alpha: 0)
        view.framebufferOnly = true
        view.isOpaque = false
        view.backgroundColor = .clear
        view.isUserInteractionEnabled = false
        // The picture always has the same size, and the screen fits it in: nothing to draw anew while the lamp grows.
        view.autoResizeDrawable = false
        view.drawableSize = LampRenderer.size
        view.contentMode = .scaleToFill
        view.isPaused = true
        view.enableSetNeedsDisplay = true
        (view.layer as? CAMetalLayer)?.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
    }

    private var isStill: Bool { UIAccessibility.isReduceMotionEnabled }

    /// Unpacks the pictures, once.
    func load() async {
        guard !hasStarted else { return }
        hasStarted = true
        let url = Bundle.main.url(forResource: "lamp", withExtension: "pack")
        let made = await Task.detached(priority: .userInitiated) { () -> LampRenderer? in
            guard let url, let data = try? Data(contentsOf: url), let pack = LampPack(data) else { return nil }
            return LampRenderer(pack: pack)
        }.value
        guard let made else {
            picture = .failed
            return
        }
        renderer = made
        view.device = made.device
        motion.appear(still: isStill)
        picture = .ready
        wake()
    }

    // MARK: - What it shows

    func show(_ light: LampLight, isNight: Bool) {
        let look = LampMotion.Look(light: light, isNight: isNight, before: motion.want)
        guard look != motion.want else { return }
        motion.want = look
        wake()
    }

    /// One picture stays; several play round and round, each for its own time.
    func show(_ new: LampClock) {
        guard new != shownClock else { return }
        shownClock = new
        reel = new.frames
        playing?.cancel()
        playing = nil
        guard reel.count > 1, !isStill else {
            clock = reel.first { !$0.isEmpty } ?? .blank
            wake()
            return
        }
        playing = Task { [weak self] in
            var at = 0
            while !Task.isCancelled {
                guard let time = self?.play(at) else { return }
                try? await Task.sleep(for: .milliseconds(time))
                at += 1
            }
        }
    }

    private func play(_ at: Int) -> Int? {
        guard !reel.isEmpty else { return nil }
        clock = reel[at % reel.count]
        if view.window != nil { wake() }
        return clock.milliseconds
    }

    /// Back from the background: iOS may have thrown the picture away.
    func refresh() {
        guard renderer != nil else { return }
        if view.isPaused { view.setNeedsDisplay() }
    }

    // MARK: - Turning it

    func hold() { motion.hold() }

    func drag(by degrees: Double) {
        motion.drag(by: degrees)
        wake()
    }

    func letGo(speed: Double) {
        motion.letGo(speed: speed, still: isStill)
        wake()
    }

    // MARK: - Drawing

    private func wake() {
        guard renderer != nil else { return }
        if motion.isMoving, !isStill {
            guard view.isPaused else { return }
            lastFrame = CACurrentMediaTime()
            view.enableSetNeedsDisplay = false
            view.isPaused = false
        } else if view.isPaused {
            view.setNeedsDisplay()
        }
    }

    private func paint() {
        let now = CACurrentMediaTime()
        motion.advance(milliseconds: (now - lastFrame) * 1000, still: isStill)
        lastFrame = now
        if let renderer, let pass = view.currentRenderPassDescriptor, let drawable = view.currentDrawable {
            renderer.draw(motion.show, turn: motion.turn, clock: clock, into: pass, on: drawable)
        }
        let rounded = motion.angle.rounded()
        if rounded != angle { angle = rounded }
        if !motion.isMoving || isStill, !view.isPaused {
            view.isPaused = true
            view.enableSetNeedsDisplay = true
        }
    }
}

/// MTKView's delegate has to be an object of the old kind.
@MainActor
private final class Artist: NSObject, MTKViewDelegate {
    var paint: @MainActor () -> Void = {}

    func mtkView(_ view: MTKView, drawableSizeWillChange size: CGSize) {}
    func draw(in view: MTKView) { paint() }
}

/// The whole picture, with the light on the table. It is larger than the lamp: see `LampPack.box`.
struct LampPicture: UIViewRepresentable {
    let lamp: Lamp

    func makeUIView(context: Context) -> MTKView { lamp.view }
    func updateUIView(_ view: MTKView, context: Context) {}
}
