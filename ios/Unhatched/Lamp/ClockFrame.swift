import CoreGraphics
import Foundation

/// One picture on the clock's four digits: a byte of segments for each (1 = a ... 64 = g).
struct ClockFrame: Equatable, Sendable {
    var digits: [UInt8] = [0, 0, 0, 0]
    var hasColon = false
    /// Three dots instead of a time: the app does not know what the Hatch's clock shows.
    var isUnknown = false
    var milliseconds = 0

    static let blank = ClockFrame()

    var isEmpty: Bool { !isUnknown && !hasColon && digits.allSatisfy { $0 == 0 } }
}

/// What the clock shows, as the web page draws it (ART and faceFrames in hatch-config.js, display_art.h in the firmware).
enum ClockFace {
    /// " 742", with the colon.
    static func time(_ minuteOfDay: Int) -> ClockFrame {
        let hour = minuteOfDay / 60 % 12, minute = minuteOfDay % 60
        return word((hour == 0 ? "12" : hour < 10 ? " \(hour)" : "\(hour)") + (minute < 10 ? "0\(minute)" : "\(minute)"), hasColon: true)
    }

    static func frames(_ face: String, text: String, stepMilliseconds: Int, art: String, look: String, isSounding: Bool) -> [ClockFrame] {
        switch face {
        case "Ticker":
            let letters = Array("    " + text)
            return letters.indices.map { at -> ClockFrame in
                var frame = word(String((0..<4).map { letters[(at + $0) % letters.count] }))
                frame.milliseconds = max(60, stepMilliseconds)
                return frame
            }
        case "Text":
            return [word(String(repeating: " ", count: (4 - min(4, text.count)) / 2) + text)]
        case "Custom":
            return read(art)
        case "Talk":
            return talk(look, isSounding: isSounding)
        default:
            return read(pictures[face] ?? "")
        }
    }

    /// The app can't hear the voice: while something plays the mouth just moves, else it stays shut. The eyes blink.
    private static func talk(_ look: String, isSounding: Bool) -> [ClockFrame] {
        switch look {
        case "Surprised": return read("3F390F3F/60")
        case "Happy": return read("23180C23/60")
        case "Wink": return read("40180C23/60")
        default: break
        }
        let mouth: [Character: String] = ["c": "0808", "h": "584C", "w": "390F"]
        let moves = isSounding ? "chwhcchwwhcwhchhwcchwhwc" : "c"
        let spoken = moves.map { "63\(mouth[$0] ?? "0808")63/\(isSounding ? 130 : 3800)" }
        return read(spoken.joined(separator: ";") + ";40080840/160")
    }

    /// The Hatch's own way to write a moving picture: digits in hex, ":" for the colon, "/" and milliseconds.
    static func read(_ art: String) -> [ClockFrame] {
        var frames: [ClockFrame] = []
        for part in (art.hasPrefix("!") ? String(art.dropFirst()) : art).split(separator: ";") {
            let sides = part.split(separator: "/", maxSplits: 1).map(String.init)
            guard sides.count == 2, let time = Int(sides[1].prefix { $0.isNumber }) else { continue }
            let hasColon = sides[0].hasSuffix(":")
            guard sides[0].count == (hasColon ? 9 : 8), let all = UInt32(sides[0].prefix(8), radix: 16) else { continue }
            let digits = [24, 16, 8, 0].map { UInt8(truncatingIfNeeded: all >> $0) & 127 }
            frames.append(ClockFrame(digits: digits, hasColon: hasColon, milliseconds: min(5000, max(60, time))))
        }
        return Array(frames.prefix(40))
    }

    static func word(_ text: String, hasColon: Bool = false) -> ClockFrame {
        var digits = text.prefix(4).map(segments)
        while digits.count < 4 { digits.append(0) }
        return ClockFrame(digits: digits, hasColon: hasColon)
    }

    private static func segments(_ letter: Character) -> UInt8 {
        guard let code = letter.asciiValue, code >= 32, code < 128 else { return 0 }
        let at = Int(code - 32) * 2, text = Array(letters)
        return (UInt8(String(text[at..<(at + 2)]), radix: 16) ?? 0) & 127
    }

    /// The firmware's letters for seven segments, from the space on, two hex digits for each.
    private static let letters = "0086227e6dd24620290b2170104080523f065b4f666d7d077f6f090d614843d35f777c395e79713d76301e753815373f736b336d783e3e2a766e5b39640f2308025f7c585e7b716f74100c753014545c7367506d781c1c14766e5b4630700100"

    private static let pictures: [String: String] = [
        "Zzz": "005B0000/600;005B5B00/600;005B5B5B/900;00435B5B/300;0001435B/300;00000143/300;00000001/300;00000000/900",
        "Twinkle": "02000040/260;02040000/260;00042000/260;02002000/260;02000004/260;00002004:/260;00012000:/260;00010004/260;00000804/260;00010800/260;10010000/260;10000800/260;00000840:/260;10000040/260;10040000/260;00040040/260",
        "Moon": "00000000/900;00000600/700;02000F00/700;00090F00/700;00390F20:/1800;00390900/700;00390010/700;00300000/700",
        "Sunrise": "08080808/1000;08584C08/700;08390F08/700;48390F48:/450;0A390F28:/450;48390F48:/450;0A390F28:/450;48390F48:/450;08390F08/900;08584C08/700;08080808/1000",
        "Rain": "000A0000/140;00040100/140;00084020/140;01000810/140;40000008/140;08000200/140;20000400/140;10200800/140;08100002/140;00080204/140;02000408/140;04002800/140;09001000/140;40000801/140;08020040/140;00040008/140",
        "Waves": "03440C42/320;440C4203/320;0C420344/320;4203440C/320",
        "Fish": "5C000000/300;305C0000/300;00705C00/300;0000305C/300;00000070/300;00000063/350;00000001/350;00000000/700;0000005C/300;00005C06/300;005C4600/300;5C060000/300;46000000/300;63000000/350;01000000/350;00000000/700",
        "Heartbeat": "08083754:/180;08375408:/180;37540808/180;54080808/180;08080808/540;08080837/180",
        "Snake": "61000000/110;21010000/110;01010100/110;00010101/110;00000103/110;00000043/110;00004042/110;00404040/110;40404000/110;50400000/110;58000000/110;18080000/110;08080800/110;00080808/110;0000080C/110;0000004C/110;00004044/110;00404040/110;40404000/110;60400000/110",
        "Peekaboo": "36080836:/1400;63584C63:/700;63180C63:/1600;63180C40:/400;63180C63:/1200;40180C40:/160;63180C63:/1200;23180C23:/900;63180C63:/800",
        "Pac-Man": "40404040/500;39404040/170;3F404040/170;00394040/170;003F4040/170;37003940/170;37003F40/170;00370039/170;0037003F/170;00003700/340;00000037/340;00000000/500;00000037/340;00003700/340;0037000F/170;0037003F/170;37000F00/170;37003F00/170;000F0000/170;003F0000/170;0F000000/170;3F000000/170;00000000/600",
        "Fireworks": "00000000/600;00040000/160;00020000/160;00000000:/120;00636300:/160;3909090F:/240;20010102/200;10404004/200;00080800/200;00000000/500;00000400/160;00000200/160;00000220/140;0000390F/240;00002002/200;00001004/200;00000808/200;00000000/900",
        "Dance": "01767608:/320;08745601/320;01767608:/320;08567401/320;01545408:/320;08767601/320;01747408:/320;08565601/320",
        "Equalizer": "08484948/240;48494808/240;49480848/240;48084849/240;08484949/240;48494948:/240;49494808/240;48480808/240;08084848/240;48080849/240;49484848/240;08490849/240",
        "Bunny": "7E000000/520;5C000000/70;00630000/110;007E0000/520;005C0000/70;00006300/110;00007E00/520;00005C00/70;00000063/110;0000007E/520;0000005C/70;00006300/110;00007E00/520;00005C00/70;00630000/110;007E0000/520;005C0000/70;63000000/110",
    ]
}

/// Draws a frame as white light on the band round the base, the colon in the middle of its front.
enum ClockStrip {
    /// Twice as fine as the band's other picture, for the sharp screens of phones.
    static let scale = 2
    static let width = LampPack.stripWidth * scale, height = LampPack.stripHeight * scale

    /// The seven segments in a box of 12 by 26, as on the page (SEGMENT_LINES).
    private static let lines: [(CGPoint, CGPoint)] = [
        (CGPoint(x: 2, y: 0), CGPoint(x: 10, y: 0)),            // a
        (CGPoint(x: 12, y: 2), CGPoint(x: 12, y: 11)),          // b
        (CGPoint(x: 12, y: 15), CGPoint(x: 12, y: 24)),         // c
        (CGPoint(x: 2, y: 26), CGPoint(x: 10, y: 26)),          // d
        (CGPoint(x: 0, y: 15), CGPoint(x: 0, y: 24)),           // e
        (CGPoint(x: 0, y: 2), CGPoint(x: 0, y: 11)),            // f
        (CGPoint(x: 2, y: 13), CGPoint(x: 10, y: 13)),          // g
    ]

    /// One byte for each pixel: how much light. The first row is the top one.
    static func pixels(_ frame: ClockFrame) -> [UInt8] {
        var bytes = [UInt8](repeating: 0, count: width * height)
        guard !frame.isEmpty else { return bytes }
        let size = CGFloat(scale), whole = CGFloat(LampPack.stripWidth)
        bytes.withUnsafeMutableBytes { buffer in
            guard let context = CGContext(data: buffer.baseAddress, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width,
                                          space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return }
            context.translateBy(x: 0, y: CGFloat(height))       // so that y counts downwards, as in the page's canvas
            context.scaleBy(x: size, y: -size)
            context.setLineWidth(5)
            context.setLineCap(.round)
            context.setStrokeColor(gray: 1, alpha: 1)
            context.setShadow(offset: .zero, blur: 9 * size, color: CGColor(gray: 1, alpha: 0.55))
            let drawn = path(frame)
            // The front of the lamp is column 0: what is left of it comes in at the other end.
            for shift in [0, whole] {
                context.saveGState()
                context.translateBy(x: shift, y: 0)
                context.addPath(drawn)
                context.strokePath()
                context.restoreGState()
            }
        }
        return bytes
    }

    private static func path(_ frame: ClockFrame) -> CGPath {
        let perDegree: CGFloat = CGFloat(LampPack.columnsPerDegree), width: CGFloat = 7.56 * perDegree
        let height: CGFloat = 56, top: CGFloat = 44, slant: CGFloat = -0.07 * 56 / 26
        let path = CGMutablePath()
        func dot(_ x: CGFloat, _ y: CGFloat) {
            path.move(to: CGPoint(x: x, y: y))
            path.addLine(to: CGPoint(x: x + 0.01, y: y))
        }
        if frame.isUnknown {
            for x in [-30, 0, 30] as [CGFloat] { dot(x, top + height / 2) }
        }
        if frame.hasColon {
            for part in [0.33, 0.67] as [CGFloat] { dot((0.5 - part) * 4, top + height * part) }
        }
        for (at, degrees) in ([-20.37, -10.51, 2.95, 12.81] as [CGFloat]).enumerated() where at < frame.digits.count {
            let place = CGAffineTransform(a: width / 12, b: 0, c: slant, d: height / 26, tx: degrees * perDegree + 2, ty: top)
            for (bit, line) in lines.enumerated() where frame.digits[at] >> bit & 1 == 1 {
                path.move(to: line.0, transform: place)
                path.addLine(to: line.1, transform: place)
            }
        }
        return path
    }
}
