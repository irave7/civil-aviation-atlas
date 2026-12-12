import Foundation
import simd
import zlib

/// Page the world in 6° blocks. Only blocks intersecting the camera's local tangent
/// patch are inflated. No aircraft position is transmitted to a terrain service.
struct FlightReliefAtlas: Sendable {
    private struct Archive: Sendable {
        let records: [String: [Int]]
        let data: Data

        init?(_ name: String, at directory: URL) {
            let base = directory.appendingPathComponent("FlightRelief-" + name)
            guard let index = try? Data(contentsOf: base.appendingPathExtension("json")),
                  let records = try? JSONDecoder().decode([String: [Int]].self, from: index),
                  let data = try? Data(contentsOf: base.appendingPathExtension("bin"), options: .mappedIfSafe)
            else { return nil }
            self.records = records
            self.data = data
        }

        func words(_ key: String, count: Int) -> [UInt16]? {
            guard let range = records[key], range.count == 2, range[0] >= 0,
                  range[1] > 0, range[1] <= data.count, range[0] <= data.count - range[1] else { return nil }
            var output = [UInt16](repeating: 0, count: count)
            var length = uLongf(count * 2)
            let code = output.withUnsafeMutableBytes { destination in
                data.withUnsafeBytes { source in
                    uncompress(destination.bindMemory(to: UInt8.self).baseAddress, &length,
                               source.bindMemory(to: UInt8.self).baseAddress! + range[0], uLong(range[1]))
                }
            }
            return code == Z_OK && length == count * 2 ? output : nil
        }
    }

    static let shared = Bundle.main.resourceURL.flatMap { FlightReliefAtlas(at: $0) }
    private let earth: Archive
    private let airfields: Archive?
    init?(at directory: URL) {
        guard let earth = Archive("Earth", at: directory), earth.records.count == 1800 else { return nil }
        self.earth = earth
        airfields = Archive("Airfields", at: directory)
    }

    func airfield(_ id: String) -> [UInt16]? { airfields?.words(id, count: 81 * 81) }

    /// A missing airport height must not place the runway at sea level in a
    /// mountain range. Use the robust local median only for simulation.
    func fieldFeet(_ id: String, published: Int?) -> Int? {
        guard let samples = airfield(id) else { return published }
        var local = [Int]()
        for j in 39...41 {
            for i in 39...41 { local.append(Int(Int16(bitPattern: samples[j*81+i]))) }
        }
        let metres = local.sorted()[4]
        guard (-420...5500).contains(metres) else { return published }
        if let published, abs(Double(published) * 0.3048 - Double(metres)) < 500 { return published }
        return Int((Double(metres) / 0.3048).rounded())
    }

    // Samples are pixel-centred. Wrap around the date line but clamp at both poles.
    struct Sampler {
        let atlas: FlightReliefAtlas
        private var tiles: [Int: [UInt16]] = [:]
        init(_ atlas: FlightReliefAtlas) { self.atlas = atlas }

        mutating func sample(_ lat: Double, _ lon: Double) -> SIMD4<Float> {
            let x = (lon + 180) * 20 - 0.5, y = (90 - lat) * 20 - 0.5
            let i = Int(floor(x)), j = Int(floor(y))
            let dx = Float(x - Double(i)), dy = Float(y - Double(j))
            let a = pixel(i,j), b = pixel(i+1,j), c = pixel(i,j+1), d = pixel(i+1,j+1)
            let top = a + (b - a) * dx, bottom = c + (d - c) * dx
            return top + (bottom - top) * dy
        }

        private mutating func pixel(_ col: Int, _ row: Int) -> SIMD4<Float> {
            let x = (col % 7200 + 7200) % 7200, y = max(0, min(3599,row))
            let id = y / 120 * 60 + x / 120
            if tiles[id] == nil { tiles[id] = atlas.earth.words(String(id), count: 28800) }
            guard let words = tiles[id] else { return [67, 103, 125, 0] }
            let k = y % 120 * 120 + x % 120
            let rgb = words[14400 + k]
            return [Float(rgb >> 11) * 8, Float((rgb >> 5) & 63) * 4, Float(rgb & 31) * 8,
                    Float(Int16(bitPattern: words[k]))]
        }
    }
}

struct FlightReliefAnchor: Equatable, Sendable {
    let center: FlightGroundPose
    var airport: String?
    var datum: Float = 0
    var padRadius: Float = 0

    var scale: Double = 1
    var retentionRadius: Double { 100_000 * scale }

    static func region(at pose: FlightGroundPose, scale: Double = 1) -> Self {
        // ~55 km cells, including wrapped longitude at the date line. The same
        // page is reused through every orbit, camera zoom and change in altitude.
        let lat = min(90, max(-90, (pose.latitude * 2 / scale).rounded() * scale / 2))
        let count = max(1, (720 / scale * cos(lat * .pi / 180)).rounded())
        let lon = (pose.longitude / 360 * count).rounded() * 360 / count
        return Self(center: .init(latitude: lat, longitude: FlightGroundPose.normalize(lon+180)-180, heading: 0), scale: scale)
    }

    func offset(to pose: FlightGroundPose) -> SIMD2<Float> {
        let length = center.distance(to: pose)
        let bearing = center.course(to: pose) * .pi / 180
        return [Float(sin(bearing) * length), Float(-cos(bearing) * length)]
    }
}

/// A single draw call for ground relief. Local vertices have 320 m spacing, then
/// spread out towards the horizon. The inner airport pad shares the runway datum.
struct FlightReliefMesh: Sendable {
    let anchor: FlightReliefAnchor
    let side: Int
    var positions = [SIMD3<Float>]()
    var uv = [SIMD2<Float>]()
    var indices = [UInt32]()
    var colors = [UInt8]()
    let hasLocalElevations: Bool

    init?(anchor: FlightReliefAnchor, atlas: FlightReliefAtlas) {
        self.anchor = anchor
        let local = anchor.airport.flatMap { atlas.airfield($0) }
        hasLocalElevations = local != nil
        let near = anchor.airport != nil
        let half = near ? 74 : 48
        side = half * 2 + 1
        let n = side * side
        positions.reserveCapacity(n)
        uv.reserveCapacity(n)
        colors.reserveCapacity(n * 4)
        indices.reserveCapacity((side - 1) * (side - 1) * 6)
        var sampling = FlightReliefAtlas.Sampler(atlas)
        func axis(_ i: Int) -> Float {
            if !near { return Float(i) * 3000 * Float(anchor.scale) }
            let t = Float(max(0, abs(i) - 40))
            return Float(i) * 320 + (i < 0 ? -1 : 1) * t * t * 102
        }
        func smooth(_ x: Float) -> Float {
            let t = min(1, max(0,x))
            return t * t * (3 - 2 * t)
        }
        let haze: SIMD3<Float> = [190, 208, 210]
        for j in -half...half {
            if Task.isCancelled { return nil }
            let z = axis(j)
            for i in -half...half {
                let x = axis(i)
                let r = hypot(x, z)
                let point = anchor.center.displaced(by: Double(r), toward: atan2(Double(x), -Double(z)) * 180 / .pi)
                let texel = sampling.sample(point.latitude, point.longitude)
                var height = texel.w
                var rgb = SIMD3<Float>(texel.x, texel.y, texel.z)
                if let local, abs(i) <= 40 && abs(j) <= 40 {
                    let h = Float(Int16(bitPattern: local[(j+40)*81+i+40]))
                    let detail = smooth(Float(40 - max(abs(i),abs(j))) / 7)
                    height += (max(0,h) - height) * detail
                    if h < -1 { rgb += (SIMD3<Float>(26,78,111) - rgb) * detail }
                }
                let relief = near ? smooth((r - anchor.padRadius) / 2500) : 1
                // Sea level is zero even over ocean trenches. Flatten pavement
                // before subtracting curvature so that wheel contact stays exact.
                let y = (height - anchor.datum - (near ? r*r / 12_742_000 : 0)) * relief - 0.34
                positions.append([x, y, z])
                let u = (Float(i + half) + 0.5) / Float(side)
                let v = (Float(j + half) + 0.5) / Float(side)
                uv.append([u, 1 - v])
                let grass: SIMD3<Float> = [124, 139, 86]
                rgb = rgb * 0.91 + SIMD3(22,28,30)
                rgb = grass + (rgb - grass) * relief
                if near { rgb += (haze - rgb) * (0.88 * smooth((r - 12_000) / 84_000)) }
                colors += [UInt8(clamping:Int(rgb.x)), UInt8(clamping:Int(rgb.y)), UInt8(clamping:Int(rgb.z)), 255]
                if j < half && i < half {
                    let a = UInt32((j+half)*side+i+half), b = a + UInt32(side)
                    indices += [a,b,a+1,a+1,b,b+1]
                }
            }
        }
        // Baked raking sunlight preserves legibility at cruise without thousands of shadow casters.
        for k in 0..<n {
            let left = positions[k % side == 0 ? k : k-1], right = positions[k % side == side-1 ? k : k+1]
            let up = positions[max(k-side,k%side)], down = positions[min(k+side,n-side+k%side)]
            let east = (right.y-left.y) / (right.x-left.x)
            let south = (down.y-up.y) / (down.z-up.z)
            let gain = min(1.30, max(0.64, 1 + (east + south * 0.65) * 1.6))
            for c in 0..<3 { colors[4*k+c] = UInt8(clamping: Int(Float(colors[4*k+c]) * gain)) }
        }
    }
}
