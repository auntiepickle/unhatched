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

    @MainActor
    func testFirstRunByAddress() {
        launch()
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
        waitForPage()
        picture("page")

        rotate(.landscapeLeft)
        waitForPage()
        picture("page-sideways")
        rotate(.portrait)
        waitForPage()

        // It stays logged in, and does not ask again.
        app.terminate()
        app.launchArguments = []
        app.launch()
        waitForPage()
        picture("page-second-start")
    }

    /// Info.plist lets plain http through to private numbers, for the app's own requests and for the page's. "localhost"
    /// does not prove that. When only this test is red: the iPhone would not reach a Hatch by its number either, or this
    /// Mac keeps its simulators off its network.
    @MainActor
    func testByNumber() throws {
        guard let ip = ProcessInfo.processInfo.environment["HATCH_IP"], !ip.isEmpty else { throw XCTSkip("This Mac tells no number") }
        launch("-testHost", "\(ip):8080", "-testLogin", "hatch:test")
        waitForPage()
    }

    @MainActor
    func testLampAndSettings() {
        launch("-testHost", "localhost:8080", "-testLogin", "hatch:test")
        waitForPage()
        openControls()
        picture("controls")
        // A button that is pressed or not is a switch to iOS.
        let light = app.webViews.switches.matching(NSPredicate(format: "label BEGINSWITH 'Turn the light'")).firstMatch
        waitFor(light)
        let before = light.label
        light.tap()
        expect(light, "label != %@", before)
        picture("light-switched")
        sleep(1)                                    // two taps in a row count as one on the page
        light.tap()
        expect(light, "label == %@", before)
        app.webViews.buttons["Full screen"].firstMatch.tap()
        waitFor(app.webViews.buttons["Controls"].firstMatch)

        openSettings()
        waitFor(app.webViews.buttons["Back"].firstMatch)
        picture("page-settings")
        let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.6))
        edge.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.7, dy: 0.6)))
        let full = app.webViews.buttons["Full screen"].firstMatch
        waitFor(full)                               // the swipe from the edge closed the screen
        XCTAssertTrue(full.isHittable)

        openSettings()
        let row = app.webViews.buttons.matching(NSPredicate(format: "label BEGINSWITH 'App settings'")).firstMatch
        waitFor(row)
        row.tap()
        waitFor(app.buttons["Add another Hatch"])   // the page opened the app's own settings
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
        waitForPage()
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
        waitForPage()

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
        waitForPage()                               // by itself, nothing is tapped
        picture("back-again")
    }

    /// Needs a Hatch announced on the network; the workflow does that with dns-sd. Not every machine lets it through.
    @MainActor
    func testFoundOnTheNetwork() throws {
        launch("-testWebPort", "8080")
        tap(app.buttons["Find my Hatch"])
        allowLocalNetwork()
        let found = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Nursery Hatch'")).firstMatch
        guard found.waitForExistence(timeout: 30) else { throw XCTSkip("No Hatch is announced on this machine") }
        picture("found")
        found.tap()
        logIn(password: "test")
        waitForPage()
    }

    @MainActor
    func testLargestText() {
        launch("-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL")
        waitFor(app.staticTexts["Let's find your Hatch"])
        picture("first-run-largest-text")
        let find = app.buttons["Find my Hatch"]
        for _ in 0..<6 where !find.isHittable { app.swipeUp() }
        find.tap()
        waitFor(app.buttons["Type its address instead"])
        picture("looking-largest-text")
    }

    // MARK: - Steps

    @MainActor
    private func launch(_ arguments: String...) {
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = arguments + ["-testReset"]
        app.launch()
    }

    /// The quick controls stand over the lamp, or beside it when the screen is wide.
    @MainActor
    private func openControls() {
        let controls = app.webViews.buttons["Controls"].firstMatch
        if controls.exists { controls.tap() }
        waitFor(app.webViews.buttons["Full screen"].firstMatch)
        sleep(1)                                    // the sheet has come up
    }

    @MainActor
    private func openSettings() {
        openControls()
        let more = app.webViews.switches["More"].firstMatch
        if more.exists { more.tap() }
        let settings = app.webViews.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Settings'")).firstMatch
        waitFor(settings)
        settings.tap()
    }

    /// The page is there when its own button is.
    @MainActor
    private func waitForPage(file: StaticString = #filePath, line: UInt = #line) {
        waitFor(app.webViews.buttons.matching(NSPredicate(format: "label IN {'Controls', 'Full screen'}")).firstMatch, file: file, line: line)
        sleep(2)                                    // the lamp turns to the front, screens fade out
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
        element.tap()
    }

    @MainActor
    private func type(_ text: String, into field: XCUIElement) {
        field.tap()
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

    @MainActor
    private func picture(_ name: String) {
        let picture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
