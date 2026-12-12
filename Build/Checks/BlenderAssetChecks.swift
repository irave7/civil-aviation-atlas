import Foundation
import RealityKit

/// Run on macOS from the repository root, using the same USD importer as the app.
@main
struct BlenderAssetChecks {
    enum Failure: Error { case invalid(String) }

    @MainActor static func main() throws {
        let resources = URL(fileURLWithPath: "App/Resources", isDirectory: true)
        func require(_ condition: Bool, _ message: String) throws {
            guard condition else { throw Failure.invalid(message) }
        }
        let cache = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: cache) }
        guard let fleet = BlenderAssetLibrary("BlenderAircraft", folder: resources, cacheDirectory: cache),
              let sites = BlenderAssetLibrary("BlenderSite", folder: resources, cacheDirectory: cache),
              let targets = sites.index.bays, let dimensions = sites.index.extents,
              let profiles = fleet.index.profiles else { throw Failure.invalid("Missing asset index") }
        @MainActor func model(_ library: BlenderAssetLibrary, _ key: String) throws -> Entity {
            guard let url = library.url(key) else { throw Failure.invalid(key + " unpack failed") }
            return try Entity.load(contentsOf: url)
        }
        try require(profiles.count == 28 && fleet.index.entries.count == profiles.count, "Fleet coverage")
        for spec in profiles {
            let type = spec.id
            let aircraft = try model(fleet, type)
            let length = spec.length, span = spec.span, height = spec.ground
            let box = aircraft.visualBounds(relativeTo: nil)
            try require(abs(box.extents.x - length) < 0.08 && abs(box.extents.z - span) < 0.08 &&
                        abs(box.min.y + height) < 0.02, type + " axis, scale or gear height")
            var groups = ["Fuselage", "FuselageSection", "Doors", "Windows", "Interior", "CabinRoof", "CabinLiner",
                          "Cockpit", "NoseGear", "Tail"] + ["Wing", "Flaps", "Spoilers", "Engine", "Rotor", "MainGear"]
                .flatMap { [$0 + "L", $0 + "R"] }
            if spec.bodyAxles > 0 { groups += ["BodyGearL", "BodyGearR"] }
            if spec.engineCount == 4 { groups += ["EngineOuterL","EngineOuterR","RotorOuterL","RotorOuterR"] }
            if spec.deckCount == 2 { groups += ["UpperInterior","UpperCabinLiner"] }
            try require(spec.seatCount == spec.seatsByDeck.reduce(0,+) && spec.deckCount == spec.seatsByDeck.count,
                        type + " cabin configuration")
            try require((spec.upperInteriorCamera != nil) == (spec.deckCount > 1), type + " aisle cameras")
            for raw in [spec.flapHinge, spec.spoilerHinge] {
                guard let fit = raw, fit.count == 6 else { throw Failure.invalid(type + " missing hinge fit") }
                try require(abs(simd_length(SIMD3(fit[3],fit[4],fit[5])) - 1) < 0.001 && fit[5] > 0,
                            type + " hinge axis")
            }
            for name in groups {
                guard let part = aircraft.findEntity(named: name) else { throw Failure.invalid(type + "/" + name) }
                let bounds = part.visualBounds(relativeTo: nil)
                try require(bounds.extents.x > 0 && bounds.extents.y > 0 && bounds.extents.z > 0, type + "/" + name)
                if name.hasSuffix("L") || name.hasSuffix("R") {
                    let sign: Float = name.hasSuffix("L") ? 1 : -1
                    try require(bounds.center.z * sign > 0, type + " mirrored " + name)
                }
                if name.contains("Gear") {
                    try require(abs(bounds.min.y - box.min.y) < 0.08, type + " wheel not touching ground " + name)
                }
            }
        }
        try require(dimensions.count >= 3300 && sites.index.entries.count == dimensions.count * 2, "Missing pairs")
        var failures = [String]()
        for (n, id) in dimensions.keys.sorted().enumerated() {
            do {
                try autoreleasepool {
                    let outside = try model(sites, id).visualBounds(relativeTo: nil)
                    let inside = try model(sites, "Inside-" + id).visualBounds(relativeTo: nil)
                    let expected = dimensions[id]!
                    try require(abs(outside.min.y) < 1.5 && abs(inside.min.y) < 1.5 &&
                                outside.extents.y > 0 && inside.extents.y > 0, id + " elevation")
                    for (axis, dimension) in [(0,expected[0]), (2,expected[1])] {
                        for box in [outside,inside] {
                            let ratio = box.extents[axis] / dimension
                            try require((0.65...1.2).contains(ratio), "\(id) size \(box.extents[axis]) / \(dimension)")
                        }
                        try require(abs(outside.center[axis] - inside.center[axis]) < 5, id + " alignment")
                        if let point = targets[id] {
                            try require(point.count == 2 && abs(point[axis / 2] - inside.center[axis]) <= inside.extents[axis]/2 + 0.5,
                                        id + " seating viewpoint")
                        }
                    }
                }
            } catch {
                print("CHECK FAILED \(id) \(error)")
                failures.append(id)
            }
            if n % 200 == 0 { print("Tested \(n) terminal pairs"); fflush(stdout) }
        }
        print("RealityKit \(profiles.count) aircraft, \(dimensions.count) building pairs, \(targets.count) viewpoints; \(failures.count) failures")
        try require(failures.isEmpty, "Asset check failures")
    }
}
