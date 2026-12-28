import XCTest

/// The app against tests/webui/standin.py on the same Mac:
///     python3 tests/webui/standin.py --port 8080 --user hatch --password test --state rgb
final class UnhatchedUITests: XCTestCase {
    @MainActor private lazy var app = XCUIApplication()
    @MainActor private lazy var springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    private let patience: TimeInterval = 60         // a fresh simulator on a shared machine is slow

    override func setUp() {
        continueAfterFailure = false                // Xcode adds a picture of the moment by itself
    }

    // MARK: - The tests

    /// Without a Hatch: what somebody sees who only wants to know what this is.
    @MainActor
    func testDemo() {
        launch()
        waitFor(app.staticTexts["Before you start"])
        app.buttons["Got it"].tap()
        tap(app.buttons["Try the app without a Hatch"])
        waitForLamp()
        picture("demo")
        tap(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Find my Hatch'")).firstMatch)
        waitFor(app.staticTexts["Let's find your Hatch"])
    }

    @MainActor
    func testFirstRunByAddress() {
        launch()
        waitFor(app.staticTexts["Before you start"])
        picture("before-you-start")
        app.buttons["Got it"].tap()
        waitFor(app.staticTexts["Let's find your Hatch"])
        picture("first-run")
        app.buttons["Find my Hatch"].tap()
        allowLocalNetwork()
        tap(app.buttons["Type its address instead"])
        let field = app.textFields["address"]
        waitFor(field)
        picture("looking")

        type("192.168.1", into: field)
        app.buttons["Connect"].tap()
        waitFor(text("Type its name, like"))
        picture("address-mistake")

        clear(field, length: 9)
        type("localhost:8080", into: field)
        app.buttons["Connect"].tap()
        logIn(password: "test", pictured: "login")
        waitForLamp()
        picture("lamp")

        rotate(.landscapeLeft)
        waitForLamp()
        picture("lamp-sideways")
        rotate(.portrait)
        waitForLamp()

        // It stays logged in, and does not ask again.
        app.terminate()
        app.launchArguments = []
        app.launch()
        waitForLamp()
        picture("lamp-second-start")
    }

    /// Info.plist lets plain http through to private numbers. "localhost" does not prove that. When only this test is red: the iPhone would not reach a Hatch by its number either, or this
    /// Mac keeps its simulators off its network.
    @MainActor
    func testByNumber() throws {
        guard let ip = ProcessInfo.processInfo.environment["HATCH_IP"], !ip.isEmpty else { throw XCTSkip("This Mac tells no number") }
        launch("-testHost", "\(ip):8080", "-testLogin", "hatch:test")
        waitForLamp()
    }

    /// The stand-in answers as the Hatch does, so a switch that stays changed was confirmed by it.
    @MainActor
    func testLampAndLight() {
        launch("-testHost", "localhost:8080", "-testLogin", "hatch:test")
        waitForLamp()
        element("lamp").tap()                       // the lamp opens its own controls
        let light = app.switches["Light"].firstMatch
        waitFor(light)
        let before = light.value as? String ?? ""
        flip(light)
        expect(light, "value != %@", before)
        picture("light-switched")
        sleep(3)                                    // longer than an unconfirmed change would stay
        XCTAssertNotEqual(light.value as? String, before, "The Hatch has reported it")
        flip(light)
        expect(light, "value == %@", before)

        // The lamp turns, and nothing on the screen moves or grows with it.
        let lamp = element("lamp"), place = lamp.frame
        let start = lamp.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.4))
        start.press(forDuration: 0.05, thenDragTo: start.withOffset(CGVector(dx: 90, dy: 0)))
        sleep(1)
        picture("lamp-turned")
        lamp.pinch(withScale: 2, velocity: 2)
        XCTAssertEqual(lamp.frame, place)

        tap(app.buttons["Full screen"].firstMatch)
        XCTAssertTrue(light.waitForNonExistence(timeout: patience), "Full screen puts the panel away")
    }

    @MainActor
    func testScreens() {
        launch("-testHost", "localhost:8080", "-testLogin", "hatch:test")
        waitForLamp()
        for (panel, link, screen) in [("Light", "More colors and effects", "Light"), ("Sound", "All sounds", "Sounds"),
                                      ("Clock", "All faces", "Clock"), ("Scenes", "Edit scenes", "Scenes")] {
            openPanel(panel, with: link)
            sleep(1)
            picture("panel-\(panel)")
            tap(app.buttons[link].firstMatch)
            waitFor(app.navigationBars[screen])
            sleep(1)
            picture("screen-\(screen)")
            tap(app.buttons["Full screen"].firstMatch)
            waitForLamp()
        }
        launch("-testHost", "localhost:8080", "-testLogin", "hatch:test", "-testOpen", "settings")
        waitFor(app.navigationBars["Settings"])
        sleep(1)
        picture("screen-Settings")
        XCTAssertTrue(app.buttons["more-settings"].exists)
        for name in ["Schedule", "Time zone"] {
            tap(app.collectionViews.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch)
            waitFor(app.navigationBars[name])
            sleep(1)
            picture("screen-\(name)")
            goBack(from: name)
        }
        tap(app.collectionViews.buttons["App settings"])
        waitFor(app.buttons["Add another Hatch"])
    }

    /// The screens that no other test opens, for their pictures.
    @MainActor
    func testMoreScreens() {
        launch(home + ["-testOpen", "settings"])
        waitFor(app.navigationBars["Settings"])
        for name in ["Buttons", "Music", "This Hatch"] {
            tap(row(name))
            waitFor(app.navigationBars[name])
            sleep(1)
            picture("screen-\(name)")
            goBack(from: name)
        }
        tap(row("Scenes"))
        waitFor(app.navigationBars["Scenes"])
        tap(row("Night Light"))
        waitFor(app.navigationBars["Edit scene"])
        sleep(1)
        picture("scene-editor")

        launch(home + ["-testOpen", "sound"])
        tap(app.buttons["All sounds"].firstMatch)
        waitFor(app.navigationBars["Sounds"])
        tap(row("Sleep timer"))
        waitFor(app.navigationBars["Sleep timer"])
        sleep(1)
        picture("screen-Sleep timer")
        goBack(from: "Sleep timer")
        let online = app.buttons["Add an online playlist"].firstMatch
        for _ in 0..<4 where !(online.exists && online.isHittable) { app.swipeUp() }
        tap(online)
        waitFor(app.navigationBars["Online playlists"])
        sleep(2)
        picture("online-picker")
    }

    @MainActor
    func testAPanelGoesAwayByItself() throws {
        launch(home + ["-testRest", "20"])       // long enough for a slow machine to open the panel first
        waitForLamp()
        if min(app.frame.width, app.frame.height) >= 600 { throw XCTSkip("An open iPhone Duo keeps its tools beside the lamp") }
        openPanel("Sound", with: "All sounds")
        XCTAssertTrue(app.buttons["All sounds"].firstMatch.waitForNonExistence(timeout: patience), "Nobody has touched it for twenty seconds")
        waitForLamp()
        launch(home + ["-testRest", "2", "-testOpen", "settings"])
        waitFor(app.navigationBars["Settings"])
        sleep(6)
        XCTAssertTrue(app.navigationBars["Settings"].exists, "A screen stays")
    }

    @MainActor
    func testTwoTapsOnStop() {
        launch(home)
        waitForLamp()
        let play = app.buttons["Play"].firstMatch, stop = app.buttons["Stop"].firstMatch
        if play.waitForExistence(timeout: 3) { play.tap() }
        waitFor(stop)
        sleep(3)
        stop.doubleTap()
        waitFor(play)
        sleep(3)
        XCTAssertTrue(play.exists, "The second tap must not start it again")
    }

    /// The phone is turned while a list covers the home.
    @MainActor
    func testTurnedWithAScreenOpen() throws {
        launch(home + ["-testOpen", "settings"])
        waitFor(app.navigationBars["Settings"])
        rotate(.landscapeLeft)
        guard app.frame.width > app.frame.height else { throw XCTSkip("This simulator does not turn") }
        waitForLamp()
        picture("turned-with-a-screen")
        let lamp = element("lamp").frame, list = app.collectionViews.firstMatch.frame
        XCTAssertTrue(app.frame.contains(lamp), "\(lamp)")
        XCTAssertLessThanOrEqual(lamp.maxX, list.minX + 1, "The lamp is beside the list")
        tap(app.buttons["Full screen"].firstMatch)
        waitForLamp()
        picture("rest-sideways")
        openPanel("Sound", with: "All sounds")
        sleep(1)
        picture("panel-sideways")
        rotate(.portrait)
        waitForLamp()
        XCTAssertTrue(app.frame.contains(element("lamp").frame))
        picture("panel-turned-back")
    }

    @MainActor
    func testLargestTextInAPanel() {
        launch(home + ["-testOpen", "light", "-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"])
        waitFor(app.switches["Light"].firstMatch)
        sleep(1)
        picture("panel-largest-text")
        XCTAssertGreaterThanOrEqual(element("lamp").frame.height, 159)
    }

    /// The panels are glass over the lamp's light. The pictures show whether their words can be read over the brightest one.
    @MainActor
    func testGlassOverTheLamp() {
        launch(home + ["-testOpen", "light"])
        let level = app.sliders["Brightness"].firstMatch
        waitFor(level)
        level.adjust(toNormalizedSliderPosition: 1)
        sleep(2)
        picture("glass-light")
        launch(home + ["-testOpen", "sound"])
        waitFor(app.buttons["All sounds"].firstMatch)
        sleep(2)
        picture("glass-sound")
        let play = app.buttons["Play"].firstMatch, stop = app.buttons["Stop"].firstMatch
        if stop.exists { tap(stop) }                // a test before this one has left it on
        tap(play)                                   // the bars beside a panel take a tap, too
        waitFor(stop)
        tap(stop)
        waitFor(play)

        launch(home)
        waitForLamp()
        tap(play)
        let line = element("playing")               // at rest it says what plays, and leads there
        if !app.buttons["All sounds"].exists {      // the open iPhone Duo has its tools there instead
            waitFor(line)
            sleep(1)
            picture("glass-rest")
            waitFor(stop)                           // the line says before, too, what Play would start
            line.tap()
            waitFor(app.navigationBars["Player"])
        }

        launch(home + ["-testOpen", "light"])       // as it was
        waitFor(level)
        level.adjust(toNormalizedSliderPosition: 0.15)
        tap(stop)
        waitFor(play)
    }

    /// Each way to start, while the Hatch plays already. The app once measured its home without end then, and never showed it.
    @MainActor
    func testStartsWhileItPlays() {
        launch(home)
        waitForLamp()
        if app.buttons["Play"].firstMatch.exists { tap(app.buttons["Play"].firstMatch) }
        waitFor(app.buttons["Stop"].firstMatch)
        launch(home)
        waitForLamp()
        picture("starts-while-it-plays")
        launch(home + ["-testOpen", "sound"])
        waitFor(app.buttons["All sounds"].firstMatch)
        launch(home + ["-testOpen", "settings"])
        waitFor(app.navigationBars["Settings"])
        launch(home)
        waitForLamp()
        tap(app.buttons["Stop"].firstMatch)
        waitFor(app.buttons["Play"].firstMatch)
    }

    /// Section 6 of, "Try first": the bars at rest, in a panel and on a screen that was opened, with
    /// a list of where each button is. It reports what iOS does with them and demands only that they are there.
    @MainActor
    func testTheSevenButtons() {
        launch(home)
        waitForLamp()
        if app.buttons["Play"].firstMatch.exists { tap(app.buttons["Play"].firstMatch) }
        waitFor(app.buttons["Stop"].firstMatch)     // the stand-in plays now
        sleep(1)
        report("bars-1-rest")
        openPanel("Sound", with: "All sounds")
        waitFor(app.buttons["Full screen"].firstMatch)
        sleep(1)
        report("bars-2-panel")
        let missing = ["Full screen", "Light", "Sound", "Clock", "Scenes", "Stop"].filter { !app.buttons[$0].firstMatch.exists }

        launch(home + ["-testOpen", "settings"])
        waitFor(app.navigationBars["Settings"])
        sleep(1)
        report("bars-3-screen")
        let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.9))
        edge.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.8, dy: 0.9)))
        let goesBack = app.navigationBars["Settings"].waitForNonExistence(timeout: 5)
        report("bars-4-after-the-swipe")

        launch(home + ["-testOpen", "sound", "-testBar", "crowded"])
        waitForLamp()
        report("bars-5-too-many")
        launch(home + ["-testOpen", "sound", "-testBar", "spacers"])
        waitForLamp()
        report("bars-6-spacers")

        XCTAssertEqual(missing, [], "Not in the bars while a panel is open")
        XCTAssertTrue(goesBack, "The swipe from the edge goes back")
    }

    @MainActor
    func testWrongPasswordAsksAgain() {
        launch("-testHost", "localhost:8080")
        logIn(password: "wrong")
        waitFor(text("That name or password is not right"))
        picture("wrong-password")
        clear(app.secureTextFields["login-password"], length: 5)
        type("test", into: app.secureTextFields["login-password"])
        app.buttons["Log in"].firstMatch.tap()
        waitForLamp()
    }

    /// The login that was kept is wrong: it is asked for once, and a "not now" is respected.
    @MainActor
    func testKeptLoginRefused() {
        launch("-testHost", "localhost:8080", "-testLogin", "hatch:old")
        waitFor(text("no longer takes the name and password"))
        picture("login-refused")
        app.buttons["Close"].firstMatch.tap()
        waitFor(text("has a password"))
        sleep(6)
        XCTAssertFalse(app.secureTextFields["login-password"].exists, "It must not ask again by itself")
        picture("login-put-off")
    }

    @MainActor
    func testHatchGoesAwayAndComesBack() throws {
        let relay = Relay(port: 8081, target: 8080)
        try relay.start()
        defer { relay.stop() }
        launch("-testHost", "localhost:8081", "-testLogin", "hatch:test")
        waitForLamp()

        relay.stop()
        waitFor(text("Can't reach"))
        picture("cannot-reach")
        rotate(.landscapeLeft)
        picture("cannot-reach-sideways")
        rotate(.portrait)
        tap(app.buttons["App settings"])
        waitFor(app.buttons["Add another Hatch"])
        picture("app-settings")
        app.buttons["Close"].firstMatch.tap()

        try relay.start()
        waitForLamp()                               // by itself, nothing is tapped
        picture("back-again")
    }

    /// Needs a Hatch announced on the network; the workflow does that with dns-sd. Not every machine lets it through.
    @MainActor
    func testFoundOnTheNetwork() throws {
        launch("-testWebPort", "8080")
        tap(app.buttons["Got it"])
        tap(app.buttons["Find my Hatch"])
        allowLocalNetwork()
        let found = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Nursery Hatch'")).firstMatch
        guard found.waitForExistence(timeout: 30) else { throw XCTSkip("No Hatch is announced on this machine") }
        picture("found")
        found.tap()
        logIn(password: "test")
        waitForLamp()
    }

    @MainActor
    func testLargestText() {
        launch("-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL")
        let gotIt = app.buttons["Got it"]
        waitFor(gotIt)
        picture("before-you-start-largest-text")
        for _ in 0..<6 where !gotIt.isHittable { app.swipeUp() }
        gotIt.tap()
        waitFor(app.staticTexts["Let's find your Hatch"])
        picture("first-run-largest-text")
        let find = app.buttons["Find my Hatch"]
        for _ in 0..<6 where !find.isHittable { app.swipeUp() }
        find.tap()
        waitFor(app.buttons["Type its address instead"])
        picture("looking-largest-text")
    }

    /// What a parent has to know can be read again, and so can what the app does with what it knows.
    @MainActor
    func testSafetyAndPrivacy() {
        launch(home + ["-testOpen", "settings"])
        tap(app.buttons["App settings"].firstMatch)
        tap(app.buttons["Sound and your baby"].firstMatch)
        waitFor(app.navigationBars["Sound and your baby"])
        picture("safety")
        goBack(from: "Sound and your baby")
        tap(app.buttons["Privacy"].firstMatch)
        waitFor(app.navigationBars["Privacy"])
        picture("privacy")
    }

    // MARK: - Steps

    @MainActor
    private func launch(_ arguments: String...) { launch(arguments) }

    @MainActor
    private func launch(_ arguments: [String]) {
        XCUIDevice.shared.orientation = .portrait
        // The machines that run these tests are slow: a panel must not go away between two steps, unless that is the test.
        app.launchArguments = arguments + ["-testReset"] + (arguments.contains("-testRest") ? [] : ["-testRest", "600"])
        app.launch()
    }

    private let home = ["-testHost", "localhost:8080", "-testLogin", "hatch:test"]

    /// `link` is in that panel. An upright iPhone at rest has only Controls, which opens the panel that was open last.
    @MainActor
    private func openPanel(_ name: String, with link: String, file: StaticString = #filePath, line: UInt = #line) {
        let controls = app.buttons["Controls"].firstMatch
        if controls.exists { controls.tap() }
        waitFor(app.buttons[name].firstMatch, file: file, line: line)
        if !app.buttons[link].firstMatch.waitForExistence(timeout: 2) { app.buttons[name].firstMatch.tap() }
        waitFor(app.buttons[link].firstMatch, file: file, line: line)
    }

    /// A row of the list in front, by the beginning of what VoiceOver says.
    @MainActor
    private func row(_ start: String) -> XCUIElement {
        app.collectionViews.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", start)).firstMatch
    }

    @MainActor
    private func element(_ id: String) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    /// The switch itself is at the end of its row; a tap in the middle of the row does nothing.
    @MainActor
    private func flip(_ row: XCUIElement) {
        row.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.5)).tap()
    }

    @MainActor
    private func goBack(from name: String) {
        // In the Duo's side column the button is not part of the bar, and has no words. A page below has one at the same place:
        // the one in front comes last.
        let inColumn = app.buttons.matching(identifier: "BackButton").allElementsBoundByIndex.reversed()
        let back = ([app.navigationBars[name].buttons.firstMatch] + inColumn).first { $0.exists && $0.isHittable }
        if let back {
            back.tap()
        } else {
            let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.5))
            edge.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.7, dy: 0.5)))
        }
        XCTAssertTrue(app.navigationBars[name].waitForNonExistence(timeout: patience), "\(name) is still open after \(back == nil ? "the swipe" : "the tap")")
        sleep(1)
    }

    /// While something stands in front of the lamp, the app hides it from here too.
    @MainActor
    private func waitForLamp(file: StaticString = #filePath, line: UInt = #line) {
        waitFor(element("lamp"), file: file, line: line)
        sleep(2)                                    // it turns to the front, screens fade out
    }

    @MainActor
    private func logIn(password: String, pictured name: String? = nil) {
        let user = app.textFields["login-name"]
        waitFor(user)
        if let name { picture(name) }
        type("hatch", into: user)
        type(password, into: app.secureTextFields["login-password"])
        app.buttons["Log in"].firstMatch.tap()
        // iOS may offer to keep the password in its own list, on top of the app.
        for place in [app, springboard] where place.buttons["Not Now"].waitForExistence(timeout: 2) { place.buttons["Not Now"].tap() }
    }

    @MainActor
    private func text(_ part: String) -> XCUIElement {
        app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", part)).firstMatch
    }

    @MainActor
    private func tap(_ element: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        waitFor(element, file: file, line: line)
        // A button that has something for the Hatch waits until it answers, and these machines are slow.
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate(format: "isEnabled == true"), object: element)
        XCTAssertEqual(XCTWaiter().wait(for: [ready], timeout: patience), .completed, "\(element) stays disabled", file: file, line: line)
        element.tap()
    }

    @MainActor
    private func type(_ text: String, into field: XCUIElement) {
        field.tap()
        // The first keyboard of a slow machine takes its time, and typing does not wait for it.
        if !app.keyboards.firstMatch.waitForExistence(timeout: 40) { field.tap() }
        field.typeText(text)
    }

    @MainActor
    private func clear(_ field: XCUIElement, length: Int) {
        field.tap()
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: length))
    }

    @MainActor
    private func waitFor(_ element: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertTrue(element.waitForExistence(timeout: patience), "Waited \(Int(patience)) s for \(element)", file: file, line: line)
    }

    @MainActor
    private func expect(_ element: XCUIElement, _ format: String, _ value: String, file: StaticString = #filePath, line: UInt = #line) {
        let done = XCTNSPredicateExpectation(predicate: NSPredicate(format: format, value), object: element)
        XCTAssertEqual(XCTWaiter.wait(for: [done], timeout: patience), .completed, "\(element) \(format) \(value)", file: file, line: line)
    }

    /// The iPhone Duo's simulator does not turn this way.
    @MainActor
    private func rotate(_ orientation: UIDeviceOrientation) {
        XCUIDevice.shared.orientation = orientation
        sleep(2)
    }

    /// iOS asks on a phone; a simulator is not expected to.
    @MainActor
    private func allowLocalNetwork() {
        let allow = springboard.alerts.buttons["Allow"]
        if allow.waitForExistence(timeout: 3) { allow.tap() }
    }

    /// A picture, and the place of the lamp and of every button that iOS shows.
    @MainActor
    private func report(_ name: String) {
        picture(name)
        var lines = ["window \(app.frame)", "lamp \(element("lamp").exists ? "\(element("lamp").frame)" : "not there")"]
        for button in app.buttons.allElementsBoundByIndex {
            lines.append("\(button.label): \(button.frame), \(button.isHittable ? "can be tapped" : "out of reach")\(button.isSelected ? ", open" : "")")
        }
        let text = XCTAttachment(string: lines.joined(separator: "\n"))
        text.name = name + ".txt"
        text.lifetime = .keepAlways
        add(text)
    }

    @MainActor
    private func picture(_ name: String) {
        let picture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
