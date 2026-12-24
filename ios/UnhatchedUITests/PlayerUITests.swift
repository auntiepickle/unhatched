import XCTest

/// Playlists against tests/webui/standin.py, as in UnhatchedUITests. An online list plays there three seconds after the tap,
/// an own one at once.
final class PlayerUITests: XCTestCase {
    @MainActor private lazy var app = XCUIApplication()
    private let patience: TimeInterval = 60

    override func setUp() {
        continueAfterFailure = false
        // What a test before it, or on another phone, has left on the stand-in is gone: its packs, own playlists and what plays.
        let isClean = expectation(description: "The stand-in is as new")
        URLSession.shared.dataTask(with: URL(string: "http://localhost:8080/test/clean")!) { _, answer, problem in
            print("Clean stand-in: \((answer as? HTTPURLResponse)?.statusCode ?? 0) \(problem?.localizedDescription ?? "")")
            isClean.fulfill()
        }.resume()
        wait(for: [isClean], timeout: 30)
    }

    /// Looking at a playlist changes nothing; its button plays it; a tap on a song goes there; another sound ends it.
    @MainActor
    func testFromOnlineMusicToRain() {
        openSounds()
        tap(row("Quiet Piano"))
        waitFor(app.navigationBars["Playlist"])
        waitFor(row("2, Quiet Piece No. 2"))
        picture("playlist-looked-at")
        XCTAssertFalse(app.buttons["Pause"].firstMatch.exists, "Nothing has started")

        tap(app.buttons["Play playlist"].firstMatch)
        waitFor(app.buttons["1, Quiet Piece No. 1, playing"].firstMatch)
        tap(row("3, Quiet Piece No. 3"))
        waitFor(app.buttons["3, Quiet Piece No. 3, playing"].firstMatch)
        picture("playlist-plays")

        goBack(from: "Playlist")
        tap(app.buttons["Player"].firstMatch)
        waitFor(app.navigationBars["Player"])
        expectText("player-title", "Quiet Piece No. 3")
        expectText("player-line", "From Quiet Piano")
        expectText("player-place", "3 of 40, next: Quiet Piece No. 4")
        picture("player-online")
        tap(app.buttons["Pause"].firstMatch)
        expectText("player-line", "Paused")
        tap(app.buttons["Resume"].firstMatch)
        expectText("player-line", "From Quiet Piano")
        tap(app.buttons["Next"].firstMatch)
        expectText("player-title", "Quiet Piece No. 4")

        tap(app.buttons["Stop after this one"].firstMatch)        // always in sight
        expectText("player-line", "Stops after this one")
        tap(app.buttons["Stop after this one"].firstMatch)
        expectText("player-line", "From Quiet Piano")
        tap(app.buttons["All sounds"].firstMatch)
        waitFor(app.navigationBars["Sounds"])
        find("Rain")
        waitFor(app.buttons["Rain"].firstMatch)
        app.buttons["Rain"].firstMatch.tap()
        tap(app.buttons["Player"].firstMatch)
        expectText("player-title", "Rain")
        XCTAssertTrue(app.buttons["Pause"].firstMatch.waitForNonExistence(timeout: patience), "A single sound has only Stop")
        picture("player-sound")
        tap(app.buttons["Stop"].firstMatch)
    }

    @MainActor
    func testAnOwnPlaylist() {
        openSounds()
        tap(app.buttons["New playlist"].firstMatch)
        let field = app.textFields["playlist-name"]
        waitFor(field)
        let name = field.value as? String ?? ""
        XCTAssertFalse(name.isEmpty, "A free name is there already")
        tap(app.buttons["Add sounds"].firstMatch)
        find("Brahms")
        tap(app.buttons["Add Brahms"].firstMatch)
        find("Rain")
        tap(app.buttons["Add Rain"].firstMatch)
        picture("add-sounds")
        tap(app.buttons["Done"].firstMatch)
        expectText("playlist-summary", "Brahms once, then Rain until you stop it.")
        picture("editor")

        // Without dragging: the menu of a row moves it.
        tap(app.buttons["Rain, goes on"].firstMatch)
        tap(app.buttons["Move up"].firstMatch)
        XCTAssertTrue(app.buttons["Move up"].firstMatch.waitForNonExistence(timeout: patience))
        sleep(1)                                    // a tap while the menu goes away is lost
        expectText("playlist-summary", "Rain 30 min, then Brahms until you stop it.")

        // Cancel asks, and Stay stays.
        tap(app.buttons["Cancel"].firstMatch)
        tap(app.alerts.buttons["Stay"].firstMatch)
        tap(app.buttons["Save"].firstMatch)
        waitFor(app.navigationBars["Playlist"])
        expectText("player-title", name)

        waitFor(app.buttons["Play playlist"].firstMatch)
        XCTAssertFalse(app.buttons["Play"].exists, "One Play is enough")
        tap(app.buttons["Play playlist"].firstMatch)
        waitFor(app.buttons["1, Rain, playing"].firstMatch)
        expectText("player-line", "Rain, 30 min left")
        tap(app.buttons["2, Brahms"].firstMatch)
        waitFor(app.buttons["2, Brahms, playing"].firstMatch)
        picture("playlist-own")
        tap(app.buttons["Stop"].firstMatch)
        XCTAssertTrue(app.buttons["2, Brahms, playing"].firstMatch.waitForNonExistence(timeout: patience))

        reach(app.buttons["Remove playlist"].firstMatch)
        app.buttons["Remove playlist"].firstMatch.tap()
        waitFor(app.buttons["Tap again to remove it"].firstMatch)
        sleep(1)                                    // sooner it is a double tap
        app.buttons["Tap again to remove it"].firstMatch.tap()
        waitFor(app.navigationBars["Sounds"])
        XCTAssertTrue(row(name).waitForNonExistence(timeout: patience))
    }

    /// A link, a pack, its stories, and away with it.
    @MainActor
    func testASoundPack() {
        open("packs")
        waitFor(app.navigationBars["Sound packs"])
        let link = app.textFields["pack-link"].firstMatch
        reach(link)
        link.tap()
        link.typeText("http://localhost:8080/shop\n")
        reach(app.buttons["Add Seaside Tales"].firstMatch)
        picture("packs-offered")
        app.buttons["Add Seaside Tales"].firstMatch.tap()

        let pack = row("Seaside Tales, 3 stories")
        waitFor(pack)                               // it comes in by itself
        picture("packs-on-the-hatch")
        reach(pack)
        pack.tap()
        waitFor(app.navigationBars["Sound pack"])
        waitFor(app.buttons.matching(NSPredicate(format: "label BEGINSWITH '3, Fog on the Pier'")).firstMatch)
        let night = app.switches["Play it at bedtime"].firstMatch
        waitFor(night)
        night.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.5)).tap()
        waitFor(app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'The next night starts with 1. The Paper Boat.'")).firstMatch)
        picture("pack-at-bedtime")
        night.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.5)).tap()
        waitFor(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Starts every day at'")).firstMatch)
        tap(app.buttons["Play stories"].firstMatch)
        waitFor(app.buttons["1, The Paper Boat, playing"].firstMatch)
        XCTAssertFalse(app.buttons["Play"].exists, "A story is on: the button is Stop, also before its name has come")
        picture("pack-plays")
        tap(app.buttons["Stop"].firstMatch)
        goBack(from: "Sound pack")

        tap(app.buttons["Options for Seaside Tales"].firstMatch)
        tap(app.buttons["Remove"].firstMatch)
        waitFor(app.staticTexts["Its stories are deleted from the Hatch's memory card. You can add the pack again."].firstMatch)
        tap(app.buttons["Remove"].firstMatch)
        waitFor(app.buttons["Add Seaside Tales"].firstMatch)
    }

    @MainActor
    func testLargestText() {
        openSounds("-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL")
        picture("sounds-largest-text")
        let list = row("Quiet Piano")
        reach(list)
        // A row this tall can have its middle under the bar at the bottom, and a tap goes to the middle.
        if list.frame.midY > app.frame.maxY - 140 {
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.6))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.35)))
            sleep(1)
        }
        list.tap()
        waitFor(app.navigationBars["Playlist"])
        sleep(2)
        picture("playlist-largest-text")
    }

    // MARK: - Steps

    @MainActor
    private func open(_ name: String, _ more: [String] = []) {
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-testHost", "localhost:8080", "-testLogin", "hatch:test", "-testOpen", name, "-testReset", "-testRest", "600"] + more
        app.launch()
    }

    @MainActor
    private func openSounds(_ more: String...) {
        open("sound", more)
        let all = app.buttons["All sounds"].firstMatch
        waitFor(all)
        reach(all)
        all.tap()
        waitFor(app.navigationBars["Sounds"])
    }

    /// A row by the beginning of what VoiceOver says.
    @MainActor
    private func row(_ start: String) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", start + ",")).firstMatch
    }

    /// Types into the search field in front.
    @MainActor
    private func find(_ text: String) {
        let clear = app.buttons["Clear the search"].firstMatch
        if clear.exists, clear.isHittable { clear.tap() }
        let field = app.textFields.matching(identifier: "search").allElementsBoundByIndex.last { $0.isHittable } ?? app.textFields["search"].firstMatch
        waitFor(field)
        field.tap()
        // The first keyboard of a slow machine takes its time, and typing does not wait for it.
        if !app.keyboards.firstMatch.waitForExistence(timeout: 40) { field.tap() }
        field.typeText(text + "\n")
    }

    @MainActor
    private func reach(_ element: XCUIElement) {
        // A list makes its rows only when they come near.
        _ = element.waitForExistence(timeout: 5)
        for _ in 0..<12 where !(element.exists && element.isHittable) { app.swipeUp() }
        waitFor(element)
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

    @MainActor
    private func expectText(_ id: String, _ text: String, file: StaticString = #filePath, line: UInt = #line) {
        let element = app.staticTexts.matching(identifier: id).firstMatch
        waitFor(element, file: file, line: line)
        let done = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", text), object: element)
        XCTAssertEqual(XCTWaiter.wait(for: [done], timeout: patience), .completed, "\(element.label) should be \(text)", file: file, line: line)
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
    private func waitFor(_ element: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertTrue(element.waitForExistence(timeout: patience), "Waited \(Int(patience)) s for \(element)", file: file, line: line)
    }

    @MainActor
    private func picture(_ name: String) {
        let picture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
