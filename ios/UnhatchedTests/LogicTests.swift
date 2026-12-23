import XCTest
@testable import Unhatched

final class AddressTests: XCTestCase {
    func testWhatPeopleType() {
        let cases = [
            "192.168.1.20": "192.168.1.20",
            " 192.168.1.20 ": "192.168.1.20",
            "http://192.168.1.20/": "192.168.1.20",
            "http://hatch-rest-a1b2c3.local/index.html?x=1": "hatch-rest-a1b2c3.local",
            "HTTPS://Hatch-Rest-A1B2C3.local": "hatch-rest-a1b2c3.local",
            "hatch-rest-a1b2c3": "hatch-rest-a1b2c3.local",
            "10.0.0.5:8080": "10.0.0.5:8080",
            "10.0.0.5:80": "10.0.0.5",
            "localhost:8080": "localhost:8080",
        ]
        for (typed, expected) in cases { XCTAssertEqual(HatchAddress(typed: typed)?.text, expected, typed) }
    }

    func testMistakes() {
        for typed in ["", "   ", "http://", "192.168.1", "192.168.1.400", "192.168.1.20.5", "1234", "192.168..1", "10.0.0.5:0",
                      "10.0.0.5:99999", "10.0.0.5:abc", "a:b:c", "my hatch!", "user@host", "[fe80::1]", "hatch.lan", "example.com"] {
            XCTAssertNil(HatchAddress(typed: typed), typed)
        }
    }

    func testURL() {
        let address = HatchAddress(host: "nursery-hatch.local")
        XCTAssertEqual(address.url("/").absoluteString, "http://nursery-hatch.local/")
        XCTAssertEqual(HatchAddress(host: "10.0.0.5", port: 8080).url(Command.sound("White Noise").path).absoluteString,
                       "http://10.0.0.5:8080/select/Sound/set?option=White%20Noise")
        XCTAssertEqual(HatchAddress(host: "10.0.0.5", port: 8080).origin, "http://10.0.0.5:8080")
    }
}

final class SceneTests: XCTestCase {
    /// What the page sends for its own Bedtime scene, in this order (applyScene and lightPath in hatch-config.js).
    func testBedtimeIsThePagesBedtime() {
        XCTAssertEqual(HatchScene.bedtime.commands.map(\.path), [
            "/number/Volume/set?value=25",
            "/light/Light/turn_on?brightness=38&r=255&g=77&b=140&effect=None",
            "/select/Sound/set?option=White%20Noise",
            "/switch/Clock%20Display/turn_off",
        ])
    }

    /// As `captureCurrentState` stores it.
    func testTheOwnersScenes() throws {
        let kept = KeptByPage(origin: "http://a.local", items: [
            "unhatched_scenes": #"[{"volume":30,"sound":"Off","light":{"on":true,"brightness":5,"white":true,"r":255,"g":236,"b":210,"effect":"None"},"display":"Moon","clockDisplay":true,"name":"Bedtime"},{"volume":40,"sound":"Rain","light":null,"display":"Clock","clockDisplay":true,"name":"Nap"}]"#,
            "unhatched_recents": #"["Rain","Ocean"]"#,
        ])
        XCTAssertEqual(try XCTUnwrap(kept.scene(named: "Bedtime")).commands.map(\.path), [
            "/light/Light/turn_on?brightness=13&white_value=255&effect=None",
            "/select/Sound/set?option=Off",
            "/select/Display/set?option=Moon",
            "/switch/Clock%20Display/turn_on",
        ])
        XCTAssertEqual(try XCTUnwrap(kept.scene(named: "Nap")).commands.first, .volume(40))
        XCTAssertNil(kept.scene(named: "Wake Up"))
        XCTAssertEqual(kept.lastSound, "Rain")
        XCTAssertNil(KeptByPage(origin: "", items: ["unhatched_recents": "[]"]).lastSound)
        XCTAssertNil(KeptByPage(origin: "", items: ["unhatched_scenes": "broken"]).scene(named: "Bedtime"))
    }

    /// Siri can't start a playlist: the rest of the scene runs, and Siri says so.
    func testASceneWithAPlaylist() throws {
        let kept = KeptByPage(origin: "", items: [
            "unhatched_scenes": #"[{"volume":25,"list":{"id":"37i9dQZF1DX0000000000A","name":"Bedtime Stories"},"light":{"on":true,"brightness":15,"r":255,"g":77,"b":140,"effect":"None"},"clockDisplay":false,"name":"Bedtime"}]"#,
        ])
        let scene = try XCTUnwrap(kept.scene(named: "Bedtime"))
        XCTAssertEqual(scene.list?.id, "37i9dQZF1DX0000000000A")
        XCTAssertEqual(scene.commands.map(\.path), [
            "/light/Light/turn_on?brightness=38&r=255&g=77&b=140&effect=None",
            "/switch/Clock%20Display/turn_off",
        ])
    }

    func testTheHatchsOwnButtons() {
        XCTAssertEqual(Command.stop.path, "/button/Stop%20Sound/press")
        XCTAssertEqual(Command.startBedtime.path, "/button/Start%20Bedtime/press")
    }

    func testLightOff() {
        XCTAssertEqual(HatchScene(name: "Dark", light: .init(on: false)).commands, [.lightOff])
    }
}

final class FinderTests: XCTestCase {
    private let text = ["project_name": "auntiepickle.unhatched", "friendly_name": "Nursery Hatch", "mac": "A1B2C3D4E5F6"]

    func testOnlyThisFirmware() {
        XCTAssertNil(FoundHatch(service: "plug", text: ["project_name": "someone.else"]))
        XCTAssertNil(FoundHatch(service: "plug", text: [:]))
    }

    func testNameAndAddress() throws {
        let found = try XCTUnwrap(FoundHatch(service: "nursery-hatch", text: text))
        XCTAssertEqual(found.name, "Nursery Hatch")
        XCTAssertEqual(found.mac, "a1b2c3d4e5f6")
        XCTAssertEqual(found.address, HatchAddress(host: "nursery-hatch.local"))
        XCTAssertEqual(FoundHatch(service: "nursery-hatch", text: ["project_name": "auntiepickle.unhatched"])?.name, "nursery-hatch")
    }
}

final class StoreTests: XCTestCase {
    func testKeepsHatches() throws {
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "StoreTests"))
        defaults.removePersistentDomain(forName: "StoreTests")
        let store = HatchStore(defaults)
        XCTAssertNil(store.current)

        let one = Hatch(name: "One", address: HatchAddress(host: "one.local")), two = Hatch(name: "Two", address: HatchAddress(host: "10.0.0.2"), mac: "a1")
        store.hatches = [one, two]
        XCTAssertEqual(store.current, one)
        store.currentID = two.id
        XCTAssertEqual(store.current, two)

        let kept = KeptByPage(origin: "http://one.local", items: ["a": "b"])
        store.keep(kept, for: one.id)
        XCTAssertEqual(store.kept(for: one.id), kept)
        store.keep(nil, for: one.id)
        XCTAssertNil(store.kept(for: one.id))
    }

    func testKeychain() {
        let id = UUID(), login = Login(user: "hatch", password: "pass:word \u{e9}")
        XCTAssertNil(Keychain.login(for: id))
        XCTAssertTrue(Keychain.save(login, for: id))
        XCTAssertEqual(Keychain.login(for: id), login)
        Keychain.remove(for: id)
        XCTAssertNil(Keychain.login(for: id))
    }
}
