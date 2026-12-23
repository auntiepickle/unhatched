import Foundation

enum HatchError: Error, Equatable {
    case notSetUp           // the app knows no Hatch yet
    case unreachable
    case loginNeeded        // it asks for a name and password, or refuses the ones it got
    case notAHatch          // something else answers at this address
    case refused            // it answered, but did not do it
}

/// Talks to one Hatch from the app itself: "are you there?", and the commands of the Siri actions.
struct HatchClient: Sendable {
    let address: HatchAddress
    let login: Login?

    /// Returns when the Hatch answers and takes the login. Every firmware so far serves ESPHome's page frame at "/".
    func check() async throws {
        let page = try await send("GET", "/")
        guard String(decoding: page, as: UTF8.self).contains("esp-app") else { throw HatchError.notAHatch }
    }

    /// One after the other; the first one that does not arrive ends it.
    func run(_ commands: [Command]) async throws {
        for command in commands { _ = try await send("POST", command.path) }
    }

    private func send(_ method: String, _ path: String) async throws -> Data {
        var request = URLRequest(url: address.url(path))
        request.httpMethod = method
        if method == "POST" { request.httpBody = Data() }       // with a Content-Length: the Hatch insists on one

        // A session for each request, closed right after it: the Hatch has room for only a few connections.
        let session = URLSession(configuration: Self.configuration, delegate: LoginAnswer(address: address, login: login), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        guard let (data, response) = try? await session.data(for: request) else { throw HatchError.unreachable }
        switch (response as? HTTPURLResponse)?.statusCode {
        case 200: return data
        case 401: throw HatchError.loginNeeded
        default: throw method == "GET" ? HatchError.notAHatch : HatchError.refused
        }
    }

    /// Keeps nothing: no cache, no cookies, no passwords. "Waits for connectivity" because iOS fails the very first
    /// request to the home network while its question about it is still on the screen.
    private static var configuration: URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.urlCredentialStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.waitsForConnectivity = true
        configuration.timeoutIntervalForRequest = 5
        configuration.timeoutIntervalForResource = 7
        return configuration
    }
}

/// Answers the Hatch's question for a login, Basic or Digest, once. A second question means that the answer was wrong:
/// then the 401 goes to the caller.
private final class LoginAnswer: NSObject, URLSessionTaskDelegate {
    private let address: HatchAddress
    private let login: Login?

    init(address: HatchAddress, login: Login?) {
        self.address = address
        self.login = login
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    didReceive challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard address.asksForLogin(in: challenge.protectionSpace), challenge.previousFailureCount == 0, let login else {
            return (.performDefaultHandling, nil)
        }
        return (.useCredential, URLCredential(user: login.user, password: login.password, persistence: .none))
    }

    /// A Hatch never sends anybody elsewhere. Whatever does is not one, and is not followed.
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? { nil }
}
