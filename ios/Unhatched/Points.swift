import Network
import Observation
import SwiftUI

/// Short points, one below the other, in place of a paragraph.
struct Points: View {
    let points: [Text]
    /// Steps, to be done in this order.
    var isNumbered = false
    /// Under a group of rows.
    var isSmall = false

    init(_ points: [LocalizedStringKey], isNumbered: Bool = false) {
        self.points = points.map { Text($0) }
        self.isNumbered = isNumbered
    }

    /// Words that the Hatch sends: shown as they come.
    init(verbatim points: [String], isNumbered: Bool = false, isSmall: Bool = false) {
        self.points = points.map { Text(verbatim: $0) }
        self.isNumbered = isNumbered
        self.isSmall = isSmall
    }

    var body: some View {
        VStack(alignment: .leading, spacing: isSmall ? 4 : 10) {
            ForEach(points.indices, id: \.self) { at in
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Text(verbatim: isNumbered ? "\(at + 1)." : "\u{2022}")
                        .foregroundStyle(Color.dim)
                        .accessibilityHidden(!isNumbered)
                    if isSmall { points[at].asFootnote() } else { points[at].asDetail() }
                }
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// Is this iPhone on a network of a house, or out on cellular? A Hatch can only be found on the first.
@MainActor
@Observable
final class HomeNetwork {
    private(set) var isAway = false
    @ObservationIgnored private let monitor = NWPathMonitor()

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            let isAway = path.status == .satisfied && !path.usesInterfaceType(.wifi) && !path.usesInterfaceType(.wiredEthernet)
            MainActor.assumeIsolated { self?.isAway = isAway }       // the monitor runs on the main queue
        }
        monitor.start(queue: .main)
    }

    deinit { monitor.cancel() }
}
