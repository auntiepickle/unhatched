import CoreGraphics
import Foundation
import ImageIO

/// The rendered lamp: lamp.pack, the same file that the Hatch serves for its web page (scripts/lamp/pack.py makes it, and
/// project.yml puts it into the app). There is no mesh in it: it holds the lamp's layers as they were rendered, and the
/// shape of the base, so that the band with the clock and the buttons can be laid round it at any angle.
struct LampPack {
    /// Pixels of the whole picture. The lamp itself is smaller: there is room for its light on the table.
    static let width = 720, height = 1040
    /// The lamp in that picture (`box` in the file).
    static let box = CGRect(x: 114, y: 90.4, width: 492, height: 814.6)
    /// The band on the base, unrolled: this many columns for 360 degrees.
    static let stripWidth = 1600, stripHeight = 168
    static let columnsPerDegree = Double(stripWidth) / 360

    enum Layer: String, CaseIterable { case shadow, floor, body, glow, core, back }

    private struct Head: Decodable {
        let canvas: [Int]
        let centre: [Double]
        let pTop: Double
        let pBottom: Double
        let rings: [[Double]]
        let files: [String: [Int]]
    }

    private let head: Head
    private let pictures: [Layer: CGImage]

    /// Layout: 4 bytes with the length of the JSON, the JSON, then the pictures (WebP) one after another.
    init?(_ data: Data) {
        let bytes = [UInt8](data)
        guard bytes.count > 4 else { return nil }
        let length = (0..<4).reduce(0) { $0 | Int(bytes[$1]) << (8 * $1) }
        let start = 4 + length
        guard length > 0, start < bytes.count, let head = try? JSONDecoder().decode(Head.self, from: Data(bytes[4..<start])),
              head.canvas == [Self.width, Self.height], head.centre.count == 2, head.rings.count > 1,
              head.rings.allSatisfy({ $0.count == 5 }) else { return nil }
        var pictures: [Layer: CGImage] = [:]
        for layer in Layer.allCases {
            guard let place = head.files[layer.rawValue], place.count == 2, place[0] >= 0, place[1] > 0,
                  start + place[0] + place[1] <= bytes.count else { return nil }
            let from = start + place[0]
            guard let source = CGImageSourceCreateWithData(Data(bytes[from..<(from + place[1])]) as CFData, nil),
                  let picture = CGImageSourceCreateImageAtIndex(source, 0, nil) else { return nil }
            pictures[layer] = picture
        }
        self.head = head
        self.pictures = pictures
    }

    /// Four bytes for each pixel, red first, already multiplied with alpha. The first row is the top one.
    func pixels(_ layer: Layer) -> (bytes: [UInt8], width: Int, height: Int)? {
        guard let picture = pictures[layer] else { return nil }
        let width = picture.width, height = picture.height
        var bytes = [UInt8](repeating: 0, count: width * height * 4)
        let isDrawn = bytes.withUnsafeMutableBytes { buffer -> Bool in
            guard let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let context = CGContext(data: buffer.baseAddress, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                          space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            context.draw(picture, in: CGRect(x: 0, y: 0, width: width, height: height))
            return true
        }
        guard isDrawn else { return nil }
        return (bytes: bytes, width: width, height: height)
    }

    /// For every pixel of the base: which column (with the lamp turned to the front) and which row of the band it shows.
    /// A row of -1: none. The same sums as `wrapMap` in hatch-config.js.
    struct Wrap {
        static let top = 690, height = 220
        var places: [SIMD2<Float>]
    }

    func wrap() -> Wrap {
        let width = Self.width, height = Wrap.height
        var places = [SIMD2<Float>](repeating: SIMD2(0, -1), count: width * height)
        let rings = head.rings, middleX = head.centre[0], middleY = head.centre[1]

        // Each row of the band: the ellipse it lies on, between two of the rings.
        struct Ellipse { let a, b, down, e: Double }
        let ellipses = (0..<Self.stripHeight).map { row -> Ellipse in
            let down: Double = (Double(row) + 0.5) / Double(Self.stripHeight)
            let p: Double = head.pTop + down * (head.pBottom - head.pTop)
            let next = max(1, rings.firstIndex { $0[0] >= p } ?? rings.count - 1)
            let one = rings[next - 1], two = rings[next]
            let part = (p - one[0]) / (two[0] - one[0])
            func between(_ k: Int) -> Double { one[k] + part * (two[k] - one[k]) }
            return Ellipse(a: between(1), b: between(2), down: between(3), e: between(4))
        }

        for x in 0..<width {
            var last: (y: Double, row: Double, column: Double)?
            for (row, ring) in ellipses.enumerated() {
                let across: Double = Double(x) + 0.5 - middleX
                let leaning: Double = across * ring.e
                let reach: Double = (ring.a * ring.a + leaning * leaning).squareRoot()
                guard abs(across) < reach else {
                    last = nil
                    continue
                }
                let s: Double = asin(across / reach) - atan2(leaning, ring.a)
                let ahead: Double = cos(s)
                let onLamp: Double = (ring.down + ring.b * ahead) / (1 - ring.e * ahead)
                let y: Double = middleY + onLamp - 0.5 - Double(Wrap.top)
                let column: Double = s * 180 / Double.pi * Self.columnsPerDegree
                if let last {
                    let from = max(0, Int(last.y.rounded(.up))), to = min(height - 1, Int(y.rounded(.down)))
                    if from <= to {
                        for line in from...to {
                            let gap: Double = y - last.y
                            let part: Double = (Double(line) - last.y) / (gap == 0 ? 1 : gap)
                            let foundColumn: Double = last.column + part * (column - last.column)
                            let foundRow: Double = min(last.row + part, Double(Self.stripHeight) - 1.01)
                            places[line * width + x] = SIMD2<Float>(Float(foundColumn), Float(foundRow))
                        }
                    }
                }
                last = (y: y, row: Double(row), column: column)
            }
        }
        return Wrap(places: places)
    }
}
