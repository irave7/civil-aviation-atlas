import CoreGraphics
import Foundation

/// The coarse NASA colour grid defines broad land cover. Smaller patterns are
/// illustrative material detail only. Never infer airport buildings from this layer.
enum FlightReliefFinish {
    private static func context(_ n: Int) -> CGContext? {
        CGContext(data: nil, width: n, height: n, bitsPerComponent: 8, bytesPerRow: 4*n,
                  space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    }

    private static let grain: CGImage? = {
        let n = 1024
        guard let c = context(n) else { return nil }
        var seed: UInt32 = 61093
        func uniform() -> CGFloat {
            seed = seed &* 1664525 &+ 1013904223
            return CGFloat(seed >> 16) / 65535
        }
        c.setFillColor(gray: 0.5, alpha: 1)
        c.fill(CGRect(x: 0, y: 0, width: n, height: n))
        for level in [16, 64, 256, 1024] {
            var samples = [UInt8](repeating: 0, count: level * level)
            for k in samples.indices { samples[k] = UInt8(255 * uniform()) }
            guard let data = CGDataProvider(data: Data(samples) as CFData),
                  let noise = CGImage(width: level, height: level, bitsPerComponent: 8, bitsPerPixel: 8,
                                      bytesPerRow: level, space: CGColorSpaceCreateDeviceGray(),
                                      bitmapInfo: CGBitmapInfo(rawValue: 0), provider: data,
                                      decode: nil, shouldInterpolate: true, intent: .defaultIntent) else { continue }
            c.setAlpha(0.27)
            c.draw(noise, in: CGRect(x: 0, y: 0, width: n, height: n))
        }
        c.setAlpha(1)
        // Patches of different orientations avoid a single conspicuous rectangular grid.
        for _ in 0..<225 {
            c.saveGState()
            c.translateBy(x: uniform()*1024, y: uniform()*1024)
            c.rotate(by: uniform()*1.3 - 0.55)
            let width = 6 + uniform()*20
            let height = 4 + uniform()*8
            for i in 0..<4 {
                for j in 0..<7 where uniform() > 0.12 {
                    let x = CGFloat(i) * width, y = CGFloat(j) * height
                    let shade = uniform()
                    c.setFillColor(red: shade * 0.81 + 0.12, green: shade * 0.79 + 0.11,
                                   blue: shade * 0.67 + 0.19, alpha: 0.5)
                    c.fill(CGRect(x: x, y: y, width: width-0.7, height: height-0.4))
                    if shade > 0.76 {
                        c.setFillColor(gray: 1, alpha: 0.48)
                        for roof in 0..<4 {
                            c.fill(CGRect(x: x+1+CGFloat(roof)*width*0.22, y: y+1, width: width*0.16, height: 2.2))
                        }
                    }
                }
            }
            c.restoreGState()
        }
        return c.makeImage()
    }()

    static func render(_ grid: FlightReliefMesh) -> CGImage? {
        let n = grid.side
        guard let provider = CGDataProvider(data: Data(grid.colors) as CFData),
              let base = CGImage(width: n, height: n, bitsPerComponent: 8, bitsPerPixel: 32,
                                 bytesPerRow: n*4, space: CGColorSpaceCreateDeviceRGB(),
                                 bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
                                 provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
        else { return nil }
        guard let grain, !Task.isCancelled else { return base }
        let local = grid.anchor.airport != nil
        let size = local ? 1536 : 768
        guard grid.anchor.scale < 4, let c = context(size) else { return base }
        c.interpolationQuality = .high
        c.draw(base, in: CGRect(x: 0, y: 0, width: size, height: size))
        // Suppress fields over water, snow and the haze band.
        var mask = [UInt8](repeating: 0, count: n*n)
        for i in mask.indices {
            let red = Int(grid.colors[i*4]), green = Int(grid.colors[i*4+1]), blue = Int(grid.colors[i*4+2])
            let land = min(255, max(0,(green - blue + 12)*10))
            mask[i] = UInt8(min(land,max(0,(198-red)*5)))
        }
        if let data = CGDataProvider(data: Data(mask) as CFData),
           let land = CGImage(width: n, height: n, bitsPerComponent: 8, bitsPerPixel: 8,
                              bytesPerRow: n, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: .init(rawValue: 0),
                              provider: data, decode: nil, shouldInterpolate: true, intent: .defaultIntent) {
            c.clip(to: CGRect(x: 0, y: 0, width: size, height: size), mask: land)
        }
        c.setBlendMode(.overlay)
        let center = grid.anchor.center
        // Anchor the small-scale texture in metres rather than at the aircraft.
        for (period, alpha) in [(23000.0, 0.78), (7800.0, 0.49)] {
            let spacing = local ? 320.0 : 3000.0 * grid.anchor.scale
            let pixels = Double(size) / (Double(n)*spacing)
            let east = center.longitude * 111319.49 * cos(center.latitude * .pi / 180)
            let north = center.latitude * 110750
            let x = Double(size)/2 - east.truncatingRemainder(dividingBy: period)*pixels
            let y = Double(size)/2 - north.truncatingRemainder(dividingBy: period)*pixels
            c.setAlpha(alpha)
            c.draw(grain, in: CGRect(x:x,y:y,width:period*pixels,height:period*pixels), byTiling: true)
        }
        return c.makeImage()
    }
}
