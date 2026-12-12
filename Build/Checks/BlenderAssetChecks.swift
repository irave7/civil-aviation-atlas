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
        func model(_ stem: String) throws -> Entity {
            try Entity.load(contentsOf: resources.appendingPathComponent(stem + ".usdz"))
        }

        let profiles: [(String, Float, Float, Float)] = [
            ("C919", 38.90, 35.80, 3.64), ("A320neo", 37.57, 35.80, 3.53), ("B737-8", 39.5, 35.9, 3.17)
        ]
        for (type, length, span, height) in profiles {
            let aircraft = try model("BlenderAircraft-" + type)
            let box = aircraft.visualBounds(relativeTo: nil)
            try require(abs(box.extents.x - length) < 0.08 && abs(box.extents.z - span) < 0.08 &&
                        abs(box.min.y + height) < 0.02, type + " axis, scale or gear height")
            let groups = ["Fuselage", "FuselageSection", "Doors", "Windows", "Interior", "CabinRoof", "CabinLiner",
                          "Cockpit", "NoseGear", "Tail"] + ["Wing", "Flaps", "Spoilers", "Engine", "Rotor", "MainGear"]
                .flatMap { [$0 + "L", $0 + "R"] }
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
        let targets = try JSONDecoder().decode([String: [Float]].self, from: Data(contentsOf:
            resources.appendingPathComponent("BlenderSite-Bays.json")))
        let sites = try FileManager.default.contentsOfDirectory(atPath: resources.path)
            .filter { $0.hasPrefix("BlenderSite-") && $0.hasSuffix(".usdz") }
        try require(targets.count >= 7 && sites.count == 2 * targets.count, "Missing terminal pairs or viewing points")
        for (id, point) in targets {
            let outside = try model("BlenderSite-" + id).visualBounds(relativeTo: nil)
            let inside = try model("BlenderSite-Inside-" + id).visualBounds(relativeTo: nil)
            try require(abs(outside.min.y) < 1 && abs(inside.min.y) < 1 &&
                        outside.extents.y > inside.extents.y && inside.extents.y > 4, id + " elevation")
            for axis in [0, 2] {
                try require(abs(outside.center[axis] - inside.center[axis]) < 5 &&
                            abs(outside.extents[axis] - inside.extents[axis]) < 6,
                            id + " interior / exterior alignment")
            }
            try require(point.count == 2 && (inside.min.x...inside.max.x).contains(point[0])
                        && (inside.min.z...inside.max.z).contains(point[1]), id + " viewing point outside terminal")
        }
        print("RealityKit loaded \(profiles.count) aircraft and \(targets.count) terminal pairs. Parts, scale, wheels and interior bounds passed.")
    }
}
