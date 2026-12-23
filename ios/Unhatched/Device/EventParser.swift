import Foundation

/// One message of the Hatch's stream, "/events".
struct ServerEvent: Equatable, Sendable {
    var name: String
    var data: String
}

/// Takes the stream apart (server-sent events). The network delivers it in pieces that end anywhere, also in the middle
/// of a letter, so it collects bytes and reads a line only when the line is complete.
struct EventParser: Sendable {
    private var line: [UInt8] = []
    private var endedWithReturn = false
    private var name = ""
    private var data: [String] = []

    mutating func feed(_ bytes: Data) -> [ServerEvent] {
        var events: [ServerEvent] = []
        for byte in bytes {
            if byte == 0x0A, endedWithReturn {          // "\r\n" ends one line, not two
                endedWithReturn = false
                continue
            }
            endedWithReturn = byte == 0x0D
            guard byte == 0x0A || byte == 0x0D else {
                line.append(byte)
                continue
            }
            if let event = endLine() { events.append(event) }
        }
        return events
    }

    /// An empty line sends off what has been collected. "id" and "retry" are not needed here.
    private mutating func endLine() -> ServerEvent? {
        let text = String(decoding: line, as: UTF8.self)
        line.removeAll(keepingCapacity: true)
        guard !text.isEmpty else {
            defer {
                name = ""
                data = []
            }
            return data.isEmpty ? nil : ServerEvent(name: name.isEmpty ? "message" : name, data: data.joined(separator: "\n"))
        }
        let parts = text.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        var value = parts.count > 1 ? String(parts[1]) : ""
        if value.hasPrefix(" ") { value.removeFirst() }
        switch parts[0] {
        case "event": name = value
        case "data": data.append(value)
        default: break
        }
        return nil
    }
}
