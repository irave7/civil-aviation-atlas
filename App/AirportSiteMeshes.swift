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
            var features = plan.features.filter { $0.source.kind == layer.kind && ($0.source.area || layer.kind == .tower) }
            if layer.kind == .terminal {
                // Open the primary hall first, rather than a narrow connector.
                features.sort { $0.bounds.size.x * $0.bounds.size.y > $1.bounds.size.x * $1.bounds.size.y }
            }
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
                    let furnished = BlenderResources.terminal(feature, airport: airport, metersPerUnit: unit, elevation: base, inside: true)
                    if furnished != nil || (!frame.isEmpty && !cut.isEmpty) {
                        shell = group("building-envelope", on: child)
                        let inside = group("illustrative-structure", on: child)
                        let walls = group("horizontal-section", on: child)
                        if let model = furnished {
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
            let components = detailed == nil ? [] : terminalParts(child, shell: shell, interior: interior,
                                                                  height: visibleHeight, center: center)
            AtlasGeometry.partCollider(child, size: [max(0.18, size.x), visibleHeight, max(0.18, size.y)], center: [0, base + visibleHeight / 2, 0])
            let radial = center - bounds.center
            let separation = max(0.38, min(1.3, feature.bounds.span * 0.28))
            let estimate = layer.kind == .terminal ? AirportSiteCatalog.terminalNote(airport) : nil
            let detail = estimate.map { $0 + "。位置、形状与实际建筑可能有差异。" } ?? (feature.source.area ? "建筑体量依据公开轮廓重建，立面材质为示意。" : "根据公开地图标注的位置绘制塔台体量示意。")
            let heightNote = detailed != nil ? "屋面起伏和局部高度为示意。" : sourceHeight == nil ? "高度按同类建筑体量估算。" : "高度取自公开地图记录。"
            let structureNote = interior == nil ? "" : "剖视展示示意梁柱与截面，室内布置未经实测。"
            return AtlasPart(
                id: child.name, label: feature.source.name ?? "\(layer.label) \(index + 1)", symbol: layer.symbol,
                detail: (detailed == nil ? "" : "Blender 外观重建。") + detail + heightNote + structureNote, entity: child, focus: child.position + [0, base + height / 2, 0],
                focusDistance: max(1.2, feature.bounds.span * 1.62, height * 2.4),
                shell: shell, interior: interior, section: section,
                explodeOffset: [radial.x * 0.19, separation, radial.y * 0.19],
                children: components,
                interiorView: detailed == nil ? nil : BlenderResources.interiorView(feature, airport: airport, elevation: base, height: visibleHeight)
            )
        }
        let tallest = structures.map { $0.focus.y }.max() ?? 0
        return AtlasPart(
            id: layer.id, label: layer.label, symbol: layer.symbol,
            detail: (layer.kind == .terminal ? AirportSiteCatalog.terminalNote(airport).map { $0 + "。立面、室内陈设和位置仅为示意。" } : nil) ?? layer.detail,
            entity: entity, focus: [bounds.center.x, max(0.08, tallest * 0.7), bounds.center.y],
            focusDistance: max(1.6, bounds.span * 1.57, tallest * 4.65),
            explodeOffset: layer.spread * lift, children: structures
        )
    }

    private static func terminalParts(_ terminal: Entity, shell: Entity?, interior: Entity?,
                                      height: Float, center: SIMD2<Float>) -> [AtlasPart] {
        // Each Blender object wraps one or more meshes. Lift its outer node once and keep
        // the imported meter scale and axis conversion inside an unscaled animation pivot.
        func find(_ suffix: String, in node: Entity) -> Entity? {
            if node.name.hasSuffix("_" + suffix) { return node }
            for item in node.children {
                if let part = find(suffix, in: item) { return part }
            }
            return nil
        }
        let lift = max(height, 0.14)
        let items: [(String, String, String, String, SIMD3<Float>, Bool)] = [
            ("Roof", "屋面与采光带", "sun.max", "从屋面上方找采光带。它能将自然光引到远离外墙的候机区。", [0, lift * 2.2, 0], false),
            ("Facade", "外立面", "rectangle.split.3x3", "外墙围合出入口与登机区。幕墙的分格和材质为示意。", [0, lift * 0.6, lift], false),
            ("Portal", "入口与雨棚", "door.left.hand.open", "挑檐在玻璃门外形成遮雨区。观察雨棚和立柱怎样为旅客留出通行空间。", [-lift * 1.8, lift * 0.25, lift * 1.65], false),
            ("Boarding", "登机桥", "door.left.hand.open", "登机桥在候机厅和客舱之间提供遮蔽通道，可适配不同停机位置。", [lift, 0, -lift], false),
            ("Trusses", "立柱与屋架", "building.columns", "观察柱顶的分叉和梁架，看看大跨度屋面的重量如何传到地面。", [0, lift * 1.35, 0], true),
            ("Furnishings", "候机区陈设", "chair.lounge", "座椅、服务台和电子屏围绕旅客等候区布置。数量和位置为教学示意。", [0, lift * 0.46, 0], true),
            ("Wayfinding", "导向标牌", "signpost.right", "从大厅入口寻找方向提示。比较悬挂式指示牌和低层空间里的落地标牌。", [lift, lift * 1.8, -lift], true),
            ("CheckIn", "服务台与自助机", "person.crop.rectangle", "比较柜台、自助设备和电子屏的位置，找找排队区与通行区如何分开。", [-lift * 1.25, lift * 0.78, lift], true),
            ("Floor", "楼板", "square.stack.3d.down.right", "从俯视角比较大厅与指廊的宽度。楼板示意旅客活动的平面范围。", [0, -lift * 0.35, 0], true)
        ]
        return items.compactMap { name, label, symbol, detail, offset, inside in
            guard let parent = inside ? interior : shell, let node = find(name, in: parent) else { return nil }
            let bounds = node.visualBounds(relativeTo: terminal, excludeInactive: false)
            guard bounds.extents.x > 0, bounds.extents.z > 0 else { return nil }
            let pivot = group(terminal.name + "-" + name, on: parent)
            pivot.addChild(node, preservingWorldTransform: true)
            AtlasGeometry.partCollider(pivot, size: simd_max(bounds.extents, SIMD3(repeating: 0.01)), center: bounds.center)
            let span = max(bounds.extents.x, bounds.extents.y, bounds.extents.z)
            return AtlasPart(id: pivot.name, label: label, symbol: symbol, detail: detail, entity: pivot,
                             focus: bounds.center + [center.x, 0, center.y], focusDistance: max(0.21, span * 1.6),
                             explodeOffset: offset, interiorOnly: inside)
        }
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
