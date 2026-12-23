import Foundation
import Network

/// Stands between the app and the stand-in Hatch, so that a test can take the Hatch away and bring it back.
final class Relay: @unchecked Sendable {
    private let port: NWEndpoint.Port
    private let target: NWEndpoint.Port
    private let queue = DispatchQueue(label: "relay")
    private var listener: NWListener?
    private var connections: [NWConnection] = []

    init(port: UInt16, target: UInt16) {
        self.port = NWEndpoint.Port(rawValue: port)!
        self.target = NWEndpoint.Port(rawValue: target)!
    }

    func start() throws {
        let parameters = NWParameters.tcp
        parameters.allowLocalEndpointReuse = true
        let listener = try NWListener(using: parameters, on: port)
        listener.newConnectionHandler = { [weak self] connection in self?.join(connection) }
        listener.start(queue: queue)
        self.listener = listener
    }

    func stop() {
        listener?.cancel()
        listener = nil
        queue.sync {
            connections.forEach { $0.forceCancel() }
            connections = []
        }
    }

    private func join(_ app: NWConnection) {
        let hatch = NWConnection(host: "127.0.0.1", port: target, using: .tcp)
        connections += [app, hatch]
        for connection in [app, hatch] { connection.start(queue: queue) }
        pass(from: app, to: hatch)
        pass(from: hatch, to: app)
    }

    private func pass(from: NWConnection, to: NWConnection) {
        from.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            if let data, !data.isEmpty { to.send(content: data, completion: .contentProcessed { _ in }) }
            if isComplete || error != nil {
                to.send(content: nil, contentContext: .finalMessage, isComplete: true, completion: .contentProcessed { _ in })
            } else {
                self?.pass(from: from, to: to)
            }
        }
    }
}
