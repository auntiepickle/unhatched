import Foundation

/// What the tests ask for on the command line. A release build knows none of it.
enum TestArguments {
    /// -testReset: forget every Hatch, login and what was kept for it.
    static var reset: Bool { has("-testReset") }
    /// -testHost localhost:8080: this Hatch, without the first screen.
    static var host: HatchAddress? { value(after: "-testHost").flatMap(HatchAddress.init(typed:)) }
    /// -testLogin hatch:test: together with -testHost, its login.
    static var login: Login? {
        guard let parts = value(after: "-testLogin")?.split(separator: ":", maxSplits: 1), parts.count == 2 else { return nil }
        return Login(user: String(parts[0]), password: String(parts[1]))
    }
    /// -testWebPort 8080: the web port of Hatches that are found on the network.
    static var webPort: Int? { value(after: "-testWebPort").flatMap { Int($0) } }

    /// -testOpen sound: this panel, or "settings" or "packs", as soon as the Hatch is there.
    static var open: String? { value(after: "-testOpen") }
    /// -testRest 3: a panel goes away after so many seconds without a touch.
    static var rest: Double? { value(after: "-testRest").flatMap { Double($0) } }
    /// -testBar spacers: the iPhone's spaces between the buttons also in the iPhone Duo's column; crowded: more buttons than fit.
    /// Both only until the pictures have answered section 6 of the design.
    static var bar: String? { value(after: "-testBar") }

    /// -testFront none, noscroll or nolamp: without this part of the home, to find what takes a tap away from the bars.
    static var front: String? { value(after: "-testFront") }

    private static func has(_ name: String) -> Bool { arguments.contains(name) }

    private static func value(after name: String) -> String? {
        guard let at = arguments.firstIndex(of: name), arguments.indices.contains(at + 1) else { return nil }
        return arguments[at + 1]
    }

    #if DEBUG
    private static let arguments = ProcessInfo.processInfo.arguments
    #else
    private static let arguments: [String] = []
    #endif
}
