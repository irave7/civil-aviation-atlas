import RealityKit
import SwiftUI
import UIKit

@MainActor
struct FlightExplorationAircraft: View {
    let profile: AircraftProfile
    let livery: AircraftLivery
    let progress: Double
    let pitch: Double
    var bank: Double = 0
    let gearDown: Bool
    let gear: Float
    let flap: Float
    let spoiler: Float
    let fan: Float
    let clock: Double
    let angle: FlightChaseCamera
    var detailed = true
    var showsBackdrop = true
    var altitudeMeters: Double?
    var field: FlightAirfieldFrame?
    var reliefFrame: FlightReliefFrame?
    var cockpit = false
    var followZoom: CGFloat = 1
    var separateSource = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.colorSchemeContrast) private var contrast

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var scene: ExplorationAircraftScene?
    @State private var drawableRevision = 0
    @State private var settledViewport = CGSize.zero
    @State private var loadedField: (id: String, scenery: FlightAirfieldScenery)?

    @State private var relief: FlightReliefSurface?
    @State private var satelliteMix = 0.0
    private var requestedAnchor: FlightReliefAnchor? {
        guard let reliefFrame, field != nil || showsBackdrop || reliefFrame.forceTerrain || satelliteMix < 1 else { return nil }
        return reliefFrame.anchor(field: field)
    }

    // During a tile change, keep the old mesh in its own coordinate system
    // until the new one is ready. Never drag the ground along with the jet.
    private var visibleSurface: FlightReliefSurface? {
        guard let relief, let reliefFrame,
              relief.anchor.center.distance(to: reliefFrame.pose) < relief.anchor.retentionRadius else { return nil }
        return relief
    }
    private var terrainWeight: Double {
        let weight = field?.visibility ?? 0
        guard reliefFrame != nil else { return weight }
        let t = min(1, max(0, ((altitudeMeters ?? 0) - 145) / 590))
        return 1 - satelliteMix * (1 - weight * (1 - t*t*(3 - 2*t)))
    }
    private var modelKey: String { "\(profile.id)|\(livery.id)|\(detailed)" }
    private var scenery: FlightAirfieldScenery? { loadedField?.id == field?.sceneID ? loadedField?.scenery : nil }
    private var fraction: Double { min(1, max(0, progress)) }
    private var sourceDescription: String? {
        if field != nil && terrainWeight > 0.02 {
            return (scenery?.label ?? "三维机场") + (visibleSurface?.local == true ? " · 地形重建" : "")
        }
        if !showsBackdrop { return "Apple 地图 · 卫星地形" }
        return visibleSurface == nil ? "模拟景观" : "离线三维地形 · NOAA / NASA"
    }

    var body: some View {
        VStack(spacing: 0) {
            canvas
                .contentShape(.accessibility, Rectangle())
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("飞行三维画面")
                .accessibilityIdentifier("simulator-exterior-canvas")
            if separateSource, let sourceDescription {
                let palette = AtlasPalette(scheme, contrast: contrast)
                Text(sourceDescription)
                    .font(AtlasTypography.font(.caption2, weight: .medium))
                    .foregroundStyle(palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, 4)
                    .padding(.horizontal, 10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(palette.surface)
                    .accessibilityIdentifier("simulator-airfield-source")
            }
        }
        .clipped()
        .contentShape(.accessibility, Rectangle())
        .accessibilityElement(children: .contain)
        .accessibilityLabel(["三维飞行外观", profile.displayName, livery.name,
                             field == nil ? nil : "三维机场", sourceDescription].compactMap { $0 }.joined(separator: "，"))
        .accessibilityValue(scene?.modelKey == modelKey && (field == nil || scenery != nil)
                            ? (gearDown ? "起落架放下" : "起落架收起") : "正在载入三维模型")
        .accessibilityIdentifier("exploration-aircraft-3d")
        .task(id: showsBackdrop) {
            // RealityKit writes are immediate. Advance the ground blend explicitly
            // and retain the outgoing terrain even if a render callback arrives mid-turn.
            let start = satelliteMix, end = showsBackdrop ? 0.0 : 1.0
            guard start != end else { return }
            let clock = ContinuousClock()
            let begin = clock.now
            while !Task.isCancelled {
                let delta = begin.duration(to: clock.now).components
                let seconds = Double(delta.seconds) + Double(delta.attoseconds) / 1e18
                let t = min(1, seconds / 0.65)
                satelliteMix = start + (end - start) * t * t * (3 - 2 * t)
                if t >= 1 { break }
                do { try await clock.sleep(for: .milliseconds(25)) } catch { return }
            }
        }
        .task(id: requestedAnchor) {
            guard let anchor = requestedAnchor, let atlas = FlightReliefAtlas.shared else {
                relief = nil
                return
            }
            if relief?.anchor == anchor { return }
            let work = Task.detached(priority: .userInitiated) { () -> (FlightReliefMesh, CGImage)? in
                guard let grid = FlightReliefMesh(anchor: anchor, atlas: atlas),
                      let image = FlightReliefFinish.render(grid) else { return nil }
                return (grid,image)
            }
            let result = await withTaskCancellationHandler { await work.value } onCancel: { work.cancel() }
            guard !Task.isCancelled, let (grid,image) = result,
                  let model = FlightReliefSurface(grid, image: image) else { return }
            relief = model
        }
        .task(id: field?.sceneID) {
            guard let field else {
                loadedField = nil
                return
            }
            await Task.yield()
            guard !Task.isCancelled else { return }
            loadedField = (field.sceneID, FlightAirfieldScenery(airport: field.airport, runway: field.runway, route: field.route))
        }
        .task(id: modelKey) {
            guard scene?.modelKey != modelKey, let cabin = profile.configurations.first else { return }
            await Task.yield()
            guard !Task.isCancelled else { return }
            scene = ExplorationAircraftScene(
                modelKey: modelKey,
                model: AircraftModels.makeFlightExterior(aircraft: profile, configuration: cabin, livery: livery, detailed: detailed),
                length: Float(profile.lengthM), span: Float(profile.wingspanM)
            )
        }
    }


    private var canvas: some View {
        GeometryReader { geometry in
            let aspect = Float(geometry.size.width / max(1, geometry.size.height))
            // On a compact phone the side-by-side layout is wider than the portrait
            // canvas. Keep a continuous render surface across this breakpoint, even
            // when a paused RealityView holds the last drawable through rotation.
            // The camera uses vertical FOV, so center-cropping preserves the visible
            // aircraft scale. Only the visible width participates in framing.
            let drawableWidth = UIDevice.current.userInterfaceIdiom == .phone
                ? max(600, geometry.size.width) : geometry.size.width
            let drift = reduceMotion ? 0.5 : fraction
            let altitude = altitudeMeters.map { $0.isFinite ? max(0, $0) : 0 }
            ZStack {
                if showsBackdrop && visibleSurface == nil && (field?.visibility ?? 0) < 1 {
                    ExplorationAircraftBackdrop(progress: drift, altitudeMeters: altitude ?? 7_500 * sin(.pi * fraction))
                }
                if field != nil || visibleSurface != nil {
                    LinearGradient(colors: [Color(sceneryHex: 0x5085A8), Color(sceneryHex: 0xD0DBCF)],
                                   startPoint: .top, endPoint: .bottom)
                        .opacity(terrainWeight)
                        .accessibilityHidden(true)
                }
                if let scene, scene.modelKey == modelKey {
                    RealityView { content in
                        content.camera = .virtual
                        content.renderingEffects.motionBlur = .disabled
                        content.add(scene.world)
                        pose(scene, progress: altitude == nil ? drift : 0.5, aspect: aspect)
                    } update: { _ in
                        pose(scene, progress: altitude == nil ? drift : 0.5, aspect: aspect)
                    }
                    .id("\(modelKey)|\(drawableRevision)")
                    .accessibilityHidden(true)
                    .frame(width: drawableWidth, height: geometry.size.height)
                    .frame(width: geometry.size.width, height: geometry.size.height)
                    .clipped()
                    .transaction { $0.animation = nil }
                    .task(id: geometry.size) {
                        // A paused RealityView may retain a drawable with the pre-rotation
                        // pixel size. Rebind just the renderer after the window settles.
                        // The same aircraft, terrain, camera and flight state stay alive.
                        let size = geometry.size
                        let before = scene.poseTime
                        guard size.width > 0, size.height > 0 else { return }
                        if settledViewport == .zero { settledViewport = size; return }
                        do { try await Task.sleep(for: .milliseconds(320)) } catch { return }
                        guard !Task.isCancelled else { return }
                        let old = settledViewport
                        settledViewport = size
                        if before == scene.poseTime && (abs(old.width - size.width) > 1 || abs(old.height - size.height) > 1) {
                            drawableRevision &+= 1
                        }
                        scene.refreshProjection()
                    }
                } else {
                    ProgressView().tint(.white)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .overlay(alignment: .bottomLeading) {
                if !cockpit, !separateSource, let sourceDescription {
                    Text(sourceDescription)
                        .font(AtlasTypography.font(.caption2, weight: .medium))
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 5)
                        .background(.black.opacity(0.66), in: .capsule)
                        .padding(.horizontal, 8)
                        .padding(.bottom, showsBackdrop || terrainWeight > 0.98 ? 6 : 28)
                        .accessibilityIdentifier("simulator-airfield-source")
                }
            }
        }
        .clipped()
    }

    private func pose(_ scene: ExplorationAircraftScene, progress: Double, aspect: Float) {
        scene.pose(progress: progress, pitch: pitch, bank: bank, gear: gear, flap: flap, spoiler: spoiler,
                   fan: fan, clock: reduceMotion ? 0 : clock, angle: angle, aspect: aspect,
                   field: field, scenery: scenery, surface: visibleSurface, frame: reliefFrame,
                   terrainWeight: Float(terrainWeight), cockpit: cockpit, zoom: Float(followZoom))
    }
}

@MainActor
private final class ExplorationAircraftScene {
    let modelKey: String
    private(set) var poseTime = 0.0
    let world = Entity()

    private let camera = PerspectiveCamera()
    private let aircraft: Entity
    private let exterior: FlightAircraftExterior
    private let length: Float
    private let span: Float
    private weak var installedSite: Entity?
    private weak var installedTerrain: Entity?
    private var opacity: Float = 1
    private let framingCorners: [SIMD3<Float>]
    private static let fieldOfView: Float = 34

    init(modelKey: String, model: FlightAircraftExterior, length: Float, span: Float) {
        self.modelKey = modelKey
        self.length = length
        self.span = span
        aircraft = model.root
        // Cache each component's bounds once. Its far corners carry the current aircraft's real dimensions.
        framingCorners = model.root.children.flatMap { part in
            let box = part.visualBounds(relativeTo: model.root)
            return [box.min.x, box.max.x].flatMap { x in
                [box.min.y, box.max.y].flatMap { y in [box.min.z, box.max.z].map { SIMD3(x, y, $0) } }
            }
        }
        exterior = model
        refreshProjection()
        world.addChild(camera)
        world.addChild(aircraft)
        addLight(from: [-160, 320, -240], intensity: 2_450,
                 color: UIColor(red: 1, green: 0.95, blue: 0.87, alpha: 1), castsShadow: true)
        addLight(from: [4, 3, -5], intensity: 1_300, color: UIColor(red: 0.68, green: 0.84, blue: 1, alpha: 1))
        addLight(from: [-2, 5, 5], intensity: 1_650, color: UIColor(red: 0.69, green: 0.96, blue: 1, alpha: 1))
    }

    func refreshProjection() {
        camera.camera = PerspectiveCameraComponent(
            near: 0.3, far: 108_000, fieldOfViewInDegrees: Self.fieldOfView,
            fieldOfViewOrientation: .vertical
        )
    }

    func pose(progress: Double, pitch: Double, bank: Double, gear: Float, flap: Float, spoiler: Float,
              fan: Float, clock: Double, angle: FlightChaseCamera, aspect: Float, field: FlightAirfieldFrame?,
              scenery: FlightAirfieldScenery?, surface: FlightReliefSurface?, frame: FlightReliefFrame?,
              terrainWeight: Float, cockpit: Bool, zoom: Float) {
        poseTime = clock
        if installedSite !== scenery?.root {
            installedSite?.removeFromParent()
            if let scenery { world.addChild(scenery.root) }
            installedSite = scenery?.root
            opacity = 1
        }
        if installedTerrain !== surface?.entity {
            installedTerrain?.removeFromParent()
            if let surface { world.addChild(surface.entity) }
            installedTerrain = surface?.entity
        }
        let travel = Float(progress)
        let extent = max(length, span)
        aircraft.position = [length * (0.095 - travel * 0.19), extent * sin(.pi * travel) * 0.085, 0]
        let radians = Float(min(25, max(-25, pitch))) * Float.pi / 180
        let bankRadians = Float(bank) * Float.pi / 180
        aircraft.orientation = simd_quatf(angle: -radians, axis: [0, 0, 1])
            * simd_quatf(angle: bankRadians, axis: [1, 0, 0])
        exterior.update(gear: gear, flap: flap, spoiler: spoiler, fan: fan, clock: clock)

        aircraft.isEnabled = !cockpit
        if frame != nil { aircraft.position = .zero }
        let contact = aircraft.orientation.act(exterior.mainContact)
        let matchesField = surface?.anchor.airport != nil && surface?.anchor.airport == field?.airport.id
        scenery?.fallback.isEnabled = !matchesField
        if let surface, let frame {
            let terrain = surface.entity
            let heading = matchesField ? (field?.heading ?? 0) : Float(frame.pose.heading)
            let rotation = simd_quatf(angle: (heading + 90) * .pi / 180, axis: [0, 1, 0])
            let loc = surface.anchor.offset(to: frame.pose)
            let relative = SIMD3<Float>(loc.x, Float(frame.altitudeMSL) - surface.anchor.datum, loc.y)
            let point = matchesField ? (field?.position ?? relative) : relative
            terrain.orientation = rotation
            terrain.position = rotation.act(-point) + [0, contact.y, 0]
            terrain.components.set(OpacityComponent(opacity: terrainWeight))
        }
        if let field, let site = installedSite {
            // Keep the camera in aircraft coordinates and apply the inverse heading to the entire site.
            let inverseHeading = simd_quatf(angle: (field.heading + 90) * .pi / 180, axis: [0, 1, 0])
            site.orientation = inverseHeading
            // Let the nose rise around the main bogies. Do not bury the rear wheels during rotation.
            site.position = inverseHeading.act(-field.position) + [0, contact.y, 0]
            aircraft.position = .zero
            let weight = min(terrainWeight, Float(field.visibility))
            if abs(weight - opacity) > 0.01 || (weight == 1 && weight != opacity) {
                site.components.set(OpacityComponent(opacity: weight))
                opacity = weight
            }
        }
        if cockpit {
            let eye = aircraft.orientation.act(SIMD3<Float>(-length * 0.39, max(1.1, length * 0.04), 0))
            let forward = aircraft.orientation.act(SIMD3<Float>(-1, -0.035, 0))
            camera.look(at: eye + forward * 100, from: eye,
                        upVector: aircraft.orientation.act([0, 1, 0]), relativeTo: world)
            return
        }
        let azimuth = Float(angle.azimuth) * .pi / 180
        let elevation = Float(angle.elevation) * .pi / 180
        let direction = SIMD3<Float>(cos(azimuth) * cos(elevation), sin(elevation), sin(azimuth) * cos(elevation))
        let right = simd_normalize(simd_cross([0, 1, 0], direction))
        let up = simd_cross(direction, right)
        let target = aircraft.position + SIMD3<Float>(0, extent * 0.04, 0)
        // Fit wing, body, tail and gear bounds inside the actual camera frustum. The nearest point
        // matters during rotation and banking. Only the camera moves, including while zooming.
        let typeWeight = pow(min(2, max(0.45, extent / 40)), 0.10)
        let coverage = min(0.82, max(0.46, 0.68 * typeWeight * zoom))
        let vertical = tan(Self.fieldOfView * .pi / 360) * coverage
        let horizontal = vertical * max(0.1, aspect)
        var distance = extent * 0.60
        for corner in framingCorners {
            let offset = aircraft.orientation.act(corner) + aircraft.position - target
            let front = simd_dot(offset, direction)
            distance = max(distance, front + abs(simd_dot(offset, right)) / horizontal,
                           front + abs(simd_dot(offset, up)) / vertical)
        }
        camera.look(at: target, from: target + direction * distance, relativeTo: world)
    }

    private func addLight(from position: SIMD3<Float>, intensity: Float, color: UIColor, castsShadow: Bool = false) {
        let light = DirectionalLight()
        light.light.color = color
        light.light.intensity = intensity
        if castsShadow {
            light.shadow = .init(shadowProjection: .fixed(zNear: 10, zFar: 900, orthographicScale: max(length, span) * 2),
                                 depthBias: 1)
        }
        light.look(at: .zero, from: position, relativeTo: nil)
        world.addChild(light)
    }
}

private struct ExplorationAircraftBackdrop: View {
    let progress: Double
    let altitudeMeters: Double

    var body: some View {
        Canvas(opaque: true, rendersAsynchronously: true) { context, size in
            let altitude = min(1, altitudeMeters / 9_000)
            let horizon = size.height * (0.42 + altitude * 0.21)
            context.fill(Path(CGRect(origin: .zero, size: size)), with: .linearGradient(
                Self.horizonSky, startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)
            ))
            let haze = CGRect(x: 0, y: max(0, horizon - size.height * 0.075),
                              width: size.width, height: size.height * 0.23)
            context.fill(Path(haze), with: .linearGradient(
                Gradient(colors: [.white.opacity(0.01), .white.opacity(0.29), .white.opacity(0.01)]),
                startPoint: haze.origin, endPoint: CGPoint(x: 0, y: haze.maxY)
            ))
            drawClouds(context, size: size, opacity: 0.32 + altitude * 0.68,
                       skyline: horizon + altitude * size.height * 0.15)
        }
        .accessibilityHidden(true)
    }

    private static let horizonSky = Gradient(colors: [0x1D4F85, 0x609BC4, 0xD2E1DA, 0x628C9D].map(Color.init(sceneryHex:)))

    private func drawClouds(_ context: GraphicsContext, size: CGSize, opacity: Double, skyline: CGFloat) {
        guard opacity > 0.015 else { return }
        for cloud in Self.clouds {
            let x = (cloud.x - progress * cloud.speed) * size.width
            let y = cloud.y * skyline
            let width = cloud.width * size.width
            let height = cloud.height * size.height
            var layer = Path()
            layer.addEllipse(in: CGRect(x: x + width * 0.10, y: y + height * 0.27, width: width * 0.72, height: height * 0.66))
            layer.addEllipse(in: CGRect(x: x + width * 0.28, y: y, width: width * 0.35, height: height * 0.91))
            layer.addEllipse(in: CGRect(x: x + width * 0.53, y: y + height * 0.06, width: width * 0.38, height: height * 0.86))
            context.fill(layer, with: .radialGradient(
                Gradient(colors: [.white.opacity(opacity * cloud.opacity), .white.opacity(0.015)]),
                center: CGPoint(x: x + width * 0.51, y: y + height * 0.48),
                startRadius: min(width, height) * 0.17, endRadius: max(width, height) * 0.46
            ))
        }
    }

    private static let clouds: [(x: Double, y: Double, width: Double, height: Double, speed: Double, opacity: Double)] = [
        (0.18, 0.20, 0.20, 0.045, 0.16, 0.43),
        (0.67, 0.31, 0.31, 0.052, 0.20, 0.51),
        (0.36, 0.69, 0.43, 0.054, 0.30, 0.55),
        (0.85, 0.59, 0.34, 0.042, 0.35, 0.58),
        (0.09, 0.87, 0.46, 0.071, 0.48, 0.48)
    ]
}

private extension Color {
    init(sceneryHex hex: UInt32) {
        self.init(red: Double((hex >> 16) & 0xff) / 255,
                  green: Double((hex >> 8) & 0xff) / 255,
                  blue: Double(hex & 0xff) / 255)
    }
}
