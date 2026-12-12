import simd

/// Geometry is authored in meters in both viewers. The catalogue scales its
/// finished meshes once, preserving the same proportions as the moving camera.
enum AirfieldConstruction {
    typealias Batch = AirfieldGeometry.BatchSet
    typealias Paint = AirfieldGeometry.Paint
    typealias Point = SIMD2<Float>

    /// A pavement marking has only an upper face. Batching these quads avoids thousands
    /// of hidden faces and hard seams under the wheels at each taxiway bend.
    static func stripe(_ a: Point, _ b: Point, y: Float, width: Float, paint: Paint, batch: Batch) {
        let delta = b - a
        let length = simd_length(delta)
        guard length > 0.001 else { return }
        let lateral = Point(-delta.y, delta.x) * (0.5 * width / length)
        face(a - lateral, a + lateral, b + lateral, b - lateral, y: y, paint: paint, batch: batch)
    }

    private static func face(_ a: Point, _ b: Point, _ c: Point, _ d: Point, y: Float, paint: Paint, batch: Batch) {
        batch.quad([a.x, y, a.y], [b.x, y, b.y], [c.x, y, c.y], [d.x, y, d.y], paint)
    }

    static func taxiway(_ points: [Point], width: Float, batch: Batch) {
        guard let first = points.first else { return }
        var unique = [first]
        for point in points.dropFirst() where simd_distance_squared(point, unique[unique.count - 1]) > 0.01 {
            unique.append(point)
        }
        guard unique.count > 1 else { return }
        // Match FlightTaxiPath's tangent arcs rather than putting a hard corner
        // in the centreline under a smoothly turning nose wheel.
        var path = [first]
        for i in 1..<(unique.count - 1) {
            let p = unique[i]
            let incoming = p - unique[i - 1], outgoing = unique[i + 1] - p
            let radius = min(22, min(simd_length(incoming), simd_length(outgoing)) * 0.45)
            let u = simd_normalize(incoming), v = simd_normalize(outgoing)
            let cosine = simd_dot(u, v)
            guard radius > 1, cosine > -0.9, cosine < 0.98 else {
                path.append(p)
                continue
            }
            for step in 0...4 {
                let t = Float(step) / 4
                let offset = v * (t * t) - u * ((1 - t) * (1 - t))
                path.append(p + offset * radius)
            }
        }
        path.append(unique[unique.count - 1])
        let normals = zip(path, path.dropFirst()).map { a, b in
            let direction = simd_normalize(b - a)
            return Point(-direction.y, direction.x)
        }
        var previous = normals[0]
        var nextLight: Float = 17
        for i in normals.indices {
            let a = path[i], b = path[i + 1]
            let next = normals[min(i + 1, normals.count - 1)]
            let bisector = normals[i] + next
            let miter = simd_dot(bisector, normals[i])
            let joint = miter > 0.5 ? bisector / miter : normals[i]
            func band(_ halfWidth: Float, y: Float, _ paint: Paint) {
                let start = previous * halfWidth, end = joint * halfWidth
                face(a - start, a + start, b + end, b - end, y: y, paint: paint, batch: batch)
            }
            band(width * 0.5 + 1.1, y: -0.18, .asphaltEdge)
            band(width * 0.5, y: -0.11, .taxiPavement)
            band(0.39, y: -0.084, .taxiBorder)
            band(0.18, y: -0.055, .taxiYellow)
            let length = simd_distance(a, b)
            while nextLight < length {
                let p = a + (b - a) * (nextLight / length)
                let direction = Point(normals[i].y, -normals[i].x) * 0.15
                stripe(p - direction, p + direction, y: -0.023, width: 0.32, paint: .taxiLamp, batch: batch)
                nextLight += 31
            }
            nextLight -= length
            previous = joint
        }
    }

    static func pave(from origin: Point, along: Point, length: Float,
                     width: Float, names: [String], batch: Batch,
                     markingLayer: Batch? = nil, displaced: [Float] = []) {
        guard length.isFinite, width.isFinite, length > 1, width > 1 else { return }
        let side = Point(-along.y, along.x)
        let marks = markingLayer ?? batch
        let raised = markingLayer != nil
        let level: Float = raised ? 3.9 : 0
        func point(_ distance: Float, _ offset: Float) -> Point { origin + along * distance + side * offset }
        func line(_ start: Float, _ end: Float, _ offset: Float, _ thickness: Float, _ y: Float, _ paint: Paint) {
            stripe(point(start, offset), point(end, offset), y: level + y, width: thickness,
                   paint: paint, batch: paint == .runwayWhite ? marks : batch)
        }
        if raised {
            let mid = point(length / 2, 0)
            batch.box([length, 3.6, width], [mid.x, 2.1, mid.y], .asphalt)
            batch.box([length, 1.2, width + min(12, width / 5)], [mid.x, 0.6, mid.y], .asphaltEdge)
        } else {
            for sign: Float in [-1, 1] {
                for index in 0..<4 {
                    line(-24, length + 24, sign * (width / 2 + 13 + Float(index) * 23), 12, -0.27, .mownGrass)
                }
            }
            line(0, length, 0, width + min(12, width / 5), -0.032, .asphaltEdge)
            line(0, length, 0, width, 0, .asphalt)
        }
        let paintHeight: Float = raised ? 0.38 : 0.042
        let thresholds = [0, 1].map { i in
            displaced.indices.contains(i) ? max(0, min(displaced[i], length * 0.19)) : 0
        }
        for sign: Float in [-1, 1] {
            line(0, length, sign * (width / 2 - 0.6), 0.55, paintHeight, .runwayWhite)
        }
        guard length > 180 else { return }
        for start in stride(from: thresholds[0] + 96, to: length - thresholds[1] - 96, by: 60) {
            line(start, min(start + 30, length - thresholds[1] - 96), 0, 0.85, paintHeight, .runwayWhite)
        }
        let keys = width >= 55 ? 8 : width >= 40 ? 6 : 4
        let spacing = width * 0.43 / Float(keys)
        for end in 0...1 {
            let sign: Float = end == 0 ? 1 : -1
            let start: Float = end == 0 ? thresholds[0] : length - thresholds[1]
            if thresholds[end] > 40 {
                for step in stride(from: Float(20), to: thresholds[end] - 14, by: 43) {
                    let tip = start - step * sign
                    line(tip - 22 * sign, tip, 0, 0.75, paintHeight, .runwayWhite)
                    for edge: Float in [-1, 1] {
                        stripe(point(tip - 8 * sign, edge * 2.3), point(tip, 0),
                               y: level + paintHeight, width: 0.8, paint: .runwayWhite, batch: marks)
                    }
                }
            }
            func mark(_ distance: Float, _ size: Float, _ offset: Float, _ span: Float) {
                line(start + sign * distance, start + sign * (distance + size), offset, span, paintHeight, .runwayWhite)
            }
            for index in 1...keys {
                let offset = Float(index) * spacing
                mark(7, 30, offset, spacing * 0.54)
                mark(7, 30, -offset, spacing * 0.54)
            }
            if end < names.count {
                runwayNumber(names[end], at: point(start + sign * 66, 0),
                             forward: along * sign, width: width, y: level + paintHeight, batch: marks)
            }
            guard length >= 1_500 else { continue }
            let aim = min(300, length * 0.15)
            for sideSign: Float in [-1, 1] {
                mark(aim, 33, sideSign * width * 0.27, width * 0.10)
                // Narrow rubber trails vary in length and density around each touchdown area.
                let track = min(5.6, width * 0.115)
                for n in 0..<8 {
                    let offset = track * (0.62 + Float(n) * 0.105)
                    let begin = aim * (0.55 + Float((n * 5) % 7) * 0.102)
                    let finish = min(length * 0.47, aim + 172 + Float((n * 11) % 9) * 40)
                    let shade: Paint = n == 3 || n == 5 ? .runwayRubber : .runwayTrack
                    line(start + sign * begin, start + sign * finish, sideSign * offset,
                         track * 0.095, raised ? 0.16 : 0.018, shade)
                }
                let zones: [(Float, Int)] = [(0.5, 3), (1.5, 2), (2, 2), (2.5, 1), (3, 1)]
                for (multiple, count) in zones {
                    let distance = aim * multiple
                    guard distance + 25 < length / 2 - thresholds[end] - 100 else { continue }
                    for i in 0..<count {
                        let offset = width * (0.238 + Float(i) * 0.058)
                        mark(distance, 22, sideSign * offset, width * 0.024)
                    }
                }
            }
        }
        guard length >= 800 else { return }
        let intervals = Int(ceil(length / 60))
        for i in 0...intervals {
            let distance = Float(i) * length / Float(intervals)
            for sign: Float in [-1, 1] {
                let p = point(distance, sign * (width / 2 + 1.3))
                let post: Float = raised ? 3.21 : 0.29
                batch.box([0.38, post, 0.38], [p.x, level + 0.235 - post / 2, p.y], .amber)
                batch.box([0.36, 0.13, 0.36], [p.x, level + 0.30, p.y], .runwayLamp)
            }
        }
    }

    /// Draw elongated, beveled stencil strokes in the runway's own coordinate system.
    private static func runwayNumber(_ name: String, at origin: Point, forward: Point, width: Float, y: Float, batch: Batch) {
        let digits = name.prefix(while: \.isNumber)
        guard (1...2).contains(digits.count), let number = Int(digits), (1...36).contains(number),
              ["", "L", "C", "R"].contains(String(name.dropFirst(digits.count))) else { return }
        let side = Point(-forward.y, forward.x)
        let scale = min(1, width / 32)
        func character(_ symbol: Character, _ lateral: Float, _ distance: Float) {
            let center = origin + (side * lateral + forward * distance) * scale
            func path(_ points: [Point]) {
                func projected(_ p: Point) -> Point { center + (side * p.x + forward * p.y) * scale }
                for (a, b) in zip(points, points.dropFirst()) {
                    let direction = simd_normalize(projected(b) - projected(a))
                    stripe(projected(a) - direction * 0.35 * scale, projected(b) + direction * 0.35 * scale,
                           y: y, width: 1.35 * scale, paint: .runwayWhite, batch: batch)
                }
            }
            let upper: [Point] = [[-2.5,0], [-2.5,6], [-1.5,7], [1.5,7], [2.5,6], [2.5,0]]
            let lower: [Point] = [[-2.5,0], [-2.5,-6], [-1.5,-7], [1.5,-7], [2.5,-6], [2.5,0]]
            switch symbol {
            case "0":
                path(upper)
                path(lower)
            case "1":
                path([[-1,5], [0,7], [0,-7]])
            case "2":
                path([[-2.5,4], [-2.5,6], [-1.5,7], [1.5,7], [2.5,6], [2.5,2], [-2.5,-4], [-2.5,-7], [2.5,-7]])
            case "3":
                path([[-2.5,7], [2.5,7], [-1,1], [1.5,1], [2.5,0], [2.5,-6], [1.5,-7], [-2.5,-7]])
            case "4":
                path([[1,7], [-2.5,-2], [2.5,-2]])
                path([[1,2], [1,-7]])
            case "5":
                path([[2.5,7], [-2.5,7], [-2.5,1], [1.5,1], [2.5,0], [2.5,-6], [1.5,-7], [-2.5,-7]])
            case "6":
                path([[1,7], [-2.5,0], [2.5,0]])
                path(lower)
            case "7":
                path([[-2.5,7], [2.5,7], [-1,-7]])
            case "8":
                path(upper)
                path([[-2.5,0], [2.5,0]])
                path(lower)
            case "9":
                path(upper)
                path([[-2.5,0], [2.5,0], [-1,-7]])
            case "L":
                path([[-2.5,7], [-2.5,-7], [2.5,-7]])
            case "C":
                path([[2.5,5], [2.5,6], [1.5,7], [-1.5,7], [-2.5,6], [-2.5,-6], [-1.5,-7], [1.5,-7], [2.5,-6], [2.5,-5]])
            case "R":
                path(upper)
                path([[-2.5,-7], [-2.5,0], [2.5,0]])
                path([[-1,0], [2.5,-7]])
            default: break
            }
        }
        for (i, digit) in digits.enumerated() {
            character(digit, (Float(i) - Float(digits.count - 1) / 2) * 9, 0)
        }
        if let suffix = name.last, "LCR".contains(suffix) { character(suffix, 0, -19) }
    }

    enum Facade { case service, hangar, terminal, tower }

    static func structure(_ points: [Point], height: Float, facade: Facade, batch: Batch) {
        guard points.count >= 3 else { return }
        let glass = facade == .terminal || facade == .tower
        batch.flatPolygon(points, y: height, paint: glass ? .roofWhite : .roofCool)
        // Orient each edge with the same winding, so windows, piers and eaves face out.
        let edges = zip(points, points.dropFirst() + [points[0]])
        let area = edges.reduce(Float(0)) { sum, edge in
            let a = edge.0 - points[0], b = edge.1 - points[0]
            return sum + a.x * b.y - a.y * b.x
        }
        for (first, second) in edges {
            let (a, b) = area > 0 ? (second, first) : (first, second)
            let length = simd_distance(a, b)
            guard length > 0.01 else { continue }
            let tangent = (b - a) / length
            let outer = Point(-tangent.y, tangent.x)
            func panel(_ from: Point, _ to: Point, base: Float, top: Float, depth: Float, paint: Paint) {
                let left = from + outer * depth, right = to + outer * depth
                batch.quad([left.x, base, left.y], [right.x, base, right.y],
                           [right.x, top, right.y], [left.x, top, left.y], paint)
            }
            panel(a, b, base: -0.3, top: height, depth: 0, paint: .buildingWall)
            if glass {
                let sill = height * (facade == .tower ? 0.68 : 0.30)
                panel(a, b, base: sill, top: height * 0.91, depth: 0.16, paint: .terminalGlass)
                panel(a, b, base: height * 0.91, top: height, depth: 0.16, paint: .deepSteel)
                batch.line([a.x, height, a.y], [b.x, height, b.y], width: 2.4, height: 0.56, .roofWhite)
                let bays = min(72, Int(length / 5))
                if bays > 1 {
                    for bay in 1..<bays {
                        let p = a + (b - a) * (Float(bay) / Float(bays))
                        let pier = tangent * (bay.isMultiple(of: 3) ? 0.34 : 0.14)
                        panel(p - pier, p + pier, base: sill, top: height * 0.92, depth: 0.27, paint: .concreteTrim)
                    }
                }
                if facade == .terminal {
                    panel(a, b, base: height * 0.58, top: height * 0.62, depth: 0.30, paint: .steel)
                    panel(a, b, base: 0, top: sill * 0.84, depth: 0.10, paint: .deepSteel)
                }
            } else if facade == .hangar, length > 20 {
                let margin = tangent * (length * 0.1)
                panel(a + margin, b - margin, base: 0, top: height * 0.78, depth: 0.22, paint: .steel)
                panel(a + margin, b - margin, base: height * 0.64, top: height * 0.73, depth: 0.31, paint: .deepSteel)
                let panels = min(14, max(2, Int(length / 7)))
                for i in 0...panels {
                    let p = a + margin + tangent * (length * 0.8 * Float(i) / Float(panels))
                    panel(p - tangent * 0.13, p + tangent * 0.13, base: 0, top: height * 0.79,
                          depth: 0.36, paint: .roofWhite)
                }
                batch.line([a.x, height, a.y], [b.x, height, b.y], width: 1.4, height: 0.52, .roofSeam)
            } else if length > 15, height > 5 {
                panel(a, b, base: height * 0.63, top: height * 0.78, depth: 0.12, paint: .deepSteel)
                if length > 35 {
                    let inset = tangent * 3
                    panel(a + inset, a + 3 * inset, base: 0, top: min(4, height * 0.52), depth: 0.13, paint: .roofCool)
                }
            }
        }
    }

    /// Project the plan on its longest wall. Pair crossings on each slice to keep
    /// structural bays inside concave piers, including the gaps between wings.
    static func hall(_ points: [Point], height: Float, facade: Facade, shell: Batch,
                     interior: Batch? = nil, section: Batch? = nil) {
        guard points.count >= 3, height >= 4, facade == .terminal || facade == .hangar else { return }
        let edges = zip(points, points.dropFirst() + [points[0]])
        guard let base = edges.max(by: { simd_distance_squared($0.0, $0.1) < simd_distance_squared($1.0, $1.1) }),
              simd_distance(base.0, base.1) > 1 else { return }
        let along = simd_normalize(base.1 - base.0)
        let across = Point(-along.y, along.x)
        let plan = points.map { Point(simd_dot($0 - base.0, along), simd_dot($0 - base.0, across)) }
        let offsets = plan.map(\.x)
        guard let left = offsets.min(), let right = offsets.max(), right - left >= 8 else { return }
        if let interior, let section {
            interior.flatPolygon(points, y: 0.6, paint: .polishedFloor)
            // A horizontal cut exposes the frame while retaining the perimeter.
            let cut = height * 0.42
            for (a, b) in edges {
                section.quad([a.x, 0, a.y], [b.x, 0, b.y], [b.x, cut, b.y], [a.x, cut, a.y],
                             .terminalGlass, twoSided: true)
                section.line([a.x, cut, a.y], [b.x, cut, b.y], width: 0.94, height: 0.42, .amber)
            }
        }
        let count = min(42, max(1, Int((right - left) / 14)))
        let spacing = (right - left) / Float(count)
        let boundary = Array(zip(plan, plan.dropFirst() + [plan[0]]))
        var remaining = 90
        for row in 0..<count {
            let x = left + (Float(row) + 0.5) * spacing
            var hits: [Float] = []
            for (a, b) in boundary where (a.x > x) != (b.x > x) {
                hits.append(a.y + (b.y - a.y) * ((x - a.x) / (b.x - a.x)))
            }
            hits.sort()
            func point(_ y: Float, _ z: Float) -> SIMD3<Float> {
                let p = base.0 + along * x + across * z
                return [p.x, y, p.y]
            }
            for index in stride(from: 1, to: hits.count, by: 2) {
                let low = hits[index - 1] + 2
                let high = hits[index] - 2
                guard high - low > 4 else { continue }
                guard remaining > 0 else { return }
                remaining -= 1
                let skylight = facade == .terminal && row.isMultiple(of: 2)
                shell.line(point(height + 0.13, low), point(height + 0.13, high),
                           width: skylight ? 3 : 0.54, height: 0.28, .roofSeam)
                if skylight {
                    shell.line(point(height + 0.36, low + 0.5), point(height + 0.36, high - 0.5),
                               width: 2.26, height: 0.21, .skylight)
                }
                guard let interior else { continue }
                let beam = height * 0.89
                interior.line(point(beam, low), point(beam, high), width: 0.65, height: 0.82, .steel)
                let bays = facade == .hangar ? 1 : min(10, max(1, Int((high - low) / 23)))
                for i in 0...bays {
                    let z = low + (high - low) * Float(i) / Float(bays)
                    interior.line(point(0.6, z), point(beam, z), width: 0.84, height: 0.84, .deepSteel)
                    let inset: Float = min((high - low) / 6, height * 0.19)
                    for sign: Float in [-1, 1] where z + sign * inset >= low && z + sign * inset <= high {
                        interior.line(point(beam - inset, z), point(beam, z + sign * inset),
                                      width: 0.40, height: 0.40, .steel)
                    }
                }
            }
        }
    }

    static func tower(_ p: Point, height: Float, batch: Batch) {
        let radius = min(1, height / 32)
        func ring(_ lower: Float, _ upper: Float, _ bottom: Float, _ top: Float, _ paint: Paint) {
            batch.taper(y1: height * lower, y2: height * upper, radius1: radius * bottom, radius2: radius * top,
                        segments: 14, paint: paint, center: p)
        }
        ring(0, 0.75, 4.7, 3.2, .concreteTrim)
        ring(0.75, 0.81, 3.2, 7, .steel)
        ring(0.81, 0.85, 7.6, 7.6, .roofWhite)
        ring(0.85, 0.97, 6.6, 8.1, .terminalGlass)
        ring(0.97, 1, 8.7, 7, .roofWhite)
        for i in 0..<14 {
            let angle = Float(i) * .pi * 2 / 14
            let direction = Point(cos(angle), sin(angle)) * radius
            func point(_ fraction: Float, _ distance: Float) -> SIMD3<Float> {
                let q = p + direction * distance
                return [q.x, height * fraction, q.y]
            }
            batch.line(point(0.85, 6.65), point(0.97, 8.15), width: 0.24, height: 0.24, .deepSteel)
            if i.isMultiple(of: 2) {
                batch.line(point(0.06, 4.6), point(0.75, 3.25), width: 0.35, height: 0.35, .roofCool)
            }
        }
        batch.box([0.4, 3, 0.4], [p.x, height + 1.5, p.y], .steel)
        batch.box([0.65, 0.4, 0.65], [p.x, height + 3, p.y], .signalRed)
    }
}
