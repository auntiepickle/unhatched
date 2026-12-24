import XCTest
@testable import Unhatched

// Sound packs without a network: what a link offers, and what the Hatch says about them.

private let there = "https://example.org/packs/"

private enum Offered {
    static let collection = #"""
    {"unhatched_packs":1,"name":"Old Tales","packs":[
    {"id":"jacobs-english","name":"English Fairy Tales","about":"Read aloud","by":"Volunteers","licence":"Public domain","n":43,"seconds":19440,"bytes":155000000,"cover":"jacobs-english/cover.jpg","url":"jacobs-english/"},
    {"id":"Big & Bad!","name":"Elsewhere","url":"https://other.example.org/tales","cover":"http://other.example.org/cover.jpg"},
    {"id":"jacobs-english","name":"The same id twice","url":"twice/"},
    {"name":"Not a website","url":"ftp://example.org/x/"}]}
    """#
    static let pack = "unhatched-pack\t1\tSeaside Tales\tLittle Harbour\r\n01.mp3\t1000\t0000abcd\t61\tThe Boat\r\n02.mp3\t2000\t0000abce\t120\tThe Gull\r\n"
}

private struct FakeShop: PackShop {
    var files: [String: String] = [:]
    var isThere = true

    func file(_ address: URL) async throws -> Data? {
        guard isThere else { throw URLError(.cannotFindHost) }
        return files[address.absoluteString].map { Data($0.utf8) }
    }
}

private final class PackHatch: Transport, ShelfWay, @unchecked Sendable {
    private let lock = NSLock()
    private var requests: [String] = []
    private var answer = HatchAnswer(code: 404, data: Data())

    var asked: [String] { lock.withLock { requests } }
    func set(_ text: String, code: Int = 200) { lock.withLock { answer = HatchAnswer(code: code, data: Data(text.utf8)) } }
    func events() -> AsyncStream<StreamSignal> { AsyncStream { _ in } }
    func post(_ path: String) async throws {}

    func ask(_ method: String, _ path: String, form: [(String, String)]) async throws -> HatchAnswer {
        lock.withLock {
            requests.append(method == "GET" ? "GET " + path : path + " " + HatchClient.text(of: form))
            return answer
        }
    }
}

final class PackLinkTests: XCTestCase {
    private func folder(_ text: String) throws -> String { try PackLink.folder(text).absoluteString }

    private func problem(_ text: String) -> PackLink.Problem? {
        do {
            _ = try PackLink.folder(text)
            return nil
        } catch {
            return error as? PackLink.Problem
        }
    }

    func testLinks() throws {
        XCTAssertEqual(try folder(" example.org/packs "), there)
        XCTAssertEqual(try folder("https://Example.org/packs/packs.json"), there)
        XCTAssertEqual(try folder("https://example.org/packs/pack.txt?raw=1#top"), there)
        XCTAssertEqual(try folder("http://192.168.1.20:8000/packs"), "http://192.168.1.20:8000/packs/")
        XCTAssertEqual(try folder("http://shelf.local/packs"), "http://shelf.local/packs/")
        XCTAssertEqual(problem("http://example.org/packs"), .notSecure)
        XCTAssertEqual(problem("http://192.169.1.20/packs"), .notSecure)
        XCTAssertEqual(problem("ftp://example.org/packs"), .notALink)
        XCTAssertEqual(problem("https://me:secret@example.org/packs"), .notALink)
        XCTAssertEqual(problem("tales"), .notALink)
        XCTAssertEqual(problem(""), .notALink)
    }

    func testPagesOfGitHub() throws {
        XCTAssertEqual(try folder("https://github.com/somebody/tales"), "https://raw.githubusercontent.com/somebody/tales/HEAD/")
        XCTAssertEqual(try folder("github.com/somebody/tales.git"), "https://raw.githubusercontent.com/somebody/tales/HEAD/")
        XCTAssertEqual(try folder("https://github.com/somebody/tales/tree/main/old/grimm"), "https://raw.githubusercontent.com/somebody/tales/main/old/grimm/")
        XCTAssertEqual(try folder("https://github.com/somebody/tales/blob/main/packs.json"), "https://raw.githubusercontent.com/somebody/tales/main/")
        XCTAssertEqual(problem("https://github.com/somebody"), .notALink)
    }

    func testACollection() throws {
        let link = try PackLink.folder(there)
        let found = try XCTUnwrap(PackLink.collection(Data(Offered.collection.utf8), at: link))
        XCTAssertEqual(found.name, "Old Tales")
        XCTAssertEqual(found.packs.map(\.id), ["jacobs-english", "big-bad"])
        XCTAssertEqual(found.packs.map(\.place.absoluteString), [there + "jacobs-english/", "https://other.example.org/tales/"])
        XCTAssertEqual(found.packs[0].cover?.absoluteString, there + "jacobs-english/cover.jpg")
        XCTAssertNil(found.packs[1].cover, "Pictures only by https")
        XCTAssertEqual(PackWords.about(found.packs[0]), "43 stories, 5 h 24 min, 155 MB")
        XCTAssertEqual(PackWords.about(found.packs[1]), "")
        XCTAssertNil(PackLink.collection(Data(#"{"unhatched_packs":2,"packs":[]}"#.utf8), at: link))
        XCTAssertNil(PackLink.collection(Data("<html>".utf8), at: link))
    }

    func testOnePack() throws {
        let link = try PackLink.folder("https://example.org/packs/Seaside%20Tales")
        let found = try XCTUnwrap(PackLink.single(Data(Offered.pack.utf8), at: link))
        XCTAssertEqual(found.packs.count, 1)
        XCTAssertEqual(found.packs[0].id, "seaside-tales")
        XCTAssertEqual(found.packs[0].by, "Little Harbour")
        XCTAssertEqual(PackWords.about(found.packs[0]), "2 stories, 3 min, 1 MB")
        XCTAssertNil(PackLink.single(Data("unhatched-pack\t1\tEmpty\tNobody\n".utf8), at: link))
        XCTAssertNil(PackLink.single(Data("<html>".utf8), at: link))
        XCTAssertEqual(PackLink.name(for: "Ünder the Sea, and other very long tales of old"), "nder-the-sea-and-other-very-long")
    }

    func testWhatItSays() throws {
        func words(_ rest: String) throws -> String {
            let text = #"{"id":"a","name":"A","n":43,"on":12,"bytes":155000000,"# + rest + "}"
            return PackWords.state(try JSONDecoder().decode(PacksReply.Pack.self, from: Data(text.utf8)))
        }
        XCTAssertEqual(try words(#""state":"loading""#), "12 of 43 stories, loading...")
        XCTAssertEqual(try words(#""state":"waiting""#), "12 of 43 stories. Goes on in a moment.")
        XCTAssertEqual(try words(#""state":"waiting","why":"sound""#), "12 of 43 stories. Goes on when no sound plays.")
        XCTAssertEqual(try words(#""state":"ready""#), "12 of 43 stories. Stopped.")
        XCTAssertEqual(try words(#""state":"error","why":"full""#), "12 of 43 stories. Not enough room on the Hatch's card. Remove a pack, and this one goes on.")
        let next = PacksReply.Pack(id: "b", name: "b", n: 0, on: 0, state: "waiting", why: "turn")
        XCTAssertEqual(PackWords.state(next, after: "Old Tales"), "Next, after Old Tales.")
        XCTAssertEqual(PackWords.state(next), "Loads in a moment.")
        let all = PacksReply.Pack(id: "a", name: "A", n: 43, on: 43, bytes: 1_250_000_000, state: "ready")
        XCTAssertEqual(PackWords.state(all), "43 stories, 1.2 GB")
        XCTAssertTrue(all.isWhole)
        XCTAssertFalse(all.isPart)
    }
}

@MainActor
final class PacksTests: XCTestCase {
    private func make(_ hatch: PackHatch, _ shop: FakeShop = FakeShop()) -> Packs {
        let address = HatchAddress(host: "hatch.test", port: 80)
        let device = Device(client: HatchClient(address: address, login: nil), transport: hatch, kept: KeptOnPhone())
        return Packs(device: device, way: hatch, shop: shop, pause: .milliseconds(5))
    }

    func testOlderFirmware() async {
        let packs = make(PackHatch())
        await packs.refresh()
        XCTAssertNil(packs.reply)
    }

    func testAddAndRemove() async throws {
        let hatch = PackHatch(), packs = make(hatch, FakeShop(files: [there + "packs.json": Offered.collection]))
        let found = try await packs.open("example.org/packs")
        XCTAssertEqual(packs.collections, [found])
        XCTAssertEqual(packs.device.kept.packLinks, [there])

        hatch.set(#"{"packs":[{"id":"jacobs-english","name":"jacobs-english","n":0,"on":0,"state":"loading"}],"free":null,"max":8}"#)
        await packs.add(found.packs[0])
        XCTAssertEqual(hatch.asked.last, "/packs do=add&id=jacobs-english&url=https%3A%2F%2Fexample.org%2Fpacks%2Fjacobs-english%2F")
        let pack = try XCTUnwrap(packs.pack("jacobs-english"))
        XCTAssertTrue(pack.isUnderWay)
        XCTAssertEqual(packs.title(pack), "English Fairy Tales", "The Hatch does not know its name yet")
        XCTAssertNil(packs.reply?.free)
        await packs.addAgain(pack)
        XCTAssertEqual(hatch.asked.last, "/packs do=add&id=jacobs-english", "The Hatch knows where it came from")

        hatch.set(#"{"packs":[],"free":9400000000,"max":8}"#)
        await packs.remove("jacobs-english")
        XCTAssertEqual(hatch.asked.last, "/packs do=remove&id=jacobs-english")
        XCTAssertTrue(packs.packs.isEmpty)
        packs.forget(found)
        XCTAssertTrue(packs.device.kept.packLinks.isEmpty)
    }

    func testNoRoom() async throws {
        let hatch = PackHatch(), packs = make(hatch, FakeShop(files: [there + "pack.txt": Offered.pack]))
        let found = try await packs.open(there)
        hatch.set("no", code: 507)
        await packs.add(found.packs[0])
        XCTAssertEqual(packs.device.note, "There is not enough room on the Hatch's card.")
        XCTAssertTrue(packs.asking.isEmpty)
    }

    /// Said before somebody waits for it: 200 MB of the card stay free.
    func testNoRoomIsSeenBefore() async throws {
        let hatch = PackHatch(), packs = make(hatch, FakeShop(files: [there + "packs.json": Offered.collection]))
        let found = try await packs.open(there)
        XCTAssertTrue(packs.hasRoom(for: found.packs[0]), "The Hatch has not said how much is free")
        hatch.set(#"{"packs":[],"free":300000000,"max":8}"#)
        await packs.refresh()
        XCTAssertFalse(packs.hasRoom(for: found.packs[0]))
        XCTAssertTrue(packs.hasRoom(for: found.packs[1]), "Its link does not say how large it is")
        let absurd = PackOffer(id: "a", name: "A", bytes: .max, place: found.packs[0].place)
        XCTAssertFalse(packs.hasRoom(for: absurd))
    }

    func testLinksThatFail() async {
        func problem(_ shop: FakeShop) async -> PackLink.Problem? {
            do {
                _ = try await make(PackHatch(), shop).open(there)
                return nil
            } catch {
                return error as? PackLink.Problem
            }
        }
        let nothing = await problem(FakeShop()), nobody = await problem(FakeShop(isThere: false))
        XCTAssertEqual(nothing, .nothingThere)
        XCTAssertEqual(nobody, .noAnswer)
    }

    /// A pack is a playlist of the Hatch's own that nobody can change.
    func testAsAPlaylist() async throws {
        let hatch = PackHatch(), device = make(hatch).device, shelf = Shelf(device: device, way: hatch, pause: .milliseconds(5))
        hatch.set(#"{"state":"","now":"","bedtime":"","minutes":30,"lists":[],"paused":false,"own":[{"id":"pack-tales","name":"Tales","n":43,"end":"stop","pack":true}]}"#)
        shelf.refresh()
        for _ in 0..<200 where shelf.reply == nil { try await Task.sleep(for: .milliseconds(5)) }
        let list = try XCTUnwrap(shelf.list("pack-tales"))
        XCTAssertTrue(list.isPack)
        XCTAssertEqual(list.detail, "Sound pack, 43 stories")
        XCTAssertNil(shelf.own("pack-tales"))
    }
}
