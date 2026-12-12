import CryptoKit
import Foundation
import zlib

/// Each record is an independent zlib stream. RealityKit only needs a file URL for the selected record.
struct BlenderAssetLibrary {
    struct Record: Decodable {
        let chunk, offset, packed, size: Int
        let sha256: String
    }
    struct Camera: Decodable {
        let x, y, z, distance: Float
    }
    struct Profile: Decodable {
        let id: String
        let length, span, ground, mainGearX: Float
        let seatCount, engineCount, deckCount, bodyAxles: Int
        let seatsByDeck: [Int]
        var bodyGearNames: [String] {
            guard bodyAxles > 0 else { return [] }
            return deckCount == 1 ? ["CenterGear"] : ["BodyGearL", "BodyGearR"]
        }
        let flapHinge, spoilerHinge: [Float]?
        let interiorCamera: Camera
        let upperInteriorCamera: Camera?
    }
    struct Index: Decodable {
        let entries: [String: Record]
        let profiles: [Profile]?
        let bays: [String: [Float]]?
        let extents: [String: [Float]]?
    }

    let index: Index
    let folder: URL
    let prefix: String
    private let cache: URL

    init?(_ prefix: String, folder: URL? = nil, cacheDirectory: URL? = nil) {
        let file = folder?.appendingPathComponent(prefix + "-Index.json")
            ?? Bundle.main.url(forResource: prefix + "-Index", withExtension: "json")
        guard let file, let data = try? Data(contentsOf: file),
              let index = try? JSONDecoder().decode(Index.self, from: data) else { return nil }
        self.index = index
        self.prefix = prefix
        self.folder = file.deletingLastPathComponent()
        self.cache = (cacheDirectory ?? URL.cachesDirectory)
            .appendingPathComponent("AtlasUSDZ", isDirectory: true)
    }

    func url(_ key: String) -> URL? {
        guard let entry = index.entries[key], (1...16_777_216).contains(entry.size),
              entry.offset >= 0, (1...25_165_824).contains(entry.packed),
              entry.sha256.count == 64, entry.sha256.allSatisfy(\.isHexDigit) else { return nil }
        do {
            let file = cache.appendingPathComponent(entry.sha256 + ".usdz")
            if let existing = try? Data(contentsOf: file, options: .mappedIfSafe),
               existing.count == entry.size, digest(existing) == entry.sha256 { return file }
            let path = folder.appendingPathComponent("\(prefix)-\(entry.chunk).bin")
            let handle = try FileHandle(forReadingFrom: path)
            defer { try? handle.close() }
            try handle.seek(toOffset: UInt64(entry.offset))
            guard let compressed = try handle.read(upToCount: entry.packed),
                  compressed.count == entry.packed else { return nil }
            var buffer = Data(count: entry.size)
            var count = uLongf(entry.size)
            let result = buffer.withUnsafeMutableBytes { output in
                compressed.withUnsafeBytes { input in
                    uncompress(output.bindMemory(to: Bytef.self).baseAddress, &count,
                               input.bindMemory(to: Bytef.self).baseAddress, uLong(entry.packed))
                }
            }
            guard result == Z_OK, count == entry.size, digest(buffer) == entry.sha256 else { return nil }
            try FileManager.default.createDirectory(at: cache, withIntermediateDirectories: true)
            try buffer.write(to: file, options: .atomic)
            return file
        } catch {
            return nil
        }
    }

    private func digest(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
}
