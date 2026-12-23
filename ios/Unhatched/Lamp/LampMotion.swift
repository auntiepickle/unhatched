import Foundation

/// How the lamp fades and turns, with no view and no clock of its own. The numbers are the web page's (turningLamp in
/// hatch-config.js).
struct LampMotion: Equatable, Sendable {
    /// What is drawn.
    struct Look: Equatable, Sendable {
        var lit = 0.0               // 1 on, 0 off, between them while it fades
        var level = 0.0
        /// How much of the studio light is left: a dim lamp stands in a dark room, so its own white goes down with it.
        var room = 0.84
        var colour = RGB(r: 255, g: 255, b: 255)

        init() {}

        init(light: LampLight, isNight: Bool, before: Look) {
            self = before
            lit = light.isOn ? 1 : 0
            if light.isOn { level = light.level }
            // With the light off it is seen by day; in a dark room the screen must not be the brightest thing there.
            room = light.isOn ? 0.28 + 0.6 * light.level : isNight ? 0.3 : 0.84
            colour = light.colour
        }
    }

    var want = Look()
    private(set) var show = Look()
    /// Degrees; 0 is the clock in front.
    private(set) var turn = 0.0
    private(set) var spin = 0.0             // degrees for each millisecond, after a finger has let go
    private(set) var glide: Double?         // where it turns to by itself

    var isMoving: Bool { spin != 0 || glide != nil || show != want }

    /// Degrees from the front, -180 to 180.
    var angle: Double { remainder(turn, 360) }

    /// The first picture. It comes round to the front once: that says it can be turned.
    mutating func appear(still: Bool) {
        show = want
        turn = still ? 0 : -75
        glide = still ? nil : 0
    }

    mutating func hold() {
        spin = 0
        glide = nil
    }

    mutating func drag(by degrees: Double) { turn += degrees }

    /// `speed` is the finger's, in degrees for each millisecond; 0 when it had stopped before it left.
    mutating func letGo(speed: Double, still: Bool) {
        // A slow end still settles on the front when it is near.
        spin = still ? 0 : speed == 0 ? 0.0001 : min(1.5, max(-1.5, speed))
    }

    /// `still`: Reduce Motion is on.
    mutating func advance(milliseconds: Double, still: Bool) {
        let time = min(50, max(0, milliseconds))
        if still {
            show = want
        } else {
            let part = 1 - exp(-time / 130)
            func toward(_ now: Double, _ goal: Double, near: Double) -> Double {
                abs(goal - now) < near ? goal : now + (goal - now) * part
            }
            show.lit = toward(show.lit, want.lit, near: 0.002)
            show.level = toward(show.level, want.level, near: 0.002)
            show.room = toward(show.room, want.room, near: 0.002)
            show.colour.r = toward(show.colour.r, want.colour.r, near: 0.5)
            show.colour.g = toward(show.colour.g, want.colour.g, near: 0.5)
            show.colour.b = toward(show.colour.b, want.colour.b, near: 0.5)
        }
        if spin != 0 {
            turn += spin * time
            spin *= exp(-time / 330)
            if abs(spin) < 0.015 {
                spin = 0
                let front = (turn / 360).rounded() * 360
                if abs(turn - front) < 25 { glide = front }
            }
        } else if let goal = glide {
            turn += (goal - turn) * (1 - exp(-time / 190))
            if abs(goal - turn) < 0.1 {
                turn = goal.truncatingRemainder(dividingBy: 360)
                glide = nil
            }
        }
    }
}
