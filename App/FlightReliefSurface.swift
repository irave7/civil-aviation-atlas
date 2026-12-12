import RealityKit
import UIKit

/// Convert a background-generated tile into just one opaque, mipmapped mesh.
@MainActor
final class FlightReliefSurface {
    let anchor: FlightReliefAnchor
    let entity: ModelEntity
    let local: Bool

    init?(_ surface: FlightReliefMesh, image: CGImage) {
        anchor = surface.anchor
        local = surface.hasLocalElevations
        guard let map = try? TextureResource(image: image,
                        options: .init(semantic: .color, mipmapsMode: .allocateAndGenerateAll)) else { return nil }
        var geometry = MeshDescriptor(name: "flight-relief")
        geometry.positions = MeshBuffers.Positions(surface.positions)
        geometry.textureCoordinates = MeshBuffers.TextureCoordinates(surface.uv)
        geometry.primitives = .triangles(surface.indices)
        guard let mesh = try? MeshResource.generate(from: [geometry]) else { return nil }
        var material = UnlitMaterial()
        material.color = .init(tint: .white, texture: .init(map))
        entity = ModelEntity(mesh: mesh, materials: [material])
        entity.name = "flight-relief"
    }
}

struct FlightReliefFrame {
    let pose: FlightGroundPose
    let altitudeMSL: Double
    let forceTerrain: Bool
    let fieldFeet: Int?
    let pageScale: Double

    func anchor(field: FlightAirfieldFrame?) -> FlightReliefAnchor {
        guard let field else { return .region(at: pose, scale: pageScale) }
        let airport = field.airport
        let origin = FlightGroundPose(airport: airport)
        var radius: Float = 1550
        for runway in AirportSiteCatalog.runways(for: airport) {
            for end in runway.ends {
                radius = max(radius, simd_length(end) * AirportSiteCatalog.metersPerUnit + 650)
            }
        }
        if let route = field.route {
            radius = max(radius, Float(max(origin.distance(to: route.threshold),origin.distance(to: route.runwayExit))) + 650)
        }
        return FlightReliefAnchor(center: origin, airport: airport.id,
                                  datum: Float(fieldFeet ?? 0) * 0.3048, padRadius: radius)
    }
}
