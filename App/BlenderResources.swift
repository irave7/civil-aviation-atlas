import RealityKit
import UIKit

/// Assets are exported offline. Keep the on-device renderer independent of Blender.
@MainActor
enum BlenderResources {
    private static let prototypes = NSCache<NSString, Entity>()

    private static func url(_ name: String) -> URL? {
        Bundle.main.url(forResource: name, withExtension: "usdz")
            ?? Bundle.main.url(forResource: name, withExtension: "usdz", subdirectory: "Resources")
    }

    private static func copy(_ name: String) -> Entity? {
        let key = name as NSString
        if let cached = prototypes.object(forKey: key) { return cached.clone(recursive: true) }
        guard let path = url(name), let entity = try? Entity.load(contentsOf: path) else { return nil }
        prototypes.countLimit = 12
        prototypes.setObject(entity, forKey: key)
        return entity.clone(recursive: true)
    }

    #if !MAINLAND_DISTRIBUTION
    private static let bays: [String: [Float]] = {
        guard let file = Bundle.main.url(forResource: "BlenderSite-Bays", withExtension: "json"),
              let data = try? Data(contentsOf: file),
              let points = try? JSONDecoder().decode([String: [Float]].self, from: data) else { return [:] }
        return points
    }()

    static func interiorView(_ feature: AirportSitePlan.Feature, airport: String, elevation: Float) -> AtlasInteriorView? {
        guard let bay = bays["\(airport)-\(feature.id)"], bay.count == 2 else { return nil }
        let unit = AirportSiteCatalog.metersPerUnit
        let center = feature.bounds.center
        let point = SIMD3<Float>(center.x + bay[0] / unit, elevation + 1.25 / unit, center.y + bay[1] / unit)
        return AtlasInteriorView(title: "近看候机区", target: point, azimuth: 0.58, elevation: 0.20, distance: 22 / unit)
    }

    static func duplicate(_ id: String, at airport: String) -> Bool {
        airport == "SIN" && id == "w744653030" && url("BlenderSite-SIN-w26561741") != nil
    }

    static func terminal(_ feature: AirportSitePlan.Feature, airport: String,
                         metersPerUnit: Float, elevation: Float, inside: Bool = false) -> Entity? {
        let prefix = inside ? "BlenderSite-Inside-" : "BlenderSite-"
        guard feature.source.kind == .terminal,
              let scene = copy("\(prefix)\(airport)-\(feature.id)") else { return nil }
        let bounds = scene.visualBounds(relativeTo: nil)
        let expected = feature.bounds.size * AirportSiteCatalog.metersPerUnit
        guard expected.x > 0, expected.y > 0, bounds.extents.y > 0,
              (0.65...1.2).contains(bounds.extents.x / expected.x),
              (0.65...1.2).contains(bounds.extents.z / expected.y) else { return nil }
        let mount = Entity()
        mount.name = "Blender-\(airport)-\(feature.id)"
        mount.addChild(scene)
        mount.scale = SIMD3(repeating: 1 / metersPerUnit)
        mount.position.y = elevation - bounds.min.y / metersPerUnit
        return mount
    }
    #endif

    private static func aircraftName(_ id: String) -> String? {
        switch id {
        case "c919": "BlenderAircraft-C919"
        case "a320neo": "BlenderAircraft-A320neo"
        case "b737-max8": "BlenderAircraft-B737-8"
        default: nil
        }
    }

    static func hasAircraft(_ id: String) -> Bool {
        guard let name = aircraftName(id) else { return false }
        return url(name) != nil
    }

    static func aircraft(_ profile: AircraftProfile, palette: AircraftLivery.Palette) -> Entity? {
        guard let name = aircraftName(profile.id), let scene = copy(name) else { return nil }
        let box = scene.visualBounds(relativeTo: nil)
        guard (0.90...1.10).contains(box.extents.x / Float(profile.lengthM)),
              (0.90...1.10).contains(box.extents.z / Float(profile.wingspanM)),
              box.min.y < -0.5, box.max.y > 1 else { return nil }
        let root = Entity()
        root.name = name
        // USD import may wrap the object hierarchy in a Z-up to Y-up conversion.
        // Reparent preserving world transforms before computing pivots in meter space.
        let names = ["Fuselage", "WingL", "WingR", "EngineL", "EngineR", "Tail", "NoseGear",
                     "MainGearL", "MainGearR", "FlapsL", "FlapsR", "SpoilersL", "SpoilersR",
                     "RotorL", "RotorR", "Windows", "Doors", "Interior", "Cockpit"]
        for nodeName in names.reversed() {
            guard let node = scene.findEntity(named: nodeName) else { return nil }
            root.addChild(node, preservingWorldTransform: true)
        }
        for name in ["CabinRoof", "CabinLiner", "FuselageSection"] {
            if let layer = scene.findEntity(named: name) { root.addChild(layer, preservingWorldTransform: true) }
        }
        paint(root, palette: palette)
        return root
    }

    private static func paint(_ entity: Entity, palette: AircraftLivery.Palette) {
        if var component = entity.components[ModelComponent.self] {
            var changed = false
            for index in component.materials.indices {
                guard var material = component.materials[index] as? PhysicallyBasedMaterial else { continue }
                let key = (material.name ?? "") + entity.name
                let color: UIColor
                if key.contains("AtlasSecondary") { color = palette.primaryUIColor }
                else if key.contains("AtlasPrimary") { color = palette.bodyUIColor }
                else if key.contains("AtlasNacelle") { color = palette.pattern == .wideBelly ? palette.primaryUIColor : palette.bodyUIColor }
                else if key.contains("AtlasAccent") { color = palette.accentUIColor }
                else if key.contains("AtlasBody") { color = palette.bodyUIColor }
                else { continue }
                material.baseColor = .init(tint: color)
                component.materials[index] = material
                changed = true
            }
            if changed { entity.components.set(component) }
        }
        for child in entity.children { paint(child, palette: palette) }
    }


    static func exterior(_ profile: AircraftProfile, livery: AircraftLivery) -> FlightAircraftExterior? {
        guard let root = aircraft(profile, palette: livery.palette) else { return nil }
        for name in ["Interior", "Cockpit", "CabinRoof", "CabinLiner", "FuselageSection"] { root.findEntity(named: name)?.removeFromParent() }
        let landingGear = Entity()
        root.addChild(landingGear)
        for name in ["NoseGear", "MainGearL", "MainGearR"] {
            guard let truck = root.findEntity(named: name) else { return nil }
            landingGear.addChild(truck, preservingWorldTransform: true)
        }
        var flaps: [Entity] = []
        for side in ["L", "R"] {
            guard let wing = root.findEntity(named: "Wing" + side),
                  let rotor = root.findEntity(named: "Rotor" + side),
                  let nacelle = root.findEntity(named: "Engine" + side) else { return nil }
            nacelle.addChild(rotor, preservingWorldTransform: true)
            rotor.name = "flight-fan"
            for bank in ["Flaps", "Spoilers"] {
                guard let part = root.findEntity(named: bank + side) else { return nil }
                // The exported origin is on the leading hinge. Keep a world-aligned mount
                // so the animation axis is unaffected by Blender's coordinate conversion.
                let mount = Entity()
                mount.position = part.position(relativeTo: root)
                root.addChild(mount)
                mount.addChild(part, preservingWorldTransform: true)
                if bank == "Flaps" {
                    flaps.append(mount)
                } else {
                    wing.addChild(mount, preservingWorldTransform: true)
                    mount.name = "lift-dump-0"
                }
            }
        }
        return FlightAircraftExterior(root: root, flaps: flaps, landingGear: landingGear, length: Float(profile.lengthM))
    }

    static func studyModel(_ profile: AircraftProfile, livery: AircraftLivery) -> AtlasModel? {
        guard let source = aircraft(profile, palette: livery.palette) else { return nil }
        let root = Entity()
        let floor = source.visualBounds(relativeTo: nil).min.y
        func group(_ names: [String], on parent: Entity) -> Entity {
            let layer = Entity()
            parent.addChild(layer)
            for name in names {
                if let node = source.findEntity(named: name) { layer.addChild(node, preservingWorldTransform: true) }
            }
            return layer
        }
        func component(_ entity: Entity, _ id: String, _ label: String, _ text: String, _ offset: SIMD3<Float>,
                       _ symbol: String = "airplane", children: [AtlasPart] = []) -> AtlasPart {
            entity.name = "study-" + id
            let box = entity.visualBounds(relativeTo: root)
            let size = box.extents
            let distance = max(3, max(size.x, size.y, size.z) * 1.65)
            AtlasGeometry.partCollider(entity, size: simd_max(size, SIMD3(repeating: 0.14)), center: box.center)
            return AtlasPart(id: id, label: label, symbol: symbol, detail: text, entity: entity, focus: box.center,
                             focusDistance: distance, explodeOffset: offset, children: children)
        }

        let body = group([], on: root)
        let skin = group(["Fuselage", "Windows", "Doors"], on: body)
        let interior = group([], on: body)
        var cabin = component(group(["Interior"], on: interior), "cabin", "客舱",
                              "从过道、座椅与舷窗的相对位置观察单通道布局。座椅数量为示意。", [0, 2.5, 2], "seat.fill")
        var deck = component(group(["Cockpit"], on: interior), "cockpit", "驾驶舱",
                             "观察驾驶座、仪表台和前风挡的相对位置。", [-3, 2, 0], "gauge.with.dots.needle.50percent")
        // Keep the walls and ceiling out of the overhead interior and cutaway views.
        let lining = group(["CabinLiner"], on: cabin.entity)
        lining.isEnabled = false
        cabin.interiorView = AtlasInteriorView(title: "近看客舱过道", target: [-4.8, 0.6, 0],
                                              azimuth: .pi / 2, elevation: 0.045, distance: 5.5, lining: lining)
        cabin.interiorOnly = true
        deck.interiorOnly = true
        let roof = group(["CabinRoof"], on: body)
        roof.name = "cabin-ceiling"
        var fuselage = component(body, "fuselage", "机身", "切换内部查看客舱与驾驶舱，透视可同时观察座舱和机体外形。",
                                 [0, 0, 0], children: [deck, cabin])
        fuselage.shell = skin
        // With the shell lifted, select the roof separately when present.
        if !roof.children.isEmpty {
            var ceiling = component(roof, "cabin-roof", "客舱顶棚", "观察行李架与座椅、过道的相对位置。", [0, 2.8, 0])
            ceiling.interiorOnly = true
            interior.addChild(roof, preservingWorldTransform: true)
            fuselage.children.append(ceiling)
        }
        fuselage.interior = interior
        if source.findEntity(named: "FuselageSection") != nil {
            let cut = group(["FuselageSection"], on: body)
            cut.isEnabled = false
            fuselage.section = cut
        }
        interior.isEnabled = false
        var parts = [fuselage]
        for (suffix, key, label, side) in [("L", "left", "左", Float(1)), ("R", "right", "右", Float(-1))] {
            let wing = group(["Wing" + suffix], on: root)
            let base = "wing-" + key
            let flap = component(group(["Flaps" + suffix], on: wing), base + "-flaps", "内侧襟翼",
                                 "位于机翼后缘，起飞和着陆时改变翼型。", [2, -1, side])
            let spoilers = component(group(["Spoilers" + suffix], on: wing), base + "-spoilers", "扰流板",
                                     "接地后抬起，减小升力，让轮胎更有效地制动。", [0, 1.8, side])
            parts.append(component(wing, base, label + "机翼", "对比机翼上表面的扰流板和后缘襟翼。",
                                   [0, 0, side * 5], children: [flap, spoilers]))
            let engine = group(["Engine" + suffix], on: root)
            let fan = component(group(["Rotor" + suffix], on: engine), "engine-" + key + "-fan", "进气风扇",
                                "从进气口观察轮毂与叶片，比较叶尖和叶根的形状。", [-2, 0, 0], "fanblades.fill")
            parts.append(component(engine, "engine-" + key, label + "发动机", "可独立查看进气风扇、短舱和尾喷口。",
                                   [0, -2, side * 3], "fanblades.fill", children: [fan]))
        }
        parts.append(component(group(["Tail"], on: root), "tail", "尾翼", "观察垂直安定面与水平安定面的布局。",
                               [4, 1, 0], "paperplane.fill"))
        let gear = group([], on: root)
        let trucks = [("NoseGear", "nose-gear", "前起落架"), ("MainGearL", "main-gear-left", "左主起落架"),
                      ("MainGearR", "main-gear-right", "右主起落架")].map { name, id, label in
            component(group([name], on: gear), id, label, "比较机轮、轮轴及上方支柱的相对位置。", [0, -1, 0], "circle.circle")
        }
        parts.append(component(gear, "landing-gear", "起落架", "前轮负责地面转向，主轮在着陆时先接地。",
                               [0, -3, 0], "gearshape.2.fill", children: trucks))
        return AtlasModel(root: root, parts: parts, overviewTarget: [0, 0.8, 0],
                          overviewDistance: Float(max(profile.wingspanM, profile.lengthM)) * 1.48, metersPerUnit: 1,
                          sourceNote: "Blender 分件重建 · 依据公开外形尺寸绘制。客舱布局、结构和涂装为示意，非实测。", stageGroundY: floor)
    }
}
