import Foundation
import Network
import Observation

/// A Hatch that announces itself on the home network.
struct FoundHatch: Identifiable, Equatable, Sendable {
    /// Its name on the network, which is also its host name: "nursery-hatch" answers at nursery-hatch.local.
    let service: String
    let name: String
    let mac: String?
    let port: Int

    var id: String { service }

    /// The name and not the number. It stays the same when the router hands out another number.
    var address: HatchAddress { HatchAddress(host: "\(service.lowercased()).local", port: port) }

    /// nil when the announcement is not from this firmware.
    init?(service: String, text: [String: String], port: Int = 80) {
        guard text["project_name"] == "auntiepickle.unhatched" else { return nil }
        self.service = service
        self.port = port
        name = text["friendly_name"].flatMap { $0.isEmpty ? nil : $0 } ?? service
        mac = text["mac"]?.lowercased()
    }
}

/// Looks for Hatches with Bonjour for as long as somebody wants it to.
@MainActor
@Observable
final class Finder {
    private(set) var found: [FoundHatch] = []
    /// iOS asks once if the app may use the home network. True after a "Don't Allow", until it is changed in Settings.
    private(set) var isRefused = false

    @ObservationIgnored private var browser: NWBrowser?
    @ObservationIgnored private var isWanted = false

    func start() {
        isWanted = true
        guard browser == nil else { return }
        let browser = NWBrowser(for: .bonjourWithTXTRecord(type: "_esphomelib._tcp", domain: nil), using: .tcp)
        // Both handlers run on the main queue, which is the main actor's.
        browser.stateUpdateHandler = { [weak self] state in
            MainActor.assumeIsolated { self?.changed(to: state) }
        }
        browser.browseResultsChangedHandler = { [weak self] results, _ in
            MainActor.assumeIsolated { self?.show(results) }
        }
        browser.start(queue: .main)
        self.browser = browser
    }

    func stop() {
        isWanted = false
        browser?.cancel()
        browser = nil
        found = []
    }

    /// After a visit to Settings, or when iOS has closed the browser in the background.
    func restart() {
        guard isWanted else { return }
        stop()
        start()
    }

    /// Where a known Hatch is now, by its hardware address only. Two Hatches can have the same name, and the login of one
    /// must not go to the other.
    func find(_ hatch: Hatch) -> FoundHatch? { Self.match(hatch, in: found) }

    /// One whose address was typed has no hardware address yet. Then the name counts, if only one here has it.
    static func match(_ hatch: Hatch, in found: [FoundHatch]) -> FoundHatch? {
        if let mac = hatch.mac { return found.first { $0.mac == mac } }
        let same = found.filter { $0.name == hatch.name }
        return same.count == 1 ? same[0] : nil
    }

    private func changed(to state: NWBrowser.State) {
        switch state {
        case .ready:
            isRefused = false
        case .waiting(.dns(let code)):
            isRefused = code == -65570          // kDNSServiceErr_PolicyDenied
        case .failed:
            browser?.cancel()
            browser = nil
            Task {
                try? await Task.sleep(for: .seconds(1))
                if isWanted { start() }
            }
        default:
            break
        }
    }

    private func show(_ results: Set<NWBrowser.Result>) {
        var byService: [String: FoundHatch] = [:]       // one Hatch can come in over several interfaces
        for result in results {
            guard case .service(let service, _, _, _) = result.endpoint, case .bonjour(let text) = result.metadata,
                  let hatch = FoundHatch(service: service, text: text.dictionary, port: Self.port) else { continue }
            byService[service] = hatch
        }
        found = byService.values.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    /// The announcement carries the port of Home Assistant's connection, not of its web server: that one is always 80.
    private static var port: Int { TestArguments.webPort ?? 80 }
}
