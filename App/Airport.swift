import Foundation

struct AtlasSource: Codable, Identifiable, Hashable {
    let title: String
    let url: String
    var detail: String? = nil
    var id: String { url + title }
}

struct Runway: Codable, Identifiable, Hashable {
    let id: String
    let lengthM: Double
    let widthM: Double?
    let heading: Double?
    let lat: Double?
    let lon: Double?
    let surface: String?
    let status: String?
}

struct AirportTerminal: Codable, Identifiable, Hashable {
    let name: String
    let description: String
    var id: String { name }
}

struct Airport: Codable, Identifiable, Hashable {
    let id: String
    let iata: String
    let icao: String
    let name: String
    let city: String
    let country: String
    private let latitude: Double?
    private let longitude: Double?
    let elevationFt: Int?
    let runways: [Runway]?
    let terminals: [AirportTerminal]?
    let description: String?
    let opened: String?
    let sources: [AtlasSource]?
    let featured: Bool?
    let localizedName: String?
    let localizedCity: String?
    let localizedNameAliases: [String]?
    let localizedNameSource: String?
    let countryCode: String?
    let type: String?
    let scheduledService: Bool?
    let civilUse: String?
    let publicAccess: String?
    let operatingStatus: String?

    private enum CodingKeys: String, CodingKey {
        case id, iata, icao, name, city, country
        case latitude = "lat"
        case longitude = "lon"
        case elevationFt, runways, terminals, description, opened, sources, featured
        case localizedName, localizedCity, localizedNameAliases, localizedNameSource
        case countryCode, type, scheduledService, civilUse, publicAccess, operatingStatus
    }

    var hasCoordinates: Bool { latitude != nil && longitude != nil }
    var lat: Double { latitude ?? .nan }
    var lon: Double { longitude ?? .nan }
    var displayName: String { localizedName ?? name }
    var displayCity: String { localizedCity ?? (city.isEmpty ? country : city) }
    var displayCode: String { iata.isEmpty ? (icao.isEmpty ? id : icao) : iata }
    var nameSearchTerms: [String] {
        [iata, icao, id, displayName, name, displayCity, city, country, countryCode ?? ""] + (localizedNameAliases ?? [])
    }
    var hasDetailedModel: Bool { id == "HKG" }
    var hasBasicModel: Bool { AirportSiteCatalog.hasRunways(for: self) }
    var hasSiteModel: Bool { AirportSiteCatalog.hasBuildings(for: self) }
    var modelLabel: String {
        if let note = AirportSiteCatalog.terminalNote(id) { return note }
        if hasDetailedModel || AirportSiteCatalog.terminalKind(id) != nil { return "外观与内部" }
        if hasSiteModel {
            return AirportSiteCatalog.hasSurfaceLayout(for: self) ? "机场外部模型" : "建筑外观"
        }
        if hasBasicModel { return "跑道模型" }
        return AirportSiteCatalog.hasTerrain(for: self) ? "场址地形" : "机场场址"
    }
}
