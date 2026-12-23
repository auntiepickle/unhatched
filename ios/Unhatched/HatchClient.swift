import Foundation

enum HatchError: Error, Equatable {
    case notSetUp           // the app knows no Hatch yet
    case unreachable
    case loginNeeded        // it asks for a name and password, or refuses the ones it got
    case notAHatch          // something else answers at this address
    case refused            // it answered, but did not do it
}

/// What came back, whatever its number.
struct HatchAnswer: Equatable, Sendable {
    let code: Int
    let data: Data
}

/// Talks to one Hatch: "are you there?", and its commands, for the screens and for the Siri actions. Its stream of reports
/// is in Device/Transport.swift.
struct HatchClient: Equatable, Sendable {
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

    func send(_ method: String, _ path: String) async throws -> Data {
        let answer = try await ask(method, path)
        switch answer.code {
        case 200: return answer.data
        case 401: throw HatchError.loginNeeded
        default: throw method == "GET" ? HatchError.notAHatch : HatchError.refused
        }
    }

    /// With a form, the way the Hatch's own page sends one. The Hatch takes 2,048 bytes at most, so no form here is longer
    /// than 1,400.
    func ask(_ method: String, _ path: String, form: [(String, String)] = []) async throws -> HatchAnswer {
        var request = URLRequest(url: address.url(path))
        request.httpMethod = method
        if method == "POST" { request.httpBody = Data(Self.text(of: form).utf8) }   // with a Content-Length: the Hatch insists on one
        if !form.isEmpty {
            request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
            request.setValue("1", forHTTPHeaderField: "X-Hatch")        // a page from somewhere else cannot send this one
        }

        // A session for each request, closed right after it: the Hatch has room for only a few connections.
        let session = URLSession(configuration: Self.configuration, delegate: LoginAnswer(address: address, login: login), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        guard let (data, response) = try? await session.data(for: request) else { throw HatchError.unreachable }
        guard let code = (response as? HTTPURLResponse)?.statusCode else { throw HatchError.notAHatch }
        return HatchAnswer(code: code, data: data)
    }

    /// "do=play&id=own-1&track=White+Noise". "~" and "*" stay as they are: a playlist has up to forty of them.
    static func text(of form: [(String, String)]) -> String {
        let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~* ")
        let parts = form.map { name, value -> String in
            let safe = value.addingPercentEncoding(withAllowedCharacters: plain) ?? ""
            return name + "=" + safe.replacingOccurrences(of: " ", with: "+")
        }
        return parts.joined(separator: "&")
    }

    /// Keeps nothing: no cache, no cookies, no passwords. "Waits for connectivity" because iOS fails the very first
    /// request to the home network while its question about it is still on the screen.
    static var configuration: URLSessionConfiguration {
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

extension HatchAddress {
    /// Answers the Hatch's question for a login, Basic or Digest (newer firmware), once. A second question means that the
    /// answer was wrong: then the 401 goes to whoever has asked.
    func answer(to challenge: URLAuthenticationChallenge, with login: Login?) -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard asksForLogin(in: challenge.protectionSpace), challenge.previousFailureCount == 0, let login else {
            return (.performDefaultHandling, nil)
        }
        return (.useCredential, URLCredential(user: login.user, password: login.password, persistence: .none))
    }
}

private final class LoginAnswer: NSObject, URLSessionTaskDelegate {
    private let address: HatchAddress
    private let login: Login?

    init(address: HatchAddress, login: Login?) {
        self.address = address
        self.login = login
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    didReceive challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        address.answer(to: challenge, with: login)
    }

    /// A Hatch never sends anybody elsewhere. Whatever does is not one, and is not followed.
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? { nil }
}
