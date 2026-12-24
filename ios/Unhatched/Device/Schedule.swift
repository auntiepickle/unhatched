import Foundation

// The schedule in words, as the web page says it.

extension HatchScene.Light {
    var preset: LightPreset? { LightPreset.morning.first { $0.matches(colour, isWhite: isWhite) } }

    /// "Bedtime Pink, 15%"
    var detail: String { isOn ? "\(preset?.name ?? "Your own"), \(percent)%" : "No light" }

    /// "dim pink"; nil for a colour without a name.
    fileprivate var shade: String? {
        guard let preset else { return nil }
        let softly = percent <= 20 ? "dim " : percent <= 40 ? "soft " : ""
        return softly + (preset.isWhite ? "white" : preset.name.replacingOccurrences(of: "Bedtime ", with: "").lowercased())
    }

    var atBedtime: String {
        guard isOn else { return "the light goes off" }
        return shade.map { "the light turns \($0)" } ?? "the light turns the color you chose"
    }

    var atWakeTime: String {
        guard isOn else { return "the light goes off" }
        return shade.map { "a \($0) light comes up" } ?? "a light in the color you chose comes up"
    }
}

extension HatchState {
    /// What the Hatch will do at this minute of the day by itself.
    func plan(at minute: Int) -> String {
        guard let bed = minutes(ID.bedtime), let up = minutes(ID.wakeTime) else { return "" }
        guard isOn(ID.schedule) else { return "The schedule is off: nothing starts or stops by itself." }
        let dusk = bedtimeLight, dawn = wakeLight, sound = value(ID.bedtimeSound, or: "the sound")
        if minute >= bed, minute < bed + 10 {
            let volume = number(ID.bedtimeVolume).map { " at \(Int($0.rounded()))%" } ?? ""
            return "Bedtime: \(dusk.atBedtime), the clock goes dark and \(sound) starts\(volume)."
        }
        if minute >= up, minute < up + 10 {
            return dawn.isOn
                ? "Good morning: the sound goes off, \(dawn.atWakeTime) and the clock comes back."
                : "Good morning: the sound and the light go off and the clock comes back."
        }
        guard isNight(at: minute) else { return "Nothing happens by itself until \(DayTime.text(bed))." }
        var light = "No light, only"
        if dusk.isOn {
            light = dusk.shade.map { "\($0.asSentence) light and" } ?? "Light in your color and"
        }
        return "\(light) \(sound) until \(DayTime.text(up)), unless you change something."
    }

    /// What happens in the evening and in the morning, point by point.
    var schedulePoints: [String] { ["At bedtime \(bedtimeLight.atBedtime), the clock goes dark and your sound starts."] + morningPoints }

    /// Also when a playlist takes the place of the bedtime sound.
    var morningPoints: [String] {
        let morning = wakeLight.isOn
            ? "At wake-up time the sound goes off, \(wakeLight.atWakeTime) over a minute and the clock comes back. The light stays on until you turn it off."
            : "At wake-up time the light and the sound go off and the clock comes back."
        return [morning] + (has(ID.bedtimeVolume) ? [] : ["It plays at the volume the Hatch is set to then."])
    }

    /// It runs only at its exact minute, so a bedtime that has passed starts tomorrow. nil: there is nothing to say.
    func scheduleNote(at minute: Int, turnedOn: Bool) -> String? {
        guard let bed = minutes(ID.bedtime), let up = minutes(ID.wakeTime) else { return nil }
        let isOn = turnedOn ? "The schedule is on now, also for wake-up at \(DayTime.text(up)). " : ""
        if bed > up, minute < up {
            return isOn + "The next bedtime is at \(DayTime.text(bed)). For the rest of this night, tap Bedtime under Scenes."
        }
        if minute >= bed, bed > up || minute < up {
            return isOn + "It's past \(DayTime.text(bed)), so this starts tomorrow. For tonight, tap Bedtime under Scenes."
        }
        return turnedOn ? "The schedule is on now: \(DayTime.text(bed)) to \(DayTime.text(up)), every day." : nil
    }
}
