import RealityKit
import UIKit

/// Assets are exported offline. Keep the on-device renderer independent of Blender.
@MainActor
enum BlenderResources {
    private static let prototypes = NSCache<NSString, Entity>()

    private static let fleet = BlenderAssetLibrary("BlenderAircraft")
    private static func specification(_ id: String) -> BlenderAssetLibrary.Profile? {
        fleet?.index.profiles?.first { $0.id == id }
    }

    private static func copy(_ library: BlenderAssetLibrary?, _ name: String) -> Entity? {
        guard let library else { return nil }
        let key = (library.prefix + "/" + name) as NSString
        if let cached = prototypes.object(forKey: key) { return cached.clone(recursive: true) }
        guard let path = library.url(name), let entity = try? Entity.load(contentsOf: path) else { return nil }
        prototypes.countLimit = 24
        prototypes.totalCostLimit = 16 * 1_048_576
        prototypes.setObject(entity, forKey: key, cost: library.index.entries[name]?.size ?? 0)
        return entity.clone(recursive: true)
    }

    #if !MAINLAND_DISTRIBUTION
    private static let sites = BlenderAssetLibrary("BlenderSite")

    static func interiorView(_ feature: AirportSitePlan.Feature, airport: String, elevation: Float, height: Float) -> AtlasInteriorView? {
        guard let bay = sites?.index.bays?["\(airport)-\(feature.id)"], bay.count == 2 else { return nil }
        let unit = AirportSiteCatalog.metersPerUnit
        let center = feature.bounds.center
        let point = SIMD3<Float>(center.x + bay[0] / unit, elevation + 1.25 / unit, center.y + bay[1] / unit)
        // Prefer an eye-level view that remains inside a narrow or angled concourse.
        let top = elevation + max(2.8 / unit, height * 0.75)
        for distance: Float in [15, 12, 9] {
            for azimuth: Float in [0.58, -0.64, 1.45, -1.35, 2.54, -2.4, 3.12, 0] {
                let view = AtlasInteriorView(title: "近看候机区", target: point, azimuth: azimuth,
                                             elevation: 0.115, distance: distance / unit,
                                             footprint: feature.points, ceiling: top)
                let vector = SIMD3<Float>(sin(azimuth), 0.115, cos(azimuth)) * view.distance
                if view.encloses(point + vector) && view.encloses(point + vector * 0.5) { return view }
            }
        }
        return AtlasInteriorView(title: "近看候机区", target: point, azimuth: 0.58, elevation: 0.20, distance: 12 / unit)
    }

    /// USDZ curtain walls are thin surfaces. Keep their inner faces visible at passenger height.
    private static func exposeInteriorFaces(_ entity: Entity) {
        if var component = entity.components[ModelComponent.self] {
            for index in component.materials.indices {
                if var material = component.materials[index] as? PhysicallyBasedMaterial {
                    material.faceCulling = .none
                    component.materials[index] = material
                }
            }
            entity.components.set(component)
        }
        for child in entity.children { exposeInteriorFaces(child) }
    }

    static func terminal(_ feature: AirportSitePlan.Feature, airport: String,
                         metersPerUnit: Float, elevation: Float, inside: Bool = false) -> Entity? {
        let prefix = inside ? "Inside-" : ""
        guard feature.source.kind == .terminal,
              let scene = copy(sites, "\(prefix)\(airport)-\(feature.id)") else { return nil }
        let bounds = scene.visualBounds(relativeTo: nil)
        let expected = feature.bounds.size * AirportSiteCatalog.metersPerUnit
        guard expected.x > 0, expected.y > 0, bounds.extents.y > 0,
              (0.65...1.2).contains(bounds.extents.x / expected.x),
              (0.65...1.2).contains(bounds.extents.z / expected.y) else { return nil }
        if !inside && metersPerUnit == AirportSiteCatalog.metersPerUnit { exposeInteriorFaces(scene) }
        let mount = Entity()
        mount.name = "Blender-\(airport)-\(feature.id)"
        mount.addChild(scene)
        mount.scale = SIMD3(repeating: 1 / metersPerUnit)
        mount.position.y = elevation - bounds.min.y / metersPerUnit
        return mount
    }
    #endif

    static func hasAircraft(_ id: String) -> Bool {
        specification(id) != nil && fleet?.index.entries[id] != nil
    }

    static func aircraft(_ profile: AircraftProfile, palette: AircraftLivery.Palette) -> Entity? {
        guard let spec = specification(profile.id), let scene = copy(fleet, profile.id) else { return nil }
        let box = scene.visualBounds(relativeTo: nil)
        guard (0.90...1.10).contains(box.extents.x / Float(profile.lengthM)),
              (0.90...1.10).contains(box.extents.z / Float(profile.wingspanM)),
              box.min.y < -0.5, box.max.y > 1 else { return nil }
        let root = Entity()
        root.name = "BlenderAircraft-" + profile.id
        // USD import may wrap the object hierarchy in a Z-up to Y-up conversion.
        // Reparent preserving world transforms before computing pivots in meter space.
        let names = ["Fuselage", "WingL", "WingR", "EngineL", "EngineR", "Tail", "NoseGear",
                     "MainGearL", "MainGearR", "FlapsL", "FlapsR", "SpoilersL", "SpoilersR",
                     "RotorL", "RotorR", "Windows", "Doors", "LowerHold", "Interior", "Cockpit"]
        // Lift dependent nodes first, so all pivots stay in the same metre coordinate system.
        var dependent: [String] = []
        if spec.deckCount == 2 { dependent += ["UpperInterior", "UpperCabinLiner"] }
        dependent += spec.bodyGearNames
        if spec.engineCount == 4 { dependent += ["RotorOuterL", "RotorOuterR", "EngineOuterL", "EngineOuterR"] }
        for nodeName in dependent + names.reversed() {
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
        guard let spec = specification(profile.id), let root = aircraft(profile, palette: livery.palette) else { return nil }
        for name in ["LowerHold", "Interior", "Cockpit", "CabinRoof", "CabinLiner", "FuselageSection", "UpperInterior", "UpperCabinLiner"] { root.findEntity(named: name)?.removeFromParent() }
        let landingGear = Entity()
        root.addChild(landingGear)
        for name in ["NoseGear", "MainGearL", "MainGearR"] + spec.bodyGearNames {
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
            if spec.engineCount == 4 {
                guard let outer = root.findEntity(named: "EngineOuter" + side),
                      let disk = root.findEntity(named: "RotorOuter" + side) else { return nil }
                outer.addChild(disk, preservingWorldTransform: true)
                disk.name = "flight-fan"
            }
            for bank in ["Flaps", "Spoilers"] {
                guard let part = root.findEntity(named: bank + side) else { return nil }
                // Rotate in each aircraft's swept hinge frame, including wing dihedral.
                // Reverse the right axis after mirroring so both trailing edges drop.
                let mount = Entity()
                let fit = bank == "Flaps" ? spec.flapHinge : spec.spoilerHinge
                if let fit, fit.count == 6 {
                    let sign: Float = side == "L" ? 1 : -1
                    mount.position = [fit[0], fit[1], fit[2] * sign]
                    let axis = SIMD3<Float>(fit[3] * sign, fit[4] * sign, fit[5])
                    mount.orientation = simd_quatf(from: [0, 0, 1], to: simd_normalize(axis))
                } else {
                    mount.position = part.position(relativeTo: root)
                }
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
        return FlightAircraftExterior(root: root, flaps: flaps, landingGear: landingGear, length: Float(profile.lengthM), mainGearX: spec.mainGearX)
    }

    static func studyModel(_ profile: AircraftProfile, livery: AircraftLivery) -> AtlasModel? {
        guard let spec = specification(profile.id), let source = aircraft(profile, palette: livery.palette) else { return nil }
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
        func buildCabin(upper: Bool, camera: BlenderAssetLibrary.Camera) -> AtlasPart {
            let node = group([upper ? "UpperInterior" : "Interior"], on: interior)
            let seats = spec.seatsByDeck[upper ? 1 : 0]
            let level = upper ? "上层客舱" : spec.deckCount == 2 ? "主层客舱" : "客舱"
            let aisle = abs(camera.z) > 0.5 ? "双通道" : "单通道"
            var part = component(node, upper ? "cabin-upper" : "cabin", level,
                                 "\(aisle)布局，本层示意 \(seats) 席。可沿过道观察座椅、行李架与舷窗的相对位置。",
                                 upper ? [0, 5.6, -3] : [0, 2.5, 2], "seat.fill")
            let lining = group([upper ? "UpperCabinLiner" : "CabinLiner"], on: node)
            lining.isEnabled = false
            part.interiorView = AtlasInteriorView(title: "近看" + level + "过道", target: [camera.x, camera.y, camera.z],
                                                  azimuth: .pi / 2, elevation: 0.045, distance: camera.distance, lining: lining)
            part.interiorOnly = true
            return part
        }
        let cabin = buildCabin(upper: false, camera: spec.interiorCamera)
        let upper = spec.upperInteriorCamera.map { buildCabin(upper: true, camera: $0) }
        var deck = component(group(["Cockpit"], on: interior), "cockpit", "驾驶舱",
                             "观察驾驶座、仪表台和前风挡的相对位置。", [-3, 2, 0], "gauge.with.dots.needle.50percent")
        deck.interiorOnly = true
        var hold = component(group(["LowerHold"], on: interior), "cargo", "下层货舱",
                             "客舱地板下方是行李装载区。拆开机身，观察地板桁架、行李和舱段隔板如何利用弧形空间。",
                             [0, -3, 1], "shippingbox")
        hold.interiorOnly = true
        let roof = group(["CabinRoof"], on: body)
        roof.name = "cabin-ceiling"
        var fuselage = component(body, "fuselage", "机身", "切换内部查看客舱与驾驶舱，透视可同时观察座舱和机体外形。",
                                 [0, 0, 0], children: [deck, cabin] + (upper.map { [$0] } ?? []) + [hold])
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
            for bank in (spec.engineCount == 4 ? ["", "Outer"] : [""]) {
                let id = "engine-" + key + (bank.isEmpty ? "" : "-outer")
                let engine = group(["Engine" + bank + suffix], on: root)
                let fan = component(group(["Rotor" + bank + suffix], on: engine), id + "-fan", "进气风扇",
                                    "从进气口观察轮毂与叶片，比较叶尖和叶根的形状。", [-2, 0, 0], "fanblades.fill")
                let location = spec.engineCount == 4 ? (bank.isEmpty ? "内侧" : "外侧") : ""
                parts.append(component(engine, id, label + location + "发动机", "可独立查看进气风扇、短舱和尾喷口。",
                                       [0, -2, side * (bank.isEmpty ? 3 : 6)], "fanblades.fill", children: [fan]))
            }
        }
        parts.append(component(group(["Tail"], on: root), "tail", "尾翼", "观察垂直安定面与水平安定面的布局。",
                               [4, 1, 0], "paperplane.fill"))
        let gear = group([], on: root)
        var gearNames = [("NoseGear", "nose-gear", "前起落架"), ("MainGearL", "main-gear-left", "左主起落架"),
                      ("MainGearR", "main-gear-right", "右主起落架")]
        if spec.bodyGearNames.contains("CenterGear") {
            gearNames.append(("CenterGear", "center-gear", "中央机身起落架"))
        } else if !spec.bodyGearNames.isEmpty {
            gearNames += [("BodyGearL", "body-gear-left", "左机身起落架"), ("BodyGearR", "body-gear-right", "右机身起落架")]
        }
        let trucks = gearNames.map { name, id, label in
            component(group([name], on: gear), id, label, "比较机轮、轮轴及上方支柱的相对位置。", [0, -1, 0], "circle.circle")
        }
        parts.append(component(gear, "landing-gear", "起落架", "前轮负责地面转向，主轮在着陆时先接地。",
                               [0, -3, 0], "gearshape.2.fill", children: trucks))
        return AtlasModel(root: root, parts: parts, overviewTarget: [0, 0.8, 0],
                          overviewDistance: Float(max(profile.wingspanM, profile.lengthM)) * 1.48, metersPerUnit: 1,
                          sourceNote: "Blender 分件重建 · 依据公开外形尺寸绘制。客舱布局、结构和涂装为示意，非实测。", stageGroundY: floor)
    }
}
