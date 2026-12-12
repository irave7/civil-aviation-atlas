import Foundation
#if CHECK_MAP_ALIGNMENT
import MapKit
#endif

@main
enum FlightSimulationChecks {
    static func main() {
        do {
            for wind: FlightSimulation.Wind in [
                .calm, .turbulence, .crosswind,
                .observed(knots: 26, directionDegrees: 120, airport: .arrival),
                .observed(knots: 45, airport: .departure)
            ] {
                try completeRoute(wind: wind)
            }
            try checkObservedWind(at: .departure)
            try checkObservedWind(at: .arrival)
            try checkShortRunway()
            try checkRunwayAndTaxiTrack()
            for span in [28.0, 35.8, 64.8, 79.75] {
                try checkAirframe(span: span)
            }
            print("Passed airframe, flare and ground-speed continuity checks on four wingspans.")
            #if CHECK_MAP_ALIGNMENT
            try checkMapAlignment()
            print("Passed runway centerline, missed approach, date-line and following camera checks.")
            #endif
            print("Passed complete flights, runway and taxiway progression, reverse thrust, wind, and debrief.")
            #if CHECK_TOUCH_MOVEMENT
            try checkTouchMovement()
            print("Passed two-finger zoom, three-finger separation, and lift-to-two isolation.")
            #endif
        } catch let failure as Failure {
            FileHandle.standardError.write(Data("\(failure.message)\n".utf8))
            exit(EXIT_FAILURE)
        } catch {
            FileHandle.standardError.write(Data("\(error)\n".utf8))
            exit(EXIT_FAILURE)
        }
    }

    private static func completeRoute(wind: FlightSimulation.Wind) throws {
        let distance = 10_770.0
        var flight = FlightSimulation(wingspanM: 64.8, runwayLengthM: 3_300,
                                      originElevationFt: 19, destinationElevationFt: 116,
                                      distanceKm: distance, departureRunwayHeading: 90,
                                      destinationRunwayHeading: 180, destinationRunwayLengthM: 3_050)
        flight.wind = wind
        flight.advance(by: 1)
        try require(flight.phase == .briefing && flight.progress == 0 && flight.altitude == 19,
                    "Briefing advanced the aircraft before start.")
        flight.start()
        for _ in 0..<5 { flight.advance(by: 1) }
        try require(flight.phase == .takeoff && flight.airspeed == 0 && flight.runwayUsed == 0,
                    "A parked aircraft moved without releasing its brake and applying thrust.")

        flight.applyRecommendedControls()
        flight.pitch = 0
        for _ in 0..<80 where flight.airspeed < flight.rotationSpeed { flight.advance(by: 0.25) }
        try require(flight.phase == .takeoff && flight.onGround && flight.airspeed >= flight.rotationSpeed,
                    "Takeoff bypassed the pitch gate, or could not reach its reference speed.")
        try require(flight.progress == 0, "Takeoff roll moved the route marker away from departure.")
        try advance(to: .climb, flight: &flight)
        try require(!flight.onGround && flight.progress < 100 / distance, "Climb started outside the departure area.")
        try advance(to: .cruise, flight: &flight)
        try require(!flight.gearDown && flight.flaps == .retracted, "Cruise bypassed its configuration checks.")
        try advance(to: .approach, flight: &flight)
        try require(flight.progress >= 1 - 135 / distance, "Descent started outside the arrival area.")

        for _ in 0..<320 {
            flight.applyRecommendedControls()
            flight.gearDown = false
            flight.advance(by: 0.25)
            if flight.phaseProgress == 1 { break }
        }
        try require(flight.phase == .approach && flight.phaseProgress == 1 && flight.verticalSpeed == 0,
                    "An approach with the gear up did not hold before final landing.")

        let missedAltitude = flight.altitude
        flight.goAround()
        flight.advance(by: 0.25)
        try require(flight.phase == .climb && flight.altitude >= missedAltitude && flight.progress > 0.98,
                    "Go-around did not stay near the arrival airport and climb.")
        try advance(to: .approach, flight: &flight)
        try advance(to: .landing, flight: &flight)
        try require(flight.progress >= 1 - 15 / distance && flight.progress < 1 && !flight.onGround,
                    "Final approach did not start within 15 km of arrival.")
        try advance(to: .arrived, flight: &flight)
        try require(flight.progress == 1 && flight.onGround && flight.airspeed <= 3,
                    "Arrival did not stop at its airport.")

        guard let summary = flight.summary else { throw Failure("Arrival omitted its debrief.") }
        try require(summary.takeoffRollM > 500 && summary.landingRollM > 100 && !summary.landingRunwayExceeded,
                    "Debrief omitted or misreported the runway rolls.")
        try require((summary.touchdownVerticalSpeed ?? 0) < 0 && (summary.landingSpeed ?? 0) >= 115,
                    "Debrief omitted the touchdown descent rate or landing speed.")
        try require(summary.peakSpeed >= 220 && summary.peakAltitude >= 32_000 && summary.goArounds == 1,
                    "Debrief omitted the cruise readings or the missed approach.")
        try require(summary.samples.first?.elapsed == 0 && summary.samples.last?.elapsed == summary.elapsed,
                    "Telemetry did not cover the full flight.")
        try require(summary.samples.count <= 120 && zip(summary.samples, summary.samples.dropFirst()).allSatisfy {
            $0.elapsed < $1.elapsed
        }, "Telemetry was unbounded or out of order.")
        flight.reset()
        try require(flight.phase == .briefing && flight.summary == nil && flight.brake
                    && flight.altitude == 19 && flight.wind == wind,
                    "Replay retained flight state or discarded the selected weather.")
    }

    private static func checkObservedWind(at airport: FlightSimulation.WindAirport) throws {
        var flight = FlightSimulation(runwayLengthM: 3_000, distanceKm: 700,
                                      departureRunwayHeading: 90, destinationRunwayHeading: 90)
        flight.wind = .observed(knots: 20, directionDegrees: 90, airport: airport)
        try require(flight.headwindKnots == (airport == .departure ? 20 : nil),
                    "Incorrect runway components at departure.")
        flight.start()
        try advance(to: .cruise, flight: &flight)
        try require(flight.headwindKnots == nil && flight.crosswindKnots == nil,
                    "An airport's ground wind was displayed in cruise.")
        try advance(to: .approach, flight: &flight)
        try require(flight.headwindKnots == (airport == .arrival ? 20 : nil),
                    "Incorrect runway components at arrival.")
        if airport == .arrival {
            try require(abs(flight.crosswindKnots ?? .infinity) < 1e-9, "Headwind was projected as a crosswind.")
            flight.wind = .observed(knots: 20, airport: .arrival)
            try require(flight.headwindKnots == nil && flight.crosswindKnots == nil,
                        "Runway wind components were invented without a reported direction.")
        }
    }

    private static func checkRunwayAndTaxiTrack() throws {
        func runway(at threshold: FlightGroundPose, entry: Double) -> FlightGroundRoute {
            let onAxis = threshold.displaced(by: entry, toward: threshold.heading)
            let junction = onAxis.displaced(by: 85, toward: 90)
            let apron = junction.displaced(by: 190, toward: 35)
            let connector = FlightGroundRoute.Connector(runwayDistanceM: entry, outwardPath: [onAxis, junction, apron])
            return FlightGroundRoute(threshold: threshold, runwayLengthM: 3_300, directionName: "01",
                                     recordedAxis: true, usesOpenStreetMapRunway: false, connectors: [connector])
        }

        let start = runway(at: FlightGroundPose(latitude: 31.20, longitude: 121.33, heading: 4), entry: 120)
        let end = runway(at: FlightGroundPose(latitude: 40.07, longitude: 116.59, heading: 355), entry: 1_100)
        var flight = FlightSimulation(wingspanM: 35.8, distanceKm: 1_076, departureGround: start, arrivalGround: end)
        flight.start()
        try require(flight.groundStage == .taxiOut && flight.groundTrack.count == 3 && flight.runwayTrack.count == 2,
                    "Departure did not use the selected taxiway and runway axis.")
        guard let parking = flight.groundPose else { throw Failure("The departure taxiway omitted its starting pose.") }
        flight.advance(by: 1)
        try require(flight.groundPose == parking && flight.taxiDistanceM == 0,
                    "Taxi started with brakes applied and no push.")
        flight.applyRecommendedControls()
        flight.advance(by: 1)
        try require(flight.groundPose != parking && flight.taxiDistanceM > 0 && flight.groundSpeedKnots <= 22,
                    "Taxi did not respond to low thrust and brake release.")

        for _ in 0..<600 where flight.groundStage == .taxiOut {
            flight.applyRecommendedControls()
            flight.advance(by: 0.1)
        }
        try require(flight.groundStage == .takeoffRoll && flight.groundPose == start.pose(onRunway: 120),
                    "Taxiway-to-runway transition moved away from the selected intersection.")
        try advance(to: .climb, flight: &flight)
        guard let liftoff = flight.departureAirStart else { throw Failure("The airborne route omitted its liftoff anchor.") }
        try require(liftoff.distance(to: start.pose(onRunway: 120 + flight.runwayUsed)) < 0.01 && flight.progress < 0.001,
                    "Ground and airborne positions jumped on liftoff.")
        try require(flight.arrivalAirEnd == end.touchdown && !flight.canUseReverseThrust,
                    "The arrival route does not end at touchdown or allowed airborne reverse thrust.")
        try advance(to: .landing, flight: &flight)
        for _ in 0..<600 where !flight.onGround {
            flight.applyRecommendedControls()
            flight.advance(by: 0.1)
        }
        try require(flight.groundStage == .landingRoll && flight.groundPose == end.touchdown,
                    "The initial ground position skipped the touchdown point.")
        flight.applyRecommendedControls()
        try require(flight.reverseThrust && flight.canUseReverseThrust, "Landing rollout did not allow reverse thrust.")
        var brakesOnly = flight
        brakesOnly.reverseThrust = false
        brakesOnly.advance(by: 1)
        flight.advance(by: 1)
        try require(flight.groundSpeedKnots < brakesOnly.groundSpeedKnots,
                    "Reverse thrust did not affect simulated deceleration.")

        for _ in 0..<240 where flight.groundStage == .landingRoll {
            flight.applyRecommendedControls()
            flight.advance(by: 0.25)
        }
        try require(flight.groundStage == .taxiIn && !flight.reverseThrust && flight.groundTrack.count > 2,
                    "Landing did not continue along a passable taxiway exit.")
        try advance(to: .arrived, flight: &flight)
        try require(flight.summary?.taxiOutM ?? 0 > 200 && flight.summary?.taxiInM ?? 0 > 200,
                    "The debrief discarded the simulated taxi distances.")
    }

    private static func checkShortRunway() throws {
        var flight = FlightSimulation(wingspanM: 79, runwayLengthM: 240, departureRunwayHeading: 90)
        flight.wind = .observed(knots: 12, directionDegrees: 180, airport: .departure)
        try require(abs(flight.headwindKnots ?? .infinity) < 1e-9 && abs((flight.crosswindKnots ?? 0) - 12) < 1e-9,
                    "Perpendicular weather was not projected entirely to the crosswind component.")
        flight.start()
        flight.applyRecommendedControls()
        for _ in 0..<60 { flight.advance(by: 1) }
        try require(flight.takeoffAborted && flight.phase == .takeoff && flight.progress == 0 && flight.summary == nil,
                    "The aircraft departed after exceeding the runway length.")
    }

    private static func checkAirframe(span: Double) throws {
        var flight = FlightSimulation(wingspanM: span, runwayLengthM: 3_400, originElevationFt: 56,
                                      destinationElevationFt: 1_320, distanceKm: 1_070)
        flight.start()
        let dt = 1.0 / 30
        var rotation = false, retracting = false, flare = false, spoilers = false, settled = false
        var rolloutStart: Double?
        var flareBegan: Double?
        var previous = flight
        for _ in 0..<9_000 where flight.phase != .arrived {
            flight.applyRecommendedControls()
            flight.advance(by: dt)
            try require(abs(flight.airframePitch - previous.airframePitch) <= 4.01 * dt,
                        "Fuselage attitude jumped between adjacent frames.")
            try require(abs(flight.gearExtension - previous.gearExtension) < dt / 4,
                        "Gear did not stay on the simulation clock.")
            try require(flight.progress >= previous.progress - 1e-9, "Flight moved backward along the map.")
            if flight.phase == .takeoff && flight.airframePitch > 1 { rotation = flight.onGround }
            if previous.phase == .takeoff && flight.phase == .climb {
                try require(rotation && flight.heightAboveField < 1 && flight.airframePitch >= 5,
                            "Departure skipped rotation or jumped vertically.")
            }
            if flight.phase == .climb && previous.phase == .climb && flight.heightAboveField < 98 {
                let along = (flight.progress - previous.progress) * 1_070_000
                let speed = (flight.groundSpeedKnots + previous.groundSpeedKnots) * 0.5
                try require(abs(along - speed * dt * 0.514_444) < 0.01, "Liftoff drifted from ground speed.")
            }
            if flight.phase == .climb && (0.2...0.8).contains(flight.gearExtension) { retracting = true }
            if flight.phase == .landing && !flight.onGround && flight.heightAboveField < 64 {
                flareBegan = flareBegan ?? flight.elapsed
                let traveled = (flight.progress - previous.progress) * 1_070_000
                try require(abs(traveled / dt - flight.groundSpeedKnots * 0.514_444) < 1,
                            "Flare speed diverged from the map.")
                flare = true
            }
            if flight.onGround && !previous.onGround {
                try require(flight.airframePitch >= 4 && flight.elapsed - (flareBegan ?? flight.elapsed) > 7,
                            "Touchdown skipped the flare or planted the nose early.")
                rolloutStart = flight.elapsed
            }
            if let touchdown = rolloutStart {
                if flight.spoilerExtension > 0.95 { spoilers = true }
                if flight.elapsed - touchdown > 2.5 && flight.airframePitch == 0 { settled = true }
            }
            previous = flight
        }
        try require(flight.phase == .arrived && retracting && flare && spoilers && settled,
                    "A flight omitted gear travel, flare, spoiler deployment or nose settling.")
        flight.reset()
        try require(flight.gearExtension == 1 && flight.spoilerExtension == 0 && flight.touchdownAge == nil,
                    "Restart left the landing mechanism deployed.")
    }

    #if CHECK_MAP_ALIGNMENT
    private static func checkMapAlignment() throws {
        for endpoints in [(31.2, 121.33, 40.07, 116.59), (35.5, 139.8, 33.94, -118.4),
                          (51.5, -0.46, 40.6, -73.8), (55.0, 179.85, 56.0, -177.9)] {
            let start = CLLocationCoordinate2D(latitude: endpoints.0, longitude: endpoints.1)
            let end = CLLocationCoordinate2D(latitude: endpoints.2, longitude: endpoints.3)
            let length = FlightSimulatorArc.angularDistance(start, end) * 6_371_000
            for course in [0.0, 90.0, 178.0, 270.0, 359.0] {
                let arc = FlightSimulatorArc(origin: start, destination: end, departureCourse: course, arrivalCourse: course)
                for distance in [0.0, 15, 345, 1_400, 4_900] {
                    for arrival in [false, true] {
                        let f = arrival ? 1 - distance / length : distance / length
                        let expected = FlightSimulatorArc.offset(from: arrival ? end : start, course: course,
                                                                 meters: arrival ? -distance : distance)
                        let offset = FlightSimulatorArc.angularDistance(arc.coordinate(at: f), expected) * 6_371_000
                        try require(offset < 0.01, "Air path missed the runway axis.")
                        let hover = arc.overflightCamera(at: f, ground: nil, height: distance/12)
                        try require(FlightSimulatorArc.angularDistance(hover.centerCoordinate, expected) < 1e-8 &&
                                    abs(FlightGroundPose.headingChange(from: hover.heading, to: course)) < 0.25 &&
                                    hover.pitch > 30 && hover.distance >= 1250, "Overflight view lost the runway axis.")
                        let camera = arc.followCamera(at: f, groundCoordinate: nil)
                        try require(FlightSimulatorArc.angularDistance(camera.centerCoordinate, expected) < 1e-8,
                                    "The following camera and the jet did not share the same point.")
                    }
                }
                let startOfClimb = 1 - 320 / length
                let rejoin = 1 - 31_000 / length
                let circuit = arc.rejoinTrack(from: startOfClimb, to: rejoin)
                try require(circuit.count > 3 && circuit.first == arc.pose(at: startOfClimb)
                            && circuit.last == arc.pose(at: rejoin),
                            "Missed approach teleported between the runway and arrival track.")
                let first = circuit[0], last = circuit[circuit.count - 1]
                let entry = first.course(to: circuit[1])
                let exit = circuit[circuit.count - 2].course(to: last)
                try require(abs(FlightGroundPose.headingChange(from: first.heading, to: entry)) < 0.1
                            && abs(FlightGroundPose.headingChange(from: exit, to: last.heading)) < 0.1,
                            "Missed approach reversed the aircraft heading.")
                for (a, b) in zip(circuit, circuit.dropFirst()) {
                    try require(a.distance(to: b).isFinite && a.distance(to: b) > 0,
                                "Invalid missed approach path segment.")
                }
                for section in arc.segments() {
                    for (a, b) in zip(section, section.dropFirst()) {
                        try require(abs(a.longitude - b.longitude) <= 180.0001, "Route crossed the world seam at \(a) to \(b) course \(course).")
                    }
                }
            }
        }
    }
    #endif

    private static func advance(to target: FlightSimulation.Phase, flight: inout FlightSimulation) throws {
        for _ in 0..<800 {
            if flight.phase == target { return }
            flight.applyRecommendedControls()
            flight.advance(by: 0.25)
            try require((0...1).contains(flight.progress) && (0...1).contains(flight.phaseProgress)
                        && flight.altitude.isFinite && flight.airspeed.isFinite,
                        "Simulation produced an invalid reading during \(flight.phase).")
            try require(!flight.takeoffAborted, "Unexpected runway abort en route to \(target).")
        }
        throw Failure("Timed out at \(flight.phase) while advancing to \(target).")
    }

    #if CHECK_TOUCH_MOVEMENT
    private static func checkTouchMovement() throws {
        var movement = ModelTouchMovement()
        let pair = [CGPoint(x: 0, y: -30), CGPoint(x: 0, y: 30)]
        movement.contactsChanged(pair)
        guard case .transform(let pan, let zoom)? = movement.move(pair.map { CGPoint(x: $0.x, y: $0.y * 1.5) }) else {
            throw Failure("A vertical two-finger spread did not zoom.")
        }
        try require(pan == .zero && zoom == 1.5, "Two-finger spread panned or changed component separation.")

        let triangle = pair + [CGPoint(x: 35, y: 0)]
        movement.contactsChanged(triangle)
        try require(movement.move(triangle.map { CGPoint(x: $0.x + 10, y: $0.y + 10) }) == nil,
                    "Rigid movement of three contacts split the model.")
        guard case .separation(let spread)? = movement.move(triangle.map { CGPoint(x: $0.x * 1.5, y: $0.y * 1.5) }),
              case .separation(let pinch)? = movement.move(triangle) else {
            throw Failure("Three-finger spread and pinch did not change separation.")
        }
        try require(spread > 1 && pinch < 1, "Three-finger separation direction was reversed.")
        movement.contactsChanged(pair)
        try require(movement.move([CGPoint(x: 0, y: -70), CGPoint(x: 0, y: 70)]) == nil,
                    "Lifting a third finger changed the camera zoom before a new gesture.")
    }
    #endif

    private struct Failure: Error {
        let message: String
        init(_ message: String) { self.message = message }
    }

    private static func require(_ condition: @autoclosure () -> Bool, _ message: String) throws {
        if !condition() { throw Failure(message) }
    }
}
