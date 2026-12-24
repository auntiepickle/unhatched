import SwiftUI

struct ScheduleScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model
    /// Where the day is looked at; nil is now.
    @State private var lookAt: Double?
    /// What was chosen here, until the Hatch says the same.
    @State private var wished: BedtimeList? = nil
    @State private var sending: Task<Bool, Never>? = nil

    /// The playlist for bedtime; nil when the bedtime sound begins.
    private var night: BedtimeList? {
        if let wished { return wished.id.isEmpty ? nil : wished }
        guard let reply = model.shelf?.reply, !reply.bedtime.isEmpty else { return nil }
        return BedtimeList(id: reply.bedtime, minutes: reply.minutes)
    }

    private var nightList: ShelfList? { night.flatMap { model.shelf?.list($0.id) } }

    var body: some View {
        let state = device.state
        List {
            Section {
                HatchToggle("Run this schedule every day", isOn: state.isOn(ID.schedule)) { device.runSchedule($0) }
                TimeRow(device: device, name: "Bedtime", id: ID.bedtime)
                TimeRow(device: device, name: "Wake-up time", id: ID.wakeTime)
                ZoneRow(device: device)
            }
            .asRows()
            Section { day }.asRows()
            Section {
                if state.has(ID.bedtimeLight) { LinkRow(name: "Light at bedtime", detail: state.bedtimeLight.detail, screen: .bedtimeLight) }
                if state.has(ID.wakeLight) {
                    LinkRow(name: "Light at wake-up", detail: state.wakeLight.detail, screen: .wakeLight)
                } else {
                    HatchToggle.of(device, "Soft light at wake-up", ID.morningLight)
                }
                bedtimeSound
                LevelRow.number(device, "Bedtime volume", ID.bedtimeVolume, by: 2, within: 1...100)
            } footer: {
                Points(verbatim: points, isSmall: true)
            }
            .asRows()
            if state.has(ID.storyLight) {
                Section {
                    HatchToggle.of(device, "Story light", ID.storyLight)
                    LevelRow.number(device, "How much", ID.storyLightDepth, within: 0...60)
                } footer: {
                    Text("While a story from the memory card plays, the light gently follows the voice. The light has to be on, and it never gets brighter than you set it.")
                }
                .asRows()
            }
        }
        .onAppear { model.shelf?.refresh() }
    }

    private var points: [String] {
        guard let night, let list = nightList else { return device.state.schedulePoints }
        return device.state.schedulePoints(with: list, minutes: night.minutes)
    }

    /// Slide through the day and see what the Hatch will do. Only a picture: it changes nothing.
    @ViewBuilder
    private var day: some View {
        let state = device.state
        if state.minutes(ID.bedtime) != nil, state.minutes(ID.wakeTime) != nil {
            let now = DayTime.minutes(of: device.minute)
            let minute: Int = lookAt.map { Int($0) } ?? now - now % 5
            let plan: String = self.plan(at: minute)
            VStack(alignment: .leading, spacing: 10) {
                DayPicture(minute: minute, isAsleep: state.isOn(ID.schedule) && state.isNight(at: minute), light: state.bedtimeLight)
                    .aspectRatio(390 / 250, contentMode: .fit)
                    .frame(maxWidth: 480)
                    .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
                    .frame(maxWidth: .infinity)
                    .accessibilityHidden(true)
                Text("**\(DayTime.text(minute)).** \(plan)")
                    .foregroundStyle(Color.bright)
                    .frame(maxWidth: .infinity, minHeight: 48, alignment: .topLeading)
                Slider(value: Binding(get: { Double(minute) }, set: { lookAt = $0 }), in: 0...1435, step: 5) { Text("Slide through the day") }
                    .tint(Color.bright)
                    .accessibilityValue("\(DayTime.text(minute)). \(plan)")
                if lookAt == nil { Text("Slide to look ahead. This changes nothing.").asFootnote() }
            }
            .padding(.vertical, 8)
        }
    }

    @ViewBuilder
    private var bedtimeSound: some View {
        if let sound = device.state[ID.bedtimeSound] {
            BedtimeSoundRow(sound: sound, lists: model.shelf?.lists ?? [], night: night) { chose($0) }
            if let night {
                BedtimeLengthRow(minutes: night.minutes) { setNight(BedtimeList(id: night.id, minutes: $0)) }
                if nightList?.goesOnAllNight != true || night.minutes > 0 {
                    Picker("Then", selection: Binding<String>(get: { sound.value }, set: { setSound($0) })) {
                        ForEach(sound.options, id: \.self) { Text($0).tag($0) }
                    }
                    .pickerStyle(.navigationLink)
                    .foregroundStyle(Color.bright)
                }
            }
        }
    }

    private func plan(at minute: Int) -> String {
        guard let night, let list = nightList else { return device.state.plan(at: minute) }
        return device.state.with(list, minutes: night.minutes, at: minute).plan(at: minute)
    }

    // MARK: - Changes

    /// A sound or a playlist, as its tag in the choice.
    private func chose(_ tag: String) {
        let minutes = night?.minutes ?? model.shelf?.reply?.minutes ?? BedtimeList.usual
        if let id = SoundTag.list(in: tag) {
            setNight(BedtimeList(id: id, minutes: BedtimeList.minutes(for: model.shelf?.list(id), now: minutes)))
        } else {
            if night != nil { setNight(BedtimeList(id: "", minutes: minutes)) }
            setSound(tag)
        }
    }

    private func setSound(_ sound: String) { device.choose(ID.bedtimeSound, sound) }

    /// One after the other, in the order of the taps.
    private func setNight(_ new: BedtimeList) {
        guard new != night else { return }
        let before = sending
        let mine = Task { () -> Bool in
            _ = await before?.value
            return await send(new)
        }
        wished = new
        sending = mine
        Task {
            let isSent = await mine.value
            model.shelf?.refresh()
            if isSent { try? await Task.sleep(for: .seconds(2)) }       // by then it has been read again
            if wished == new { wished = nil }
        }
    }

    private func send(_ list: BedtimeList) async -> Bool {
        guard let shelf = model.shelf else { return false }
        return await shelf.sendBedtime(list)
    }
}

/// What begins at bedtime: one of the Hatch's sounds, or a playlist of either kind.
private struct BedtimeSoundRow: View {
    let sound: Entity
    let lists: [ShelfList]
    let night: BedtimeList?
    let choose: @MainActor (String) -> Void

    private var tag: String { night.map { SoundTag.of($0.id) } ?? sound.value }

    private var isGone: Bool {
        guard let night else { return false }
        return !lists.contains { $0.id == night.id }
    }

    var body: some View {
        Picker("Bedtime sound", selection: Binding<String>(get: { tag }, set: { choose($0) })) {
            if isGone { Text("A playlist that is gone").tag(tag) }
            ForEach(lists) { list in Text(SoundTag.name(list.name, isPack: list.isPack)).tag(SoundTag.of(list.id)) }
            ForEach(sound.options, id: \.self) { Text($0).tag($0) }
        }
        .pickerStyle(.navigationLink)
        .foregroundStyle(Color.bright)
    }
}

/// How long the playlist plays before the bedtime sound takes over.
private struct BedtimeLengthRow: View {
    let minutes: Int
    let choose: @MainActor (Int) -> Void

    var body: some View {
        Picker("It plays for", selection: Binding<Int>(get: { minutes }, set: { choose($0) })) {
            ForEach(BedtimeList.lengths(with: minutes), id: \.self) { one in
                Text(BedtimeList.words(minutes: one)).tag(one)
            }
        }
        .foregroundStyle(Color.bright)
    }
}

/// The playlist that begins at bedtime, in place of the bedtime sound.
struct BedtimeList: Equatable, Sendable {
    /// "": none.
    var id: String
    /// 0: all of it.
    var minutes: Int

    static let usual = 30

    /// How long this list plays at first. One of the Hatch's own says itself how long each sound plays, so it plays whole. A
    /// pack or an online one has hours of stories.
    static func minutes(for list: ShelfList?, now: Int?) -> Int {
        guard let list else { return now ?? usual }
        if list.isOwn, !list.isPack { return 0 }
        guard let now, now > 0 else { return usual }
        return now
    }

    /// For POST /playlists. The Hatch takes missing minutes for 0, the whole playlist, so they always go along.
    var form: [(String, String)] { [("do", "bedtime"), ("id", id), ("minutes", String(minutes))] }

    /// The ones to choose from, and the one that is set, whoever has set it.
    static func lengths(with now: Int) -> [Int] {
        let usual: [Int] = [15, 30, 45, 60, 90]
        let all: [Int] = now > 0 && !usual.contains(now) ? (usual + [now]).sorted() : usual
        return all + [0]
    }

    static func words(minutes: Int) -> String { minutes == 0 ? "The whole playlist" : "\(minutes) minutes" }
}

extension ShelfList {
    /// Played whole, it is not over before wake-up time. Only the Hatch's own playlists are like that.
    var goesOnAllNight: Bool { isOwn && (end == .last || end == .again) }
}

extension HatchState {
    /// With the playlist in place of the bedtime sound, for the words about one minute of the night (`plan(at:)`).
    func with(_ list: ShelfList, minutes length: Int, at minute: Int) -> HatchState {
        guard has(ID.bedtimeSound), let bed = minutes(ID.bedtime) else { return self }
        let sound = value(ID.bedtimeSound), passed = (minute - bed + 1440) % 1440
        var words = list.name
        if length > 0, passed >= length {
            words = sound
        } else if passed >= 10, length > 0 || !list.goesOnAllNight {
            words = "\(list.name), then \(sound)"
        }
        var new = self
        _ = new.expect([ID.bedtimeSound: .value(words)])
        return new
    }

    /// As `schedulePoints`, with a playlist in place of the bedtime sound.
    func schedulePoints(with list: ShelfList, minutes length: Int) -> [String] {
        let evening = "At bedtime \(bedtimeLight.atBedtime), the clock goes dark and \(list.name) plays"
        var points: [String] = []
        if length > 0 {
            points.append(evening + " for \(length) minutes.")
            points.append(list.isOwn && !list.isPack ? "Then your sound takes over." : "The story or song that is on may finish, then your sound takes over.")
        } else if list.goesOnAllNight {
            points.append(evening + " until wake-up time.")
        } else {
            points.append(evening + ".")
            points.append("When it is over, your sound takes over.")
        }
        if list.isPack { points.append("Each night goes on after the last story.") }
        points.append("If it can't start, your sound starts instead.")
        return points + morningPoints
    }
}

/// iOS's own way to set a time. Its wheels report every stop, so the Hatch gets a time that stands for a moment.
private struct TimeRow: View {
    let device: Device
    let name: String
    let id: String
    @State private var chosen: Date?

    var body: some View {
        if let minutes = device.state.minutes(id) {
            DatePicker(name, selection: Binding(get: { chosen ?? DayTime.date(minutes) }, set: { chosen = $0 }), displayedComponents: .hourAndMinute)
                .foregroundStyle(Color.bright)
                .task(id: chosen) {
                    guard let chosen else { return }
                    try? await Task.sleep(for: .milliseconds(900))
                    if Task.isCancelled { return }
                    device.setTime(id, DayTime.minutes(of: chosen))
                    self.chosen = nil
                }
                .onDisappear {
                    if let chosen { device.setTime(id, DayTime.minutes(of: chosen)) }
                }
        }
    }
}

/// Is the Hatch's clock this phone's? Quiet when it is.
private struct ZoneRow: View {
    let device: Device

    var body: some View {
        switch device.zoneQuestion {
        case .none:
            EmptyView()
        case .never:
            ZoneNotice(device: device)
        case .other:
            NavigationLink(value: Screen.zones) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("This iPhone is in another time zone").foregroundStyle(Color.bright)
                    Text("Traveling? Leave it. Did the Hatch move? Tap to set its clock.").asFootnote()
                }
            }
        }
    }
}

struct ScheduleLightScreen: View {
    let device: Device
    let isMorning: Bool

    private var id: String { isMorning ? ID.wakeLight : ID.bedtimeLight }
    private var light: HatchScene.Light { isMorning ? device.state.wakeLight : device.state.bedtimeLight }

    var body: some View {
        let light = self.light
        List {
            Section {
                if isMorning {
                    HatchToggle.of(device, "Light at wake-up", ID.morningLight)
                } else {
                    HatchToggle("Light at bedtime", isOn: light.isOn) { isOn in keep { $0.on = isOn } }
                }
                if light.isOn {
                    LevelRow(device: device, name: "Brightness", key: id, now: Double(light.percent), range: 1...100) { percent in
                        keep { $0.brightness = percent }
                    }
                    Swatches(presets: isMorning ? LightPreset.morning : LightPreset.all, isChosen: { $0 == light.preset }, own: light.colour,
                             isOwn: light.preset == nil, pick: { preset in keep { $0.use(preset) } }, pickOwn: { colour in
                        keep { $0.use(LightPreset(name: "", colour: colour)) }
                    })
                    TwiceButton(needsAsking: device.state.isDark && light.percent > 20 && !device.isShowingLight) {
                        device.showForAMoment(light)
                    } label: { isAsking in
                        Text(isAsking ? "Tap again, it is bright" : device.isShowingLight ? "Stop showing it" : "Show it for a moment")
                    }
                }
            } footer: {
                Text(note)
            }
            .asRows()
        }
        .onDisappear { device.endShow() }
    }

    /// Always added to what is chosen by then: the brightness of plus and minus follows a moment later than a colour tapped
    /// after it.
    private func keep(_ change: (inout HatchScene.Light) -> Void) {
        var new = self.light
        if isMorning { new.on = true }          // whether it comes on is a switch of its own
        change(&new)
        device.keepLight(id, new)
    }

    private var note: String {
        if isMorning {
            return light.isOn ? "It comes up over a minute and stays on until you turn it off." : "At wake-up time the light goes off."
        }
        return light.isOn ? "It comes on at bedtime and stays on through the night." : "At bedtime the light goes off, and the room stays dark."
    }
}

/// Any time zone, for a Hatch that is not where this phone is.
struct ZoneScreen: View {
    let device: Device
    @State private var search = ""

    var body: some View {
        List {
            Section {
                Button { device.useZone() } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Set the Hatch's clock to \(DayTime.text(DayTime.minutes(of: device.minute)))").foregroundStyle(Color.bright)
                        Text("This iPhone's time zone, \(Self.name(TimeZone.current.identifier))").asFootnote()
                    }
                }
            }
            .asRows()
            Section {
                ForEach(found, id: \.self) { zone in
                    Button(Self.name(zone)) { if let zone = TimeZone(identifier: zone) { device.useZone(zone) } }
                        .foregroundStyle(Color.bright)
                }
            } header: {
                Text("Another one").textCase(nil)
            }
            .asRows()
        }
        .searchable(text: $search, prompt: "Search cities")
        .autocorrectionDisabled()
    }

    private var found: [String] {
        let words = search.trimmingCharacters(in: .whitespaces)
        return TimeZone.knownTimeZoneIdentifiers.filter { zone in
            zone.contains("/") && (words.isEmpty || Self.name(zone).localizedCaseInsensitiveContains(words))
        }
    }

    /// "America/New_York" is "New York, America".
    static func name(_ identifier: String) -> String {
        identifier.replacingOccurrences(of: "_", with: " ").split(separator: "/").reversed().joined(separator: ", ")
    }
}

/// The hills, the sky and the lamp at a time of the day. Drawn, as on the Hatch's web page (dayPicture in hatch-config.js),
/// in a space of 390 by 250.
struct DayPicture: View {
    let minute: Int
    let isAsleep: Bool
    let light: HatchScene.Light

    var body: some View {
        Canvas { context, size in
            context.scaleBy(x: size.width / 390, y: size.height / 250)
            let phase = self.phase, colours = Self.colours[phase], isDark = phase > 1
            context.fill(Path(CGRect(x: 0, y: 0, width: 390, height: 250)), with: .color(Self.hex(colours.sky)))
            if isDark {
                for (x, y, r) in Self.stars { context.fill(Self.circle(x, y, r), with: .color(.white.opacity(0.7))) }
            }
            let sun = Self.arc(Double(minute - 330) / 810), moon = Self.arc(Double((minute - 1170 + 1440) % 1440) / 720)
            if let sun { context.fill(Self.circle(sun.x, sun.y, 20), with: .color(Self.hex("ffe9a8"))) }
            if let moon { context.fill(Self.circle(moon.x, moon.y, 16), with: .color(Self.hex("f4f1ff"))) }
            context.fill(Self.farHills, with: .color(Self.hex(colours.far)))
            context.fill(Self.nearHills, with: .color(Self.hex(colours.near)))

            let isLit = isAsleep && light.isOn, glow = Color(light.colour)
            if isLit {
                let stops = Gradient(stops: [.init(color: glow.opacity(0.75), location: 0), .init(color: glow.opacity(0.45), location: 0.45),
                                             .init(color: glow.opacity(0), location: 1)])
                context.fill(Self.circle(195, 150, 145), with: .radialGradient(stops, center: CGPoint(x: 195, y: 150), startRadius: 0, endRadius: 145))
            }
            context.translateBy(x: 155, y: 86)
            context.scaleBy(x: 0.333, y: 0.333)
            context.fill(Self.foot, with: .color(Self.hex("e6e2e4")))
            context.fill(Self.shade, with: .color(Self.hex(isDark || isLit ? "c9c6d2" : "fffdfa")))
            if isLit { context.fill(Self.shade, with: .color(glow.opacity(0.8))) }
            if !isAsleep {
                context.draw(Text(verbatim: digits).font(.system(size: 34, weight: .medium, design: .monospaced)).foregroundStyle(Self.hex("7b7682")),
                             at: CGPoint(x: 120, y: 369))
            }
        }
    }

    /// Morning, day, evening, night.
    private var phase: Int {
        switch minute {
        case ..<330, 1230...: 3
        case ..<420: 0
        case ..<1020: 1
        case ..<1140: 0
        default: 2
        }
    }

    private var digits: String { DayTime.text(minute).filter { $0.isNumber || $0 == ":" } }

    private static let colours: [(sky: String, far: String, near: String)] = [
        (sky: "7fa3c9", far: "6f9682", near: "4b7a62"),
        (sky: "6fb0da", far: "74ab88", near: "488a67"),
        (sky: "46508f", far: "3f5a7a", near: "2c4460"),
        (sky: "1a2350", far: "22365a", near: "182844"),
    ]

    private static let stars: [(CGFloat, CGFloat, CGFloat)] = [(48, 46, 1.8), (96, 90, 1.4), (150, 32, 1.6), (262, 52, 1.8), (318, 98, 1.4), (352, 36, 1.8)]

    private static func hex(_ text: String) -> Color { Color(RGB(hex: text) ?? .warmWhite) }

    private static func circle(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat) -> Path {
        Path(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r))
    }

    /// The way of the sun and the moon, from 0 to 1; nil when they are down.
    private static func arc(_ part: Double) -> CGPoint? {
        guard (0...1).contains(part) else { return nil }
        let x: Double = 30 + 330 * part
        let y: Double = 190 - 130 * sin(Double.pi * part)
        return CGPoint(x: x, y: y)
    }

    private static func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }

    private static let farHills = Path { path in
        path.move(to: point(0, 178))
        path.addCurve(to: point(196, 172), control1: point(70, 142), control2: point(132, 150))
        path.addCurve(to: point(390, 162), control1: point(260, 194), control2: point(330, 200))
        path.addLine(to: point(390, 250))
        path.addLine(to: point(0, 250))
        path.closeSubpath()
    }

    private static let nearHills = Path { path in
        path.move(to: point(0, 216))
        path.addCurve(to: point(210, 206), control1: point(80, 194), control2: point(150, 200))
        path.addCurve(to: point(390, 198), control1: point(270, 212), control2: point(330, 216))
        path.addLine(to: point(390, 250))
        path.addLine(to: point(0, 250))
        path.closeSubpath()
    }

    /// The lamp's shade and base (SHADE and BASE_SHAPE on the page).
    private static let shade = Path { path in
        path.move(to: point(-1.4, 317.8))
        path.addCurve(to: point(5.3, 245.8), control1: point(1.1, 291.3), control2: point(3.8, 268.5))
        path.addLine(to: point(29, 35.3))
        path.addCurve(to: point(55, 7.2), control1: point(29.5, 22), control2: point(35, 12.2))
        path.addCurve(to: point(120, 4), control1: point(82, 4.4), control2: point(102, 4))
        path.addCurve(to: point(185, 7.2), control1: point(138, 4), control2: point(178, 6))
        path.addCurve(to: point(211, 35.3), control1: point(205, 12.2), control2: point(210.5, 22))
        path.addLine(to: point(234.7, 245.8))
        path.addCurve(to: point(241.4, 317.8), control1: point(236.2, 268.5), control2: point(238.9, 291.3))
        path.addCurve(to: point(-1.4, 317.8), control1: point(200, 343), control2: point(40, 343))
        path.closeSubpath()
    }

    private static let foot = Path { path in
        path.move(to: point(-1.4, 317.8))
        path.addLine(to: point(241.4, 317.8))
        path.addCurve(to: point(239.6, 361.4), control1: point(241.7, 336.8), control2: point(241.2, 348.2))
        path.addCurve(to: point(190, 406.9), control1: point(236.9, 386.1), control2: point(218, 401.7))
        path.addCurve(to: point(50, 406.9), control1: point(144, 413.2), control2: point(96, 413.2))
        path.addCurve(to: point(0.4, 361.4), control1: point(22, 401.7), control2: point(3.1, 386.1))
        path.addCurve(to: point(-1.4, 317.8), control1: point(-1.2, 348.2), control2: point(-1.7, 336.8))
        path.closeSubpath()
    }
}
