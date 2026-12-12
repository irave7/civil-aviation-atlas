import RealityKit
import simd

@MainActor
enum AirportSiteMeshes {
    private typealias Batch = AirportModels.BatchSet
    private static let unit = AirportSiteCatalog.metersPerUnit

    private struct BuildingLayer {
        let kind: AirportSiteFeature.Kind
        let id: String
        let label: String
        let symbol: String
        let detail: String
        let height: Float
        let facade: AirfieldConstruction.Facade
        let spread: SIMD3<Float>
    }

    private static let buildings = [
        BuildingLayer(kind: .terminal, id: "site-terminals", label: "航站楼", symbol: "building.2",
                      detail: "依据公开轮廓绘制主楼和候机廊。幕墙、采光带与内部梁柱为结构示意。", height: 0.17, facade: .terminal, spread: [0.38, 1.85, -0.41]),
        BuildingLayer(kind: .tower, id: "site-towers", label: "塔台", symbol: "antenna.radiowaves.left.and.right",
                      detail: "采用公开图层标注的空管塔台位置和外部轮廓。", height: 0.42, facade: .tower, spread: [-0.39, 2.3, -0.46]),
        BuildingLayer(kind: .hangar, id: "site-hangars", label: "机库", symbol: "door.garage.closed",
                      detail: "按公开机库轮廓重建，门扇与内部大跨度屋架为示意。", height: 0.10, facade: .hangar, spread: [-0.71, 1.48, 0.37]),
        BuildingLayer(kind: .building, id: "site-buildings", label: "附属建筑", symbol: "building",
                      detail: "公开机场场区内的建筑轮廓。可逐幢选择和拆分。", height: 0.07, facade: .service, spread: [0.67, 1.12, 0.57])
    ]

    static func addGround(on context: Entity, plan: AirportSitePlan) {
        let batch = Batch()
        let boundaries = plan.features.filter { $0.source.kind == .boundary && $0.source.area }
        for boundary in boundaries {
            batch.flatPolygon(boundary.points, y: -0.001, paint: .islandGrass)
            for (index, start) in boundary.points.enumerated() {
                let end = boundary.points[(index + 1) % boundary.points.count]
                batch.line([start.x, 0, start.y], [end.x, 0, end.y], width: 0.026, height: 0.01, .coastTrim)
            }
        }
        batch.install(on: context, label: "airfield-site-ground")
    }

    static func makeParts(plan: AirportSitePlan, on root: Entity, airport: String) -> [AtlasPart] {
        let lift = max(0.45, plan.bounds.span * 0.13)
        let structures = buildings.compactMap { layer in
            let features = plan.features.filter { $0.source.kind == layer.kind && ($0.source.area || layer.kind == .tower)
                && !BlenderResources.duplicate($0.id, at: airport) }
            return structureGroup(layer, features: features, on: root, lift: lift, airport: airport)
        }
        let taxiways = plan.features.filter { $0.source.kind == .taxiway }
        let aprons = plan.features.filter { $0.source.kind == .apron && $0.source.area }
        return structures + [
            pavementGroup("site-taxiways", label: "滑行道", symbol: "line.diagonal", features: taxiways, on: root, offset: [-lift * 0.77, lift * 0.53, -lift * 0.2], taxiway: true),
            pavementGroup("site-aprons", label: "停机坪", symbol: "rectangle.split.3x1", features: aprons, on: root, offset: [lift * 0.70, lift * 0.76, lift * 0.27], taxiway: false)
        ].compactMap { $0 }
    }

    private static func structureGroup(
        _ layer: BuildingLayer, features: [AirportSitePlan.Feature], on root: Entity, lift: Float, airport: String
    ) -> AtlasPart? {
        guard !features.isEmpty else { return nil }
        let entity = group(layer.id, on: root)
        let bounds = AirportSitePlan.Bounds(features.flatMap(\.points))
        let structures = features.enumerated().map { index, feature in
            let child = group("\(layer.id)-\(feature.id)", on: entity)
            let center = feature.bounds.center
            child.position = [center.x, 0, center.y]
            let sourceHeight = feature.source.documentedHeight
            let height = sourceHeight ?? layer.height
            let batch = Batch()
            var shell: Entity?
            var interior: Entity?
            var section: Entity?
            let base: Float = 0.015
            let size = feature.bounds.size
            if feature.source.area {
                var local = feature.points.map { ($0 - center) * unit }
                if local.first == local.last { local.removeLast() }
                AirfieldConstruction.structure(local, height: height * unit, facade: layer.facade, batch: batch)
                if layer.facade == .terminal || layer.facade == .hangar {
                    let frame = Batch()
                    let cut = Batch()
                    AirfieldConstruction.hall(local, height: height * unit, facade: layer.facade, shell: batch,
                                              interior: frame, section: cut)
                    if !frame.isEmpty, !cut.isEmpty {
                        shell = group("building-envelope", on: child)
                        let inside = group("illustrative-structure", on: child)
                        let walls = group("horizontal-section", on: child)
                        if let model = BlenderResources.terminal(feature, airport: airport, metersPerUnit: unit, elevation: base, inside: true) {
                            inside.addChild(model)
                        } else {
                            frame.install(on: inside, label: "hall-frame", metersPerUnit: unit, elevation: base)
                        }
                        cut.install(on: walls, label: "hall-cut", metersPerUnit: unit, elevation: base)
                        inside.isEnabled = false
                        walls.isEnabled = false
                        interior = inside
                        section = walls
                    }
                }
            } else {
                AirfieldConstruction.tower(.zero, height: height * unit, batch: batch)
            }
            let detailed = BlenderResources.terminal(feature, airport: airport, metersPerUnit: unit, elevation: base)
            if let detailed {
                (shell ?? child).addChild(detailed)
            } else {
                batch.install(on: shell ?? child, label: "public-footprint-structure", metersPerUnit: unit, elevation: base)
            }
            let visibleHeight = detailed?.visualBounds(relativeTo: child).extents.y ?? height
            AtlasGeometry.partCollider(child, size: [max(0.18, size.x), visibleHeight, max(0.18, size.y)], center: [0, base + visibleHeight / 2, 0])
            let radial = center - bounds.center
            let separation = max(0.38, min(1.3, feature.bounds.span * 0.28))
            let detail = feature.source.area ? "建筑体量依据公开轮廓重建，立面材质为示意。" : "根据公开地图标注的位置绘制塔台体量示意。"
            let heightNote = detailed != nil ? "屋面起伏和局部高度为示意。" : sourceHeight == nil ? "高度按同类建筑体量估算。" : "高度取自公开地图记录。"
            let structureNote = interior == nil ? "" : "剖视展示示意梁柱与截面，室内布置未经实测。"
            return AtlasPart(
                id: child.name, label: feature.source.name ?? "\(layer.label) \(index + 1)", symbol: layer.symbol,
                detail: (detailed == nil ? "" : "Blender 外观重建。") + detail + heightNote + structureNote, entity: child, focus: child.position + [0, base + height / 2, 0],
                focusDistance: max(1.2, feature.bounds.span * 2.3, height * 2.4),
                shell: shell, interior: interior, section: section,
                explodeOffset: [radial.x * 0.19, separation, radial.y * 0.19],
                interiorView: detailed == nil ? nil : BlenderResources.interiorView(feature, airport: airport, elevation: base)
            )
        }
        let tallest = structures.map { $0.focus.y }.max() ?? 0
        return AtlasPart(
            id: layer.id, label: layer.label, symbol: layer.symbol, detail: layer.detail,
            entity: entity, focus: [bounds.center.x, max(0.08, tallest * 0.7), bounds.center.y],
            focusDistance: max(1.6, bounds.span * 2.1, tallest * 4.65),
            explodeOffset: layer.spread * lift, children: structures
        )
    }

    private static func pavementGroup(
        _ id: String, label: String, symbol: String, features: [AirportSitePlan.Feature], on root: Entity,
        offset: SIMD3<Float>, taxiway: Bool
    ) -> AtlasPart? {
        guard !features.isEmpty else { return nil }
        let entity = group(id, on: root)
        let bounds = AirportSitePlan.Bounds(features.flatMap(\.points))
        let batch = Batch()
        for feature in features {
            let points = feature.points.map { $0 * unit }
            if feature.source.area {
                batch.flatPolygon(points, y: taxiway ? -0.15 : -0.22, paint: taxiway ? .taxiPavement : .apron)
            } else if taxiway {
                let width = Float(feature.source.widthM.flatMap { (3...90).contains($0) ? $0 : nil } ?? 20)
                AirfieldConstruction.taxiway(points, width: width, batch: batch)
            }
        }
        batch.install(on: entity, label: "public-pavement-layout", surfaceAxis: [1, 0],
                      metersPerUnit: unit, elevation: taxiway ? 0.021 : 0.010)
        return AtlasPart(
            id: id, label: label, symbol: symbol,
            detail: taxiway ? "依据公开滑行道中线和铺装轮廓绘制。缺少宽度时采用示意宽度。" : "依据公开停机坪轮廓绘制。",
            entity: entity, focus: [bounds.center.x, 0.01, bounds.center.y],
            focusDistance: max(1.8, bounds.span * 2.25), explodeOffset: offset
        )
    }

    private static func group(_ name: String, on parent: Entity) -> Entity {
        let entity = Entity()
        entity.name = name
        parent.addChild(entity)
        return entity
    }
}
