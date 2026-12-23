import SwiftUI

/// What the ring and the two buttons on the Hatch do. In the words of the web page (`buttonsScreen` in
/// hatch-config.js).
struct ButtonsScreen: View {
    let device: Device

    private var state: HatchState { device.state }
    private var isRingAtNight: Bool { state.isOn(ID.ringAtNight) }

    /// What is chosen for each of them, as far as this Hatch has them.
    private var chosen: [HatchButton: String] {
        var all: [HatchButton: String] = [:]
        for button in HatchButton.allCases where state.has(button.entity) { all[button] = state.value(button.entity) }
        return all
    }

    var body: some View {
        List {
            if state.has(HatchButton.tap.entity) {
                ring
                buttons
            } else {
                fixed
            }
        }
    }

    private var ring: some View {
        Section {
            ForEach(HatchButton.ring) { ActionRow(device: device, button: $0) }
            HatchToggle.of(device, "All of these at night, too", ID.ringAtNight)
        } header: {
            Text("The ring on top").textCase(nil)
        } footer: {
            Text(ButtonWords.night(chosen, isRingAtNight: isRingAtNight))
        }
        .asRows()
    }

    private var buttons: some View {
        Section {
            ForEach(HatchButton.others) { ActionRow(device: device, button: $0) }
        } header: {
            Text("Buttons").textCase(nil)
        } footer: {
            Text(notes)
        }
        .asRows()
    }

    private var notes: String {
        let more: [String] = ButtonWords.more(for: Array(chosen.values))
        let all: [String] = more + ["The volume and brightness buttons do what is printed on them, at night too."]
        return all.joined(separator: "\n\n")
    }

    /// Older firmware: nothing to choose, so it says what they do.
    private var fixed: some View {
        Section {
            ForEach(ButtonWords.fixed) { line in
                VStack(alignment: .leading, spacing: 2) {
                    Text(line.name).foregroundStyle(Color.bright)
                    Text(line.does).asFootnote()
                }
                .accessibilityElement(children: .combine)
            }
        } footer: {
            Text("While the clock is off, the ring only turns the light on or off. That way nobody stops the sound by accident at night.")
        }
        .asRows()
    }
}

/// One of them, and what it does. Nothing when this Hatch does not have it.
private struct ActionRow: View {
    let device: Device
    let button: HatchButton

    var body: some View {
        if let choice = device.state[button.entity] {
            Picker(button.name, selection: Binding<String>(get: { choice.value }, set: { choose($0) })) {
                ForEach(choice.options, id: \.self) { action in
                    Text(ButtonWords.label(action)).tag(action)
                }
            }
            .pickerStyle(.navigationLink)
            .foregroundStyle(Color.bright)
        }
    }

    private func choose(_ action: String) { device.choose(button.entity, action) }
}

// MARK: - The rules and the words

/// What on the Hatch can be given something else to do.
enum HatchButton: String, CaseIterable, Identifiable, Sendable {
    case tap = "ring_tap"
    case doubleTap = "ring_double_tap"
    case tripleTap = "ring_triple_tap"
    case hold = "ring_hold"
    case nightLight = "nightlight_button"
    case arrows = "connect_button"

    static let ring: [HatchButton] = [.tap, .doubleTap, .tripleTap, .hold]
    static let others: [HatchButton] = [.nightLight, .arrows]

    var id: String { rawValue }
    /// Its choice, by the id the Hatch gives it.
    var entity: String { "select-\(rawValue)_action" }
    var isRing: Bool { Self.ring.contains(self) }

    var name: String {
        switch self {
        case .tap: "Tap"
        case .doubleTap: "Double tap"
        case .tripleTap: "Triple tap"
        case .hold: "Hold for a second"
        case .nightLight: "Night light"
        case .arrows: "Two arrows"
        }
    }
}

enum ButtonWords {
    struct Line: Identifiable, Sendable {
        let name: String
        let does: String
        var id: String { name }
    }

    /// The firmware's options (unhatched.yaml, BUTTON ACTIONS). One that is newer than this app stands there as it is.
    static func label(_ action: String) -> String {
        switch action {
        case "Light On/Off": "Light on or off"
        case "Night Light": "Night light on or off"
        case "Next Color": "Next color"
        case "Next Sound": "Next sound"
        case "Pause/Resume": "Pause or resume"
        case "Bedtime Sound On/Off": "Sound on or off"
        case "Start Bedtime": "Start bedtime"
        case "Wake Up": "Start wake-up"
        case "Everything Off": "All off"
        case "Clock On/Off": "Clock on or off"
        case "Toot": "A silly noise"
        default: action
        }
    }

    /// What the names above leave open.
    private static let details: [Line] = [
        Line(name: "Night Light", does: "Night light is warm white at 30%, and at 5% while the clock is off. If the light is on, it goes off."),
        Line(name: "Next Sound", does: "Next sound goes to the next of the Hatch's own sounds, or to the next song of a playlist. If nothing plays, it does nothing."),
        Line(name: "Pause/Resume", does: "After a pause, the same button goes on with the sound or the song."),
        Line(name: "Bedtime Sound On/Off", does: "Sound on or off stops whatever plays. If nothing plays, it starts your bedtime sound at your bedtime volume."),
        Line(name: "Start Bedtime", does: "Start bedtime does what the schedule does at bedtime, right away."),
        Line(name: "Wake Up", does: "Start wake-up does what the schedule does at wake-up time, right away: the sound stops and the clock comes back. It works while the clock is off, too."),
        Line(name: "Everything Off", does: "All off stops the sound and turns the light off."),
        Line(name: "Toot", does: "The silly noise needs Home Assistant, and plays only while the clock is on."),
    ]

    /// For the ones in use, each once.
    static func more(for used: [String]) -> [String] {
        details.filter { used.contains($0.name) }.map { $0.does }
    }

    /// These change or stop what is playing.
    private static let changeSound: Set<String> = ["Next Sound", "Pause/Resume", "Bedtime Sound On/Off", "Start Bedtime", "Wake Up", "Everything Off"]

    /// What a small hand can change or stop at night (`ring_works` in hatch_evening.h: while the clock is off, of the ring only
    /// a single tap works, and what turns the clock on again).
    static func reach(_ chosen: [HatchButton: String], isRingAtNight: Bool) -> [HatchButton] {
        HatchButton.allCases.filter { button in
            guard let action = chosen[button], changeSound.contains(action) else { return false }
            return isRingAtNight || button == .tap || !button.isRing || action == "Wake Up"
        }
    }

    static func night(_ chosen: [HatchButton: String], isRingAtNight: Bool) -> String {
        let first = isRingAtNight
            ? "The ring does all of this while the clock is off, too."
            : "While the clock is off, only a single tap works, and what turns the clock on again."
        let names: [String] = reach(chosen, isRingAtNight: isRingAtNight).map { $0.name }
        if names.isEmpty { return first + " That way nobody stops the sound by accident at night." }
        return first + " A small hand can change or stop the sound at night with: " + names.joined(separator: ", ") + "."
    }

    static let fixed: [Line] = [
        Line(name: "Tap the ring on top", does: "Turns the light on or off."),
        Line(name: "Tap the ring twice", does: "Skips to the next sound, if one of the Hatch's own sounds is playing."),
        Line(name: "Tap the ring three times", does: "Changes the light to the next color."),
        Line(name: "Hold the ring for a second", does: "Stops what is playing. Hold it again and the Hatch's own sound comes back."),
        Line(name: "Volume + and \u{2212}", does: "One step louder or quieter for each press."),
        Line(name: "Brightness + and \u{2212}", does: "One step brighter or dimmer for each press. + also turns the light on, \u{2212} turns it off at the end."),
        Line(name: "Night light", does: "Turns the light off if it is on. If it is off: warm white, fairly dim."),
        Line(name: "Two arrows", does: "By day, a silly noise. It needs Home Assistant."),
    ]
}
