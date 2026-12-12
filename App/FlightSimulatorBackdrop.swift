import SwiftUI

#if !MAINLAND_DISTRIBUTION || MAINLAND_APPROVED_MAPS
import MapKit
import UIKit
#endif

@MainActor
struct FlightSimulatorBackdrop: View {
    enum Viewpoint: Equatable {
        case cockpit, exterior(FlightChaseCamera)
    }

    let pose: FlightGroundPose
    let heightMeters: Double
    let viewpoint: Viewpoint
    let onReady: (Bool) -> Void

    var body: some View {
        #if !MAINLAND_DISTRIBUTION || MAINLAND_APPROVED_MAPS
        if DistributionPolicy.mapsAvailable, CLLocationCoordinate2DIsValid(pose.coordinate), pose.heading.isFinite {
            FlightSimulatorTerrainMap(pose: pose, heightMeters: heightMeters, viewpoint: viewpoint, onReady: onReady)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .accessibilityIdentifier("simulator-terrain-map")
        }
        #else
        Color.clear
        #endif
    }
}

#if !MAINLAND_DISTRIBUTION || MAINLAND_APPROVED_MAPS
@MainActor
private struct FlightSimulatorTerrainMap: UIViewRepresentable {
    let pose: FlightGroundPose
    let heightMeters: Double
    let viewpoint: FlightSimulatorBackdrop.Viewpoint
    let onReady: (Bool) -> Void


    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> MKMapView {
        let map = MKMapView()
        map.preferredConfiguration = MKImageryMapConfiguration(elevationStyle: .realistic)
        map.isPitchEnabled = true
        map.isRotateEnabled = true
        map.isScrollEnabled = false
        map.isZoomEnabled = false
        map.showsCompass = false
        map.showsScale = false
        map.delegate = context.coordinator
        context.coordinator.update(frame, on: map, onReady: onReady)
        return map
    }

    func updateUIView(_ map: MKMapView, context: Context) {
        context.coordinator.update(frame, on: map, onReady: onReady)
    }

    static func dismantleUIView(_ map: MKMapView, coordinator: Coordinator) {
        coordinator.stop()
        map.delegate = nil
    }

    private var frame: TerrainFrame {
        TerrainFrame(pose: pose, heightMeters: heightMeters, viewpoint: viewpoint)
    }

    fileprivate struct TerrainFrame {
        let center: CLLocationCoordinate2D
        let heading: Double
        let distance: Double
        let pitch: CGFloat

        init(pose: FlightGroundPose, heightMeters: Double, viewpoint: FlightSimulatorBackdrop.Viewpoint) {
            let height = heightMeters.isFinite ? min(13_500, max(0, heightMeters)) : 0
            let high = min(1, height / 2_000)
            let isCockpit = viewpoint == .cockpit
            // Keep airport terrain wide enough to stay within the useful detail of the imagery.
            let eyeHeight = isCockpit ? max(95, height + 18) : max(180, height + 65)
            let offset: Double
            let tilt: Double
            switch viewpoint {
            case .cockpit:
                offset = 0
                tilt = 67 - 4 * high
            case .exterior(let angle):
                offset = angle.azimuth
                tilt = min(67, max(10, 90 - angle.elevation))
            }
            let radians = tilt * .pi / 180
            let course = (pose.heading + offset).truncatingRemainder(dividingBy: 360)
            heading = course < 0 ? course + 360 : course
            pitch = CGFloat(tilt)
            distance = eyeHeight / cos(radians)
            // The line of sight intersects the ground beyond the aircraft. Targeting
            // the point straight beneath it dragged the map backwards during climb.
            let ahead = (isCockpit ? eyeHeight : height) * tan(radians)
            center = FlightSimulatorArc.offset(from: pose.coordinate, course: heading, meters: ahead)
        }

        var camera: MKMapCamera {
            MKMapCamera(lookingAtCenter: center, fromDistance: distance, pitch: pitch, heading: heading)
        }

        func movedMeters(from earlier: Self) -> Double {
            FlightSimulatorArc.angularDistance(center, earlier.center) * 6_371_000
        }

        func differs(from earlier: Self) -> Bool {
            let headingDifference = abs(heading - earlier.heading)
            return movedMeters(from: earlier) > max(1, earlier.distance * 0.002)
                || abs(distance - earlier.distance) > max(1.5, earlier.distance * 0.018)
                || min(headingDifference, 360 - headingDifference) > 0.75
                || abs(pitch - earlier.pitch) > 0.5
        }
    }

    final class Coordinator: NSObject, MKMapViewDelegate {
        private let clock = ContinuousClock()
        private var lastFrame: TerrainFrame?
        private var lastApplied: ContinuousClock.Instant?
        private var pendingFrame: TerrainFrame?
        private var updateTask: Task<Void, Never>?
        private var onReady: ((Bool) -> Void)?
        private var ready = false

        fileprivate func update(_ next: TerrainFrame, on map: MKMapView,
                                onReady: @escaping (Bool) -> Void) {
            self.onReady = onReady
            pendingFrame = next
            guard updateTask == nil, lastFrame.map({ next.differs(from: $0) }) ?? true else { return }

            // Give the initial scene a chance to render before following a running simulation.
            let interval: Duration = !ready ? .milliseconds(480) : .milliseconds(33)
            let deadline = lastApplied.map { $0 + interval } ?? clock.now
            guard deadline > clock.now else {
                applyFrame(on: map)
                return
            }

            updateTask = Task { @MainActor [weak self, weak map] in
                guard let self else { return }
                try? await clock.sleep(until: deadline)
                guard !Task.isCancelled, let map else { return }
                updateTask = nil
                applyFrame(on: map)
            }
        }

        func stop() {
            updateTask?.cancel()
            updateTask = nil
            pendingFrame = nil
            onReady = nil
        }

        private func applyFrame(on map: MKMapView) {
            guard let next = pendingFrame else { return }
            pendingFrame = nil
            let previous = lastFrame
            guard previous.map({ next.differs(from: $0) }) ?? true else { return }

            lastFrame = next
            lastApplied = clock.now
            // Camera frames are already interpolated. A second MapKit easing pass lags behind the runway.
            map.setCamera(next.camera, animated: false)
        }

        func mapViewDidFailLoadingMap(_ mapView: MKMapView, withError error: Error) {
            guard ready, (error as? URLError)?.code != .cancelled else { return }
            ready = false
            Task { @MainActor [weak self] in self?.onReady?(false) }
        }

        func mapViewDidFinishRenderingMap(_ mapView: MKMapView, fullyRendered: Bool) {
            guard fullyRendered, !ready, lastFrame != nil, mapView.window != nil, !mapView.bounds.isEmpty else { return }
            ready = true
            Task { @MainActor [weak self] in self?.onReady?(true) }
        }
    }
}
#endif
