import SwiftUI
import UIKit

/// Azimuth is measured from the tail. Keep it unwrapped during a drag across ±180°.
struct FlightChaseCamera: Equatable {
    var azimuth: Double
    var elevation: Double

    enum Preset: String, CaseIterable {
        case follow = "自动跟拍", tail = "机尾追踪", side = "侧面平视", nose = "机头迎视", above = "高空俯视"
        var symbol: String {
            switch self {
            case .follow: "video.fill"
            case .tail: "airplane.departure"
            case .side: "airplane"
            case .nose: "airplane.arrival"
            case .above: "viewfinder"
            }
        }

        func pose(in flight: FlightSimulation) -> FlightChaseCamera {
            switch self {
            case .tail: return .init(azimuth: 0, elevation: 10)
            case .side: return .init(azimuth: -90, elevation: 5)
            case .nose: return .init(azimuth: -150, elevation: 9)
            case .above: return .init(azimuth: 0, elevation: 72)
            case .follow:
                func smooth(_ t: Double) -> Double {
                    let t = min(1, max(0, t))
                    return t * t * (3 - 2 * t)
                }
                // Gradually lower the lens alongside the wheels, then open up toward the horizon.
                let airborne = smooth(flight.heightAboveField / 700)
                let rolling = smooth((flight.groundSpeedKnots - 25) / 105)
                let yaw = -40 - 26 * rolling
                let lift = 15 - 9 * rolling
                return .init(azimuth: yaw + (-30 - yaw) * airborne, elevation: lift + (28 - lift) * airborne)
            }
        }
    }

    func dragging(_ delta: CGPoint) -> Self {
        .init(azimuth: azimuth - delta.x * 0.38, elevation: max(3, min(79, elevation + delta.y * 0.22)))
    }

    func nearest(to previous: Self) -> Self {
        .init(azimuth: previous.azimuth + FlightGroundPose.headingChange(from: previous.azimuth, to: azimuth),
              elevation: elevation)
    }
}

/// Interpolate the camera, never the simulation. Both scenery and aircraft receive the same pose.
struct FlightCameraFrame<Content: View>: View, Animatable {
    var angle: FlightChaseCamera
    var zoom: CGFloat
    @ViewBuilder var content: (FlightChaseCamera, CGFloat) -> Content
    var animatableData: AnimatablePair<AnimatablePair<Double, Double>, CGFloat> {
        get { .init(.init(angle.azimuth, angle.elevation), zoom) }
        set {
            angle.azimuth = newValue.first.first
            angle.elevation = newValue.first.second
            zoom = newValue.second
        }
    }
    var body: some View { content(angle, zoom) }
}

/// A single touch owns the orbit. The instant a second finger arrives, release the
/// pan recognizer so that a pinch never drifts the viewing angle.
struct FlightCameraGestures: UIViewRepresentable {
    let drag: (CGPoint) -> Void
    let magnify: (CGFloat) -> Void
    let reset: () -> Void

    // Use the same contact geometry as the model viewer. A fast pinch may
    // have a single movement before lift-off, so read the last span as well.
    final class Surface: UIView {
        var input: FlightCameraGestures?
        private var fingers: Set<UITouch> = []
        private var movement = ModelTouchMovement()
        private var points: [CGPoint] { fingers.map { $0.location(in: self) } }

        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
            fingers.formUnion(touches)
            movement.contactsChanged(points)
        }

        override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
            applyMovement()
        }

        private func applyMovement() {
            guard let change = movement.move(points) else { return }
            switch change {
            case .orbit(let delta): input?.drag(CGPoint(x: delta.dx, y: delta.dy))
            case .transform(_, let scale): if scale != 1 { input?.magnify(scale) }
            case .separation: break
            }
        }

        override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
            if fingers.count == 2 { applyMovement() }
            finish(touches)
        }

        override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
            finish(touches)
        }

        private func finish(_ touches: Set<UITouch>) {
            fingers.subtract(touches)
            movement.contactsChanged(points)
        }

        @objc func restore() { input?.reset() }
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: Surface, context: Context) -> CGSize? {
        proposal.replacingUnspecifiedDimensions()
    }

    func makeUIView(context: Context) -> Surface {
        let view = Surface()
        view.input = self
        view.isMultipleTouchEnabled = true
        view.backgroundColor = .clear
        let tap = UITapGestureRecognizer(target: view, action: #selector(Surface.restore))
        tap.numberOfTapsRequired = 2
        tap.cancelsTouchesInView = false
        view.addGestureRecognizer(tap)
        return view
    }

    func updateUIView(_ uiView: Surface, context: Context) { uiView.input = self }
}
