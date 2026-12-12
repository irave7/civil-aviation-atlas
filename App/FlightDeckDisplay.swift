import SwiftUI

/// The attitude cue uses the airframe's actual orientation, not the pilot's request.
struct FlightDeckDisplay: View {
    private let flight: FlightSimulation
    private let heading: Int?

    init(flight: FlightSimulation, heading: Double? = nil) {
        self.flight = flight
        self.heading = (heading ?? flight.navigationPose?.heading).map { (Int($0.rounded()) % 360 + 360) % 360 }
    }

    private let ink = Color(red: 0.5, green: 0.91, blue: 0.83)
    private let amber = Color(red: 1, green: 0.75, blue: 0.36)
    private let panel = Color(red: 0.055, green: 0.094, blue: 0.141)

    var body: some View {
        Canvas { context, size in
            guard size.width > 64, size.height > 64 else { return }
            let scale = min(1.4, min(size.height / 105, max(1, size.width / 180)))
            let band = 17 * scale
            let left = min(66, max(29, size.width * 0.22))
            let right = min(82, max(42, size.width * 0.28))
            let height = size.height - band * 2
            let window = CGRect(x: left, y: band, width: size.width - left - right, height: height)
            attitude(context, frame: window)
            tape(context, frame: CGRect(x: 0, y: band, width: left, height: height), speed: true)
            tape(context, frame: CGRect(x: size.width - right, y: band, width: right, height: height), speed: false)

            let title = size.width >= 200
            let labelSize = 10 * scale
            text(context, title ? "IAS KT" : "KT", left / 2, band / 2, labelSize, ink)
            text(context, title ? "ALT FT" : "FT", size.width - right / 2, band / 2, labelSize, ink)
            let direction = heading.map { String(format: "%03d°", $0) } ?? "—"
            text(context, title ? "HDG " + direction : direction, window.midX, band / 2, 12 * scale, .white)
            let vertical = Int(flight.verticalSpeed.rounded())
            let rate = (vertical > 0 ? "+" : "") + String(vertical)
            let baseline = size.height - band / 2
            if title {
                text(context, "GS \(Int(flight.groundSpeedKnots.rounded())) KT", size.width * 0.24, baseline, labelSize, .white)
                text(context, "V/S " + rate + " FT/MIN", size.width * 0.72, baseline, labelSize, ink)
            } else {
                text(context, "V/S " + rate + " FT/MIN", size.width / 2, baseline, labelSize, ink)
            }
        }
        .background(panel)
        .clipShape(.rect(cornerRadius: 7))
        .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(.white.opacity(0.22)))
        .accessibilityElement(children: .ignore)
        .accessibilityIdentifier("simulator-pfd")
        .accessibilityLabel("主飞行仪表")
        .accessibilityValue(reading)
    }

    private var reading: String {
        let speed = "空速 \(Int(flight.airspeed.rounded())) 节，高度 \(Int(flight.altitude.rounded())) 英尺"
        let attitude = "俯仰 \(Int(flight.airframePitch.rounded())) 度，坡度 \(Int(flight.airframeBank.rounded())) 度"
        let course = heading.map { "，航向 \($0) 度" } ?? ""
        return speed + "，" + attitude + course + "，垂直速度 \(Int(flight.verticalSpeed.rounded())) 英尺每分钟"
    }

    private func attitude(_ context: GraphicsContext, frame: CGRect) {
        guard frame.width > 0 else { return }
        var glass = context
        glass.clip(to: Path(frame))
        glass.translateBy(x: frame.midX, y: frame.midY)
        var globe = glass
        globe.rotate(by: .degrees(-flight.airframeBank))
        let radius = min(frame.height, frame.width) * 0.44
        let unit = frame.height / 47
        let span = frame.width + frame.height
        var pitch = globe
        pitch.translateBy(x: 0, y: flight.airframePitch * unit)
        let sky = CGRect(x: -span, y: -span, width: span * 2, height: span)
        pitch.fill(Path(sky), with: .linearGradient(
            Gradient(colors: [Color(red: 0.10, green: 0.33, blue: 0.58), Color(red: 0.19, green: 0.56, blue: 0.76)]),
            startPoint: CGPoint(x: 0, y: -frame.height / 2), endPoint: .zero))
        pitch.fill(Path(sky.offsetBy(dx: 0, dy: span)), with: .color(Color(red: 0.59, green: 0.39, blue: 0.26)))
        var ladder = Path()
        for step in -8...8 {
            let y = -CGFloat(step * 5) * unit
            let major = step.isMultiple(of: 2)
            let half = step == 0 ? span : radius * (major ? 0.34 : 0.18)
            ladder.move(to: CGPoint(x: -half, y: y))
            ladder.addLine(to: CGPoint(x: half, y: y))
            if major && step != 0 && frame.width >= 74 {
                text(pitch, String(abs(step * 5)), half + 8, y, 9, .white)
            }
        }
        pitch.stroke(ladder, with: .color(.white.opacity(0.9)), lineWidth: 1)
        for mark in [-45, -30, -20, -10, 0, 10, 20, 30, 45] {
            var dial = globe
            dial.rotate(by: .degrees(Double(mark)))
            let length: CGFloat = mark.isMultiple(of: 30) ? 5 : 2.5
            dial.fill(Path(CGRect(x: -0.75, y: -radius, width: 1.5, height: length)), with: .color(.white))
        }
        var index = Path()
        index.move(to: CGPoint(x: 0, y: -radius + 4))
        index.addLine(to: CGPoint(x: 3, y: -radius + 9))
        index.addLine(to: CGPoint(x: -3, y: -radius + 9))
        index.closeSubpath()
        glass.fill(index, with: .color(amber))
        var wings = Path()
        for sign: CGFloat in [-1, 1] {
            wings.move(to: CGPoint(x: sign * radius * 0.86, y: 0))
            wings.addLine(to: CGPoint(x: sign * radius * 0.32, y: 0))
            wings.addLine(to: CGPoint(x: sign * radius * 0.32, y: 4))
        }
        wings.addRect(CGRect(x: -1, y: -1, width: 2, height: 2))
        glass.stroke(wings, with: .color(.black.opacity(0.9)), lineWidth: 4)
        glass.stroke(wings, with: .color(.yellow), lineWidth: 2)
    }

    private func tape(_ context: GraphicsContext, frame: CGRect, speed: Bool) {
        var tape = context
        tape.clip(to: Path(frame))
        tape.fill(Path(frame), with: .color(Color(red: 0.18, green: 0.25, blue: 0.31)))
        let value = speed ? flight.airspeed : flight.altitude
        let step = speed ? 5 : 50
        let tick = value / Double(step)
        let edge = speed ? frame.maxX : frame.minX
        let sign: CGFloat = speed ? -1 : 1
        let font = min(12, (frame.width - 6) / (speed ? 1.95 : 3.12))
        for i in -5...5 {
            let mark = Int(tick.rounded()) + i
            if speed && mark < 0 { continue }
            let major = mark.isMultiple(of: 2)
            let y = frame.midY + CGFloat(tick - Double(mark)) * frame.height / 9
            let width: CGFloat = major ? 4 : 2
            let line = CGRect(x: edge + (speed ? -width : 0), y: y, width: width, height: 1)
            tape.fill(Path(line), with: .color(.white.opacity(0.9)))
            if major && abs(y - frame.midY) > font * 1.45 {
                text(tape, String(mark * step), frame.midX + sign * 2, y, font, .white)
            }
        }
        let reading = String(Int(value.rounded()))
        let fontSize = min(19, min(frame.height / 5, (frame.width - 3) / (0.64 * CGFloat(reading.count))))
        let box = CGRect(x: frame.minX + 0.5, y: frame.midY - fontSize / 2 - 3,
                         width: frame.width - 1, height: fontSize + 6)
        tape.fill(Path(box), with: .color(panel))
        tape.stroke(Path(box), with: .color(ink), lineWidth: 1)
        text(tape, reading, frame.midX, frame.midY, fontSize, ink)
    }

    private func text(_ context: GraphicsContext, _ string: String, _ x: CGFloat, _ y: CGFloat, _ size: CGFloat, _ color: Color) {
        let label = Text(verbatim: string).font(.system(size: size, weight: .semibold, design: .monospaced)).foregroundColor(color)
        context.draw(label, at: CGPoint(x: x, y: y))
    }
}
