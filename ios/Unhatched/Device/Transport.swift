import Foundation

/// What comes out of the Hatch's stream.
enum StreamSignal: Equatable, Sendable {
    enum End: Equatable, Sendable {
        case lost
        case loginNeeded
    }

    case opened
    case events([ServerEvent])
    case ended(End)
}

/// The way to a Hatch. The tests put their own in its place.
protocol Transport: Sendable {
    /// A new connection to the stream. It ends when nobody listens to it any more.
    func events() -> AsyncStream<StreamSignal>
    /// Returns when the Hatch has taken the command. Throws a `HatchError`.
    func post(_ path: String) async throws
}

extension HatchClient: Transport {
    func post(_ path: String) async throws { _ = try await send("POST", path) }

    func events() -> AsyncStream<StreamSignal> {
        AsyncStream { continuation in
            var request = URLRequest(url: address.url("/events"), cachePolicy: .reloadIgnoringLocalCacheData)
            request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
            request.timeoutInterval = 60            // between two pieces; `Listening` notices silence much sooner
            let configuration = Self.configuration
            configuration.timeoutIntervalForRequest = 60
            configuration.timeoutIntervalForResource = 7 * 24 * 3600
            let reader = StreamReader(address: address, login: login, continuation: continuation)
            let session = URLSession(configuration: configuration, delegate: reader, delegateQueue: nil)
            continuation.onTermination = { _ in session.invalidateAndCancel() }
            session.dataTask(with: request).resume()
        }
    }
}

/// Reads one connection to the stream. Only the data reaches the parser, and URLSession delivers it one piece after the
/// other on a queue of its own; everything else here can be called from anywhere.
private final class StreamReader: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let address: HatchAddress
    private let login: Login?
    private let continuation: AsyncStream<StreamSignal>.Continuation
    private var parser = EventParser()

    init(address: HatchAddress, login: Login?, continuation: AsyncStream<StreamSignal>.Continuation) {
        self.address = address
        self.login = login
        self.continuation = continuation
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    didReceive challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        address.answer(to: challenge, with: login)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? { nil }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask,
                    didReceive response: URLResponse) async -> URLSession.ResponseDisposition {
        switch (response as? HTTPURLResponse)?.statusCode {
        case 200:
            continuation.yield(.opened)
            return .allow
        case 401:
            end(.loginNeeded)
            return .cancel
        default:
            end(.lost)
            return .cancel
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        let events = parser.feed(data)
        if !events.isEmpty { continuation.yield(.events(events)) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) { end(.lost) }

    /// Only the first end counts: a finished stream takes nothing more.
    private func end(_ why: StreamSignal.End) {
        continuation.yield(.ended(why))
        continuation.finish()
    }
}
