import Foundation
import simd

@main
struct FlightReliefChecks {
    struct Sites: Decodable { let kinds: [String: String] }
    static func main() throws {
        let dir = URL(fileURLWithPath: "App/Resources", isDirectory: true)
        let atlas = FlightReliefAtlas(at: dir)!
        let sites = try JSONDecoder().decode(Sites.self, from: Data(contentsOf: dir.appendingPathComponent("BlenderSite-Layout.json")))
        precondition(sites.kinds.count >= 1612)
        for id in sites.kinds.keys {
            guard let samples = atlas.airfield(id), samples.count == 6561 else { fatalError(id) }
            precondition(samples.allSatisfy { abs(Int(Int16(bitPattern: $0))) < 12_000 })
        }
        precondition(atlas.fieldFeet("ZAT", published: nil)! > 5000)
        precondition(atlas.fieldFeet("HTT", published: 2_946)! > 8000)
        precondition(atlas.fieldFeet("HET", published: 3_407) == 3_407)
        var world = FlightReliefAtlas.Sampler(atlas)
        precondition(world.sample(28,87).w > 4500)
        precondition(world.sample(0,-145).w == 0)
        precondition(simd_distance(world.sample(35,-180), world.sample(35,180)) < 0.1)
        let start = FlightGroundPose(latitude: 25.935, longitude: 119.663, heading: 0)
        let base = FlightReliefAnchor(center: start, airport: "FOC", datum: 14, padRadius: 3_300)
        let tile = FlightReliefMesh(anchor: base, atlas: atlas)!
        precondition(tile.hasLocalElevations && tile.positions.map(\.y).max()! > 200)
        for p in tile.positions where hypot(p.x,p.z) <= 3300 {
            precondition(abs(p.y + 0.34) < 0.001)
        }
        let clock = ContinuousClock()
        let elapsed = clock.measure {
            for lat in [-89.99, -41, 0, 27, 51.0, 71, 89.99] {
                for lon in [-179.99, 0, 105, 179.99] {
                    let plane = FlightGroundPose(latitude: lat, longitude: lon, heading: 270)
                    let anchor = FlightReliefAnchor.region(at: plane)
                    precondition(simd_length(anchor.offset(to: plane)) < 55_000)
                    let surface = FlightReliefMesh(anchor: anchor, atlas: atlas)!
                    let n = surface.side
                    precondition(surface.positions.count == n*n && surface.uv.count == n*n)
                    precondition(surface.colors.count == n*n*4 && surface.indices.count == (n-1)*(n-1)*6)
                    precondition(surface.indices.max()! < n*n && surface.positions.allSatisfy { simd_length($0).isFinite })
                }
            }
        }
        print("Validated \(sites.kinds.count) ramps, local relief and 28 Earth patches including the poles and date line in \(elapsed).")
    }
}
