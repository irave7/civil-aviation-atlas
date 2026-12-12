import RealityKit
import simd

/// A meter-scale airport around the airport reference point, east +X and south +Z.
@MainActor
final class FlightAirfieldScenery {
    private typealias Batch = AirfieldGeometry.BatchSet
    private typealias Facade = AirfieldConstruction.Facade

    let root = Entity()
    let fallback = Entity()
    let label: String

    init(airport: Airport, runway: Runway?, route: FlightGroundRoute?) {
        let batch = Batch()
        // Retain a full grass plane only until the georeferenced terrain is ready.
        let ground = Batch()
        ground.quad([-40_000, -0.30, -40_000], [-40_000, -0.30, 40_000],
                    [40_000, -0.30, 40_000], [40_000, -0.30, -40_000], .islandGrass)
        ground.install(on: fallback, label: "flight-base", surfaceAxis: [1, 0])
        root.addChild(fallback)
        let length = Float(route?.runwayLengthM ?? runway?.lengthM ?? 3000)
        let width = Float(runway?.widthM.flatMap { (5...150).contains($0) ? $0 : nil } ?? 45)
        let bearing = route.map { Float($0.runwayHeading) } ?? 90
        let radians = bearing * .pi / 180
        let along = SIMD2<Float>(sin(radians), -cos(radians))
        let threshold = route.map { Self.offset($0.threshold, airport: airport) } ?? -along * (length * 0.5)
        var ends = runway?.id.split(separator: "/").map(String.init) ?? []
        if ends.count == 2, route?.directionName == ends.last { ends.reverse() }
        // Keep the close grass texture alongside the runway. Do not cover mountains
        // or coastlines with one flat square when looking back over the airport.
        let edge = SIMD2(-along.y, along.x) * max(145,width * 3)
        let near = threshold - along * 170, far = threshold + along * (length + 170)
        func turf(_ xy: SIMD2<Float>) -> SIMD3<Float> { [xy.x, -0.27, xy.y] }
        batch.quad(turf(near-edge), turf(far-edge), turf(far+edge), turf(near+edge), .islandGrass, twoSided: true)
        AirfieldConstruction.pave(from: threshold, along: along, length: length, width: width, names: ends, batch: batch)
        var structureNote = " · 示意航站楼"
        var hasStructures = false
        #if !MAINLAND_DISTRIBUTION
        if airport.hasCoordinates {
            let plan = AirportSiteCatalog.plan(for: airport)
            let unit = AirportSiteCatalog.metersPerUnit
            for strip in plan.runways where strip.id != runway?.id && !strip.approximatePlacement {
                let ends = strip.ends
                AirfieldConstruction.pave(from: ends[0] * unit, along: simd_normalize(ends[1] - ends[0]),
                          length: strip.length * unit, width: strip.width * unit, names: strip.id.split(separator: "/").map(String.init), batch: batch)
            }
            // Use the catalogue footprints directly. Combine materials across buildings for moving-camera use.
            for feature in plan.features {
                let source = feature.source
                guard source.kind != .boundary else { continue }
                if let shell = BlenderResources.terminal(feature, airport: airport.id, metersPerUnit: 1, elevation: 0) {
                    let middle = feature.bounds.center * unit
                    shell.position.x = middle.x
                    shell.position.z = middle.y
                    root.addChild(shell)
                    hasStructures = true
                    continue
                }
                var points = feature.points.map { $0 * unit }
                if points.count > 2, points.first == points.last { points.removeLast() }
                if source.kind.isBuilding, let center = points.first {
                    let height = Float(source.heightM.flatMap { (2...850).contains($0) ? $0 : nil }
                                       ?? (source.kind == .tower ? 38 : source.kind == .terminal ? 18 : 9))
                    if source.area && points.count >= 3 {
                        hasStructures = true
                        let facade: Facade
                        switch source.kind {
                        case .tower: facade = .tower
                        case .terminal: facade = .terminal
                        case .hangar: facade = .hangar
                        default: facade = .service
                        }
                        AirfieldConstruction.structure(points, height: height, facade: facade, batch: batch)
                        AirfieldConstruction.hall(points, height: height, facade: facade, shell: batch)
                    } else if source.kind == .tower {
                        hasStructures = true
                        AirfieldConstruction.tower(center, height: height, batch: batch)
                    }
                } else if source.area {
                    batch.flatPolygon(points, y: source.kind == .apron ? -0.22 : -0.15,
                                      paint: source.kind == .apron ? .apron : .taxiPavement)
                } else if source.kind == .taxiway {
                    let width = Float(source.widthM.flatMap { (3...90).contains($0) ? $0 : nil } ?? 20)
                    AirfieldConstruction.taxiway(points, width: width, batch: batch)
                }
            }
            if hasStructures { structureNote = " · " + (AirportSiteCatalog.terminalNote(airport.id) ?? "建筑轮廓重建") }
            if plan.hasOpenStreetMapData { structureNote += " · © OpenStreetMap" }
            if plan.hasOvertureData { structureNote += " · Overture" }
        }
        #endif
        if !hasStructures {
            let side = SIMD2(-along.y, along.x)
            let center = threshold + along * (length * 0.38) + side * 330
            let corners = [center - along * 95 - side * 25, center + along * 95 - side * 25,
                           center + along * 95 + side * 25, center - along * 95 + side * 25]
            AirfieldConstruction.structure(corners, height: 16, facade: .terminal, batch: batch)
            AirfieldConstruction.hall(corners, height: 16, facade: .terminal, shell: batch)
            AirfieldConstruction.tower(center + along * 145, height: 33, batch: batch)
            AirfieldConstruction.stripe(center - along * 145 - side * 70, center + along * 145 - side * 70,
                        y: -0.20, width: 85, paint: .apron, batch: batch)
            for bay: Float in [-63, 0, 63] {
                let end = center + along * bay - side * 38
                AirfieldConstruction.stripe(end, end - side * 61, y: -0.16, width: 0.36, paint: .taxiYellow, batch: batch)
                AirfieldConstruction.stripe(end - along * 3, end + along * 3, y: -0.16, width: 0.4, paint: .taxiYellow, batch: batch)
            }
        }
        let runwayNote = route?.recordedAxis == true ? "收录跑道" : "参考跑道"
        label = runwayNote + structureNote
        batch.install(on: root, label: "flight-airfield", surfaceAxis: along)
    }

    static func offset(_ pose: FlightGroundPose, airport: Airport) -> SIMD2<Float> {
        let delta = FlightGroundPose.headingChange(from: airport.lon, to: pose.longitude)
        return [Float(delta * 111_319.49 * cos(airport.lat * .pi / 180)), Float((airport.lat - pose.latitude) * 110_750)]
    }
}
