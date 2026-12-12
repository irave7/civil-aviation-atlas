import Foundation
import simd

/// Check the site's real Swift projection and merge. Run via Build/check-blender.sh.
@main
struct AirportLayoutChecks {
    struct Directory: Decodable { let airports: [Airport] }
    struct Layout: Decodable { let kinds: [String: String] }
    enum Failure: Error { case invalid(String) }

    static func main() throws {
        let root = URL(fileURLWithPath: "App/Resources", isDirectory: true)
        func read<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
            try JSONDecoder().decode(type, from: Data(contentsOf: root.appendingPathComponent(name + ".json")))
        }
        guard let index = BlenderAssetLibrary("BlenderSite", folder: root)?.index,
              let sizes = index.extents, let bays = index.bays else { throw Failure.invalid("Site index") }
        let airports = try read(Directory.self, "airport-data").airports + read(Directory.self, "BlenderSite-Directory").airports
        let layout = try read(Layout.self, "BlenderSite-Layout")
        var seen = Set<String>()
        var assets = Set<String>()
        var runways = 0
        for airport in airports where layout.kinds[airport.id] != nil {
            let id = airport.id
            let plan = AirportSiteCatalog.plan(for: airport)
            guard seen.insert(id).inserted, airport.hasSiteModel, airport.hasCoordinates,
                  AirportSiteCatalog.terminalKind(id) == layout.kinds[id],
                  plan.bounds.span.isFinite, plan.bounds.span > 0,
                  Set(plan.features.map(\.id)).count == plan.features.count else { throw Failure.invalid(id + " layout") }
            if !plan.runways.isEmpty { runways += 1 }
            var furnished = false
            for feature in plan.features where feature.source.kind == .terminal && feature.source.area {
                let key = id + "-" + feature.id
                let size = feature.bounds.size * AirportSiteCatalog.metersPerUnit
                guard let expected = sizes[key], expected.count == 2, assets.insert(key).inserted,
                      abs(size.x - expected[0]) < 0.05 && abs(size.y - expected[1]) < 0.05 else {
                    throw Failure.invalid(key + " projected extents")
                }
                furnished = furnished || bays[key] != nil
            }
            if !furnished { throw Failure.invalid(id + " has no interior camera") }
        }
        guard seen == Set(layout.kinds.keys), assets == Set(sizes.keys),
              seen.count >= 1382, runways == seen.count else { throw Failure.invalid("Incomplete coverage") }
        print("Verified \(airports.count) airport records, \(seen.count) sites with interiors, \(assets.count) projected pairs, \(runways) sites with runways.")
    }
}
