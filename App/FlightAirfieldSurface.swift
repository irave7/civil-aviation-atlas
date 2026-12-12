import Metal
import RealityKit
import UIKit

/// Shared, repeating ground finishes. UVs are in local airport meters, so a taxiway
/// keeps continuous pavement across every segment, even while the camera turns.
@MainActor
struct FlightAirfieldSurface {
    let texture: MaterialParameters.Texture
    let tint: UIColor
    let size: Float

    static func finish(for paint: AirfieldGeometry.Paint) -> Self? {
        let tile: Tile
        let color: UInt32
        let meters: Float
        switch paint {
        case .asphalt:       (tile, color, meters) = (.asphalt, 0x4b4e52, 24)
        case .asphaltEdge:   (tile, color, meters) = (.asphalt, 0x62615e, 24)
        case .runwayTrack:   (tile, color, meters) = (.asphalt, 0x3d4043, 24)
        case .runwayRubber:  (tile, color, meters) = (.asphalt, 0x333538, 24)
        case .taxiPavement:  (tile, color, meters) = (.concrete, 0x8a8984, 24)
        case .apron:         (tile, color, meters) = (.concrete, 0xa4a49f, 24)
        case .islandGrass:   (tile, color, meters) = (.grass, 0x869052, 128)
        case .mownGrass:     (tile, color, meters) = (.grass, 0x919b5c, 128)
        case .runwayWhite:   (tile, color, meters) = (.asphalt, 0xf6f3e8, 24)
        default: return nil
        }
        guard let texture = texture(for: tile) else { return nil }
        let tint = UIColor(red: CGFloat((color >> 16) & 255) / 255,
                           green: CGFloat((color >> 8) & 255) / 255, blue: CGFloat(color & 255) / 255, alpha: 1)
        return Self(texture: texture, tint: tint, size: meters)
    }

    private enum Tile: String { case grass, concrete, asphalt }
    private static var cache: [Tile: MaterialParameters.Texture] = [:]

    private static func texture(for tile: Tile) -> MaterialParameters.Texture? {
        if let cached = cache[tile] { return cached }
        guard let image = draw(tile).cgImage,
              let resource = try? TextureResource(image: image, withName: "flight-ground-\(tile.rawValue)",
                                                  options: .init(semantic: .color, mipmapsMode: .allocateAndGenerateAll))
        else { return nil }
        var sampler = MaterialParameters.Texture.Sampler()
        sampler.modify {
            $0.sAddressMode = .repeat
            $0.tAddressMode = .repeat
            $0.minFilter = .linear
            $0.magFilter = .linear
            $0.mipFilter = .linear
            $0.maxAnisotropy = 8
        }
        let texture = MaterialParameters.Texture(resource, sampler: sampler)
        cache[tile] = texture
        return texture
    }

    private static func draw(_ tile: Tile) -> UIImage {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        format.preferredRange = .standard
        let bounds = CGRect(x: 0, y: 0, width: 256, height: 256)
        return UIGraphicsImageRenderer(size: bounds.size, format: format).image { renderer in
            let context = renderer.cgContext
            // Multiple spatial frequencies survive the change from ground roll to climb.
            var seed: UInt32 = 4_271
            func sample() -> UInt8 {
                seed = seed &* 1_664_525 &+ 1_013_904_223
                return UInt8(seed >> 24)
            }
            context.setFillColor(UIColor.white.cgColor)
            context.fill(bounds)
            context.interpolationQuality = .high
            let grass = tile == .grass
            for (resolution, opacity) in [(256, 0.16), (48, grass ? 0.17 : 0.066), (8, grass ? 0.28 : 0.07)] {
                // Pad by one repeating texel so filtering at the tile seam is continuous.
                let dimension = resolution + 2
                var bytes = [UInt8](repeating: 0, count: dimension * dimension)
                for y in 1...resolution {
                    for x in 1...resolution { bytes[y * dimension + x] = sample() }
                    bytes[y * dimension] = bytes[y * dimension + resolution]
                    bytes[y * dimension + resolution + 1] = bytes[y * dimension + 1]
                }
                for x in 0..<dimension {
                    bytes[x] = bytes[resolution * dimension + x]
                    bytes[(resolution + 1) * dimension + x] = bytes[dimension + x]
                }
                guard let source = CGDataProvider(data: Data(bytes) as CFData),
                      let image = CGImage(width: dimension, height: dimension, bitsPerComponent: 8, bitsPerPixel: 8,
                                          bytesPerRow: dimension, space: CGColorSpaceCreateDeviceGray(),
                                          bitmapInfo: CGBitmapInfo(rawValue: 0), provider: source, decode: nil,
                                          shouldInterpolate: true, intent: .defaultIntent) else { continue }
                let border = bounds.width / CGFloat(resolution)
                context.setAlpha(opacity)
                context.draw(image, in: bounds.insetBy(dx: -border, dy: -border))
            }
            context.setAlpha(1)
            if tile == .concrete {
                for row in 0..<4 {
                    for col in 0..<4 {
                        let slab = CGRect(x: col * 64, y: row * 64, width: 64, height: 64)
                        context.setFillColor(UIColor(white: 0, alpha: CGFloat(sample()) / 3_600).cgColor)
                        context.fill(slab)
                        context.setStrokeColor(UIColor(white: 0.17, alpha: 0.48).cgColor)
                        context.stroke(slab, width: 0.75)
                    }
                }
            }
        }
    }
}
