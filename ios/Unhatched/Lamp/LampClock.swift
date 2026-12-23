import Foundation

/// What the clock on the lamp shows. As long as it stays equal, a moving picture goes on where it is.
struct LampClock: Equatable, Sendable {
    enum Face: Equatable, Sendable {
        case off
        case time(minute: Int)      // of the day
        case unknown                // on, but the app does not know the time that it shows
        case picture(name: String, text: String, stepMilliseconds: Int, art: String, look: String, isSounding: Bool)
    }

    var face = Face.off

    /// One picture that stays, or several that play round and round.
    var frames: [ClockFrame] {
        switch face {
        case .off: []
        case .time(let minute): [ClockFace.time(minute)]
        case .unknown: [ClockFrame(isUnknown: true)]
        case .picture(let name, let text, let step, let art, let look, let isSounding):
            ClockFace.frames(name, text: text, stepMilliseconds: step, art: art, look: look, isSounding: isSounding)
        }
    }

    /// For VoiceOver.
    var words: String {
        switch face {
        case .off: "Clock, off"
        case .time(let minute): "Clock, \(DayTime.text(minute))"
        case .unknown: "Clock"
        case .picture(let name, _, _, _, _, _): "Clock, \(FaceGroup.label(name))"
        }
    }
}

extension HatchState {
    /// `knowsTime`: the Hatch has this phone's time zone. While it has another one, its clock shows another time.
    func lampClock(at minute: Int, knowsTime: Bool) -> LampClock {
        guard isOn(ID.clock) else { return LampClock(face: .off) }
        let name = value(ID.face, or: "Clock")
        if name == "Clock" { return LampClock(face: knowsTime ? .time(minute: minute) : .unknown) }
        return LampClock(face: .picture(name: name, text: value(ID.faceText), stepMilliseconds: Int(number(ID.tickerSpeed) ?? 350),
                                        art: value(ID.faceArt), look: value(ID.expression), isSounding: nowPlaying != nil))
    }
}
