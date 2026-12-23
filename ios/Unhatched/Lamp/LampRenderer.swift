import Foundation
import Metal
import QuartzCore

/// Lays the lamp's layers on top of each other in the light's colour and brightness, and wraps the band with the clock and
/// the buttons round its base. The same steps as `paint` in hatch-config.js, but in one go for each pixel on the graphics
/// chip. Colours are mixed as they are stored, without going to linear light, because the page's canvas does it so.
final class LampRenderer: @unchecked Sendable {
    /// Pixels of the picture: twice those of the layers. More would show nothing new, and the clock is sharp already.
    static let size = CGSize(width: LampPack.width * 2, height: LampPack.height * 2)
    static let format = MTLPixelFormat.bgra8Unorm

    let device: any MTLDevice
    private let queue: any MTLCommandQueue
    private let pipeline: any MTLRenderPipelineState
    private let layers: [any MTLTexture]            // shadow, floor, body, glow, core, back, and the map of the base
    private let digits: any MTLTexture
    private var drawn: ClockFrame?

    /// Takes a moment: it unpacks the pictures and compiles the shader. Not for the main thread.
    init?(pack: LampPack) {
        guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { return nil }
        // Compiled here and not by Xcode: Xcode's own Metal compiler is a separate download that not every machine has.
        guard let library = try? device.makeLibrary(source: Self.shader, options: nil) else { return nil }
        let descriptor = MTLRenderPipelineDescriptor()
        descriptor.vertexFunction = library.makeFunction(name: "lampCorner")
        descriptor.fragmentFunction = library.makeFunction(name: "lampPixel")
        descriptor.colorAttachments[0].pixelFormat = Self.format
        guard let pipeline = try? device.makeRenderPipelineState(descriptor: descriptor) else { return nil }

        var layers: [any MTLTexture] = []
        for layer in LampPack.Layer.allCases {
            guard let picture = pack.pixels(layer),
                  let texture = Self.texture(device, .rgba8Unorm, picture.width, picture.height) else { return nil }
            Self.fill(texture, picture.bytes, bytesPerRow: picture.width * 4)
            layers.append(texture)
        }
        let wrap = pack.wrap()
        guard let map = Self.texture(device, .rg32Float, LampPack.width, LampPack.Wrap.height),
              let digits = Self.texture(device, .r8Unorm, ClockStrip.width, ClockStrip.height) else { return nil }
        Self.fill(map, wrap.places, bytesPerRow: LampPack.width * MemoryLayout<SIMD2<Float>>.stride)
        layers.append(map)

        self.device = device
        self.queue = queue
        self.pipeline = pipeline
        self.layers = layers
        self.digits = digits
    }

    private static func texture(_ device: any MTLDevice, _ format: MTLPixelFormat, _ width: Int, _ height: Int) -> (any MTLTexture)? {
        let descriptor = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: width, height: height, mipmapped: false)
        descriptor.usage = .shaderRead
        return device.makeTexture(descriptor: descriptor)
    }

    private static func fill<T>(_ texture: any MTLTexture, _ pixels: [T], bytesPerRow: Int) {
        pixels.withUnsafeBytes { buffer in
            guard let start = buffer.baseAddress else { return }
            texture.replace(region: MTLRegionMake2D(0, 0, texture.width, texture.height), mipmapLevel: 0, withBytes: start,
                            bytesPerRow: bytesPerRow)
        }
    }

    /// As the shader reads it: four floats and four floats.
    private struct Look {
        var colour: SIMD4<Float>        // 0 to 1; then how far the light is on
        var state: SIMD4<Float>         // level, room, turn in columns of the band, nothing
    }

    func draw(_ look: LampMotion.Look, turn: Double, clock: ClockFrame, into pass: MTLRenderPassDescriptor, on drawable: any CAMetalDrawable) {
        if drawn != clock {
            drawn = clock
            // The chip may still read the picture before this one. At worst that frame shows a mix of both, once.
            Self.fill(digits, ClockStrip.pixels(clock), bytesPerRow: ClockStrip.width)
        }
        guard let buffer = queue.makeCommandBuffer(), let encoder = buffer.makeRenderCommandEncoder(descriptor: pass) else { return }
        let colour = look.colour
        var values = Look(colour: SIMD4(Float(colour.r / 255), Float(colour.g / 255), Float(colour.b / 255), Float(look.lit)),
                          state: SIMD4(Float(look.level), Float(look.room), Float(turn * LampPack.columnsPerDegree), 0))
        encoder.setRenderPipelineState(pipeline)
        encoder.setFragmentBytes(&values, length: MemoryLayout<Look>.stride, index: 0)
        for (at, texture) in layers.enumerated() { encoder.setFragmentTexture(texture, index: at) }
        encoder.setFragmentTexture(digits, index: layers.count)
        encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
        encoder.endEncoding()
        buffer.present(drawable)
        buffer.commit()
    }

    private static let shader = """
    #include <metal_stdlib>
    using namespace metal;

    struct Look { float4 colour; float4 state; };
    struct Corner { float4 position [[position]]; float2 at; };

    // One triangle that covers the whole picture.
    vertex Corner lampCorner(uint number [[vertex_id]]) {
        float2 at = float2(float((number << 1) & 2), float(number & 2));
        Corner corner;
        corner.position = float4(at.x * 2.0 - 1.0, 1.0 - at.y * 2.0, 0.0, 1.0);
        corner.at = at;
        return corner;
    }

    // Everything is multiplied with its alpha already.
    static float4 over(float4 top, float4 under) { return top + under * (1.0 - top.a); }

    fragment float4 lampPixel(Corner corner [[stage_in]], constant Look &look [[buffer(0)]],
                              texture2d<float> shadowPicture [[texture(0)]], texture2d<float> floorPicture [[texture(1)]],
                              texture2d<float> bodyPicture [[texture(2)]], texture2d<float> glowPicture [[texture(3)]],
                              texture2d<float> corePicture [[texture(4)]], texture2d<float> backPicture [[texture(5)]],
                              texture2d<float> mapPicture [[texture(6)]], texture2d<float> clockPicture [[texture(7)]]) {
        constexpr sampler picture(coord::normalized, address::clamp_to_edge, filter::linear);
        constexpr sampler band(coord::normalized, s_address::repeat, t_address::clamp_to_edge, filter::linear);
        const float2 canvas = float2(720.0, 1040.0), strip = float2(1600.0, 168.0);
        const float mapTop = 690.0;
        float3 colour = look.colour.rgb;
        float lit = look.colour.a, level = look.state.x, room = look.state.y, turn = look.state.z;
        float light = level > 0.0 ? lit * pow(level, 1.0 / 3.0) : 0.0;
        float cover = max(light, 0.9 * lit);
        float dim = cover > 0.0 ? light / cover : 0.0;

        // Which place of the band this pixel shows. The map has one entry for each pixel of the layers; between them it is
        // mixed here, because chips do not have to do that for numbers of this size, and entries of -1 are none.
        float2 at = corner.at * canvas - float2(0.5, 0.5 + mapTop);
        int2 first = int2(floor(at));
        float2 part = at - floor(at);
        float2 place = float2(0.0);
        float seen = 0.0;
        for (int y = 0; y < 2; y++) {
            for (int x = 0; x < 2; x++) {
                int2 entry = first + int2(x, y);
                if (entry.x < 0 || entry.y < 0 || entry.x >= int(mapPicture.get_width()) || entry.y >= int(mapPicture.get_height())) continue;
                float2 found = mapPicture.read(uint2(entry)).xy;
                if (found.y < 0.0) continue;
                float share = (x == 0 ? 1.0 - part.x : part.x) * (y == 0 ? 1.0 - part.y : part.y);
                place += found * share;
                seen += share;
            }
        }
        float4 behind = float4(0.0);
        float clock = 0.0;
        if (seen > 0.0) {
            place /= seen;
            float2 spot = float2(place.x - turn, place.y + 0.5) / strip;
            behind = backPicture.sample(band, spot) * seen;
            clock = clockPicture.sample(band, spot).r * seen;
        }

        // The table: the lamp's shadow, and its light on it.
        float4 result = shadowPicture.sample(picture, corner.at);
        float spread = floorPicture.sample(picture, corner.at).r * light;
        result = over(float4(colour * spread, spread), result);

        // The lamp, with what sits on its base, in the light of the room.
        float4 lamp = bodyPicture.sample(picture, corner.at);
        lamp.rgb = behind.rgb * lamp.a + lamp.rgb * (1.0 - behind.a);
        lamp.rgb = float3(8.0, 6.0, 12.0) / 255.0 * (1.0 - room) * lamp.a + lamp.rgb * room;
        result = over(lamp, result);

        // Its own light: a darker colour for a dimmer lamp, not less of it, which would look pale.
        float4 glow = glowPicture.sample(picture, corner.at);
        float shine = glow.a * cover;
        result = over(float4(colour * dim * ((1.0 - glow.a) + glow.rgb) * shine, shine), result);
        float core = corePicture.sample(picture, corner.at).r * lit * level;
        result = over(float4(core), result);

        return over(float4(clock), result);
    }
    """
}
