import SwiftUI

private enum GripFinish {
    static let mint = Color(red: 0.50, green: 0.91, blue: 0.83)
    static let amber = Color(red: 1, green: 0.75, blue: 0.36)
    static let steel = Color(red: 0.185, green: 0.263, blue: 0.333)
    static let graphite = Color(red: 0.039, green: 0.071, blue: 0.106)
    static let metal = LinearGradient(colors: [Color(white: 0.84), steel, graphite, steel],
                                       startPoint: .top, endPoint: .bottom)
    static let rim = LinearGradient(colors: [.white.opacity(0.55), steel, .black, steel],
                                     startPoint: .top, endPoint: .bottom)
}

struct FlightDeckThrottle: View {
    @Binding var flight: FlightSimulation
    let engines: Int
    let assisted: Bool
    @GestureState private var engaged = false

    var body: some View {
        GeometryReader { space in
            let width = space.size.width
            let height = max(50, space.size.height - 22)
            let travel = height - 30
            let power = min(100, max(0, flight.throttle))
            let count = min(4, max(1, engines))
            let color = engaged ? GripFinish.amber : GripFinish.mint
            VStack(spacing: 0) {
                ZStack {
                    RoundedRectangle(cornerRadius: 12)
                        .fill(GripFinish.graphite)
                        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(GripFinish.rim, lineWidth: 1.5))
                    rails(count: count, power: power, color: color)
                        .frame(width: width - 8, height: travel)
                    levers(count: count, color: color)
                        .frame(width: width - 14, height: 23)
                        .position(x: width / 2, y: 15 + travel * (1 - power / 100))
                }
                .frame(width: width, height: height)
                HStack(spacing: 4) {
                    Text("推力").font(.system(size: 11, weight: .medium))
                    Text("\(Int(power.rounded()))%")
                        .font(.system(size: 14, weight: .bold, design: .monospaced))
                        .foregroundStyle(color)
                }
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .frame(width: width, height: 22)
            }
            .foregroundStyle(.white)
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0)
                .updating($engaged) { _, active, _ in active = true }
                .onChanged { touch in
                    guard !assisted else { return }
                    setPower(100 * (1 - (touch.location.y - 15) / travel))
                })
        }
        .disabled(assisted)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(engines) 台发动机联动推力")
        .accessibilityIdentifier("simulator-throttle")
        .accessibilityValue("\(Int(flight.throttle.rounded()))%")
        .accessibilityHint(assisted ? "切换至手动后可调整" : "向上推增加推力，向下拉回慢车")
        .accessibilityAdjustableAction { direction in
            setPower(flight.throttle + (direction == .increment ? 5 : -5))
        }
        .accessibilityAction(named: "慢车") { setPower(0) }
    }

    private func setPower(_ value: Double) {
        guard !assisted else { return }
        flight.throttle = min(100, max(0, value))
        if !flight.canUseReverseThrust && flight.reverseThrust { flight.reverseThrust = false }
    }

    private func rails(count: Int, power: Double, color: Color) -> some View {
        ZStack {
            Canvas { context, size in
                for tick in 0...20 {
                    let major = tick.isMultiple(of: 5)
                    let y = size.height * CGFloat(tick) / 20
                    let length: CGFloat = major ? 7 : 3
                    for x: CGFloat in [8 - length, size.width - 8] {
                        let rect = CGRect(x: x, y: y, width: length, height: major ? 1.6 : 1)
                        context.fill(Path(rect), with: .color(.white.opacity(major ? 0.9 : 0.4)))
                    }
                }
            }
            HStack(spacing: 2) {
                ForEach(0..<count, id: \.self) { _ in
                    GeometryReader { rail in
                        ZStack(alignment: .bottom) {
                            Capsule().fill(.black)
                                .overlay(Capsule().stroke(GripFinish.steel, lineWidth: 1))
                            Capsule().fill(color.opacity(0.68))
                                .frame(width: 2, height: rail.size.height * power / 100)
                        }
                    }
                }
            }
            .padding(.horizontal, 11)
        }
    }

    private func levers(count: Int, color: Color) -> some View {
        HStack(spacing: 1) {
            ForEach(0..<count, id: \.self) { _ in
                RoundedRectangle(cornerRadius: 4).fill(GripFinish.metal)
                    .overlay(RoundedRectangle(cornerRadius: 4).strokeBorder(.white.opacity(0.45)))
                    .overlay {
                        VStack(spacing: 3) {
                            Rectangle().fill(.black.opacity(0.75)).frame(height: 1)
                            Rectangle().fill(color).frame(height: 2)
                            Rectangle().fill(.white.opacity(0.24)).frame(height: 1)
                        }
                        .padding(.horizontal, 2)
                    }
            }
        }
        .shadow(color: .black.opacity(0.85), radius: 2, y: 3)
    }
}

struct FlightDeckStick: View {
    @Binding var flight: FlightSimulation
    let column: FlightCockpitLayout.Column
    let assisted: Bool
    @GestureState private var touch: DragGesture.Value?
    @State private var trim: CGSize?
    @State private var firstTap: (time: Date, point: CGPoint)?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        GeometryReader { space in
            let side = max(66, min(space.size.width, space.size.height - 21))
            let limit = side * 0.31
            let radius = side * 0.5
            let target = CGSize(width: limit * flight.bank / 30, height: limit * flight.pitch / 20)
            let input = assisted ? target : deflection(limit: limit)
            VStack(spacing: 0) {
                ZStack {
                    bezel
                    handle(side: side, motion: input.width / limit)
                        .offset(x: input.width * 0.78, y: input.height * 0.9)
                        .animation(reduceMotion || touch != nil ? nil : .spring(response: 0.28, dampingFraction: 0.75),
                                   value: touch == nil)
                    // Trim marks stay at the commanded angles when the physical grip springs back.
                    Rectangle().fill(GripFinish.mint).frame(width: 3, height: 7)
                        .offset(x: target.width, y: radius - 6)
                    Rectangle().fill(GripFinish.mint).frame(width: 7, height: 3)
                        .offset(x: -radius + 6, y: target.height)
                }
                .frame(width: side, height: side)
                HStack(spacing: 4) {
                    reading("俯仰", flight.pitch)
                    reading("坡度", flight.bank)
                }
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .frame(width: space.size.width, height: 21)
            }
            .position(x: space.size.width / 2, y: space.size.height / 2)
            .contentShape(Rectangle())
            .gesture(gesture(limit: limit))
            .onChange(of: assisted) { _, _ in firstTap = nil; trim = nil }
            .onChange(of: touch == nil) { _, ended in if ended { trim = nil } }
        }
        .disabled(assisted)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(column.rawValue)
        .accessibilityIdentifier("simulator-stick")
        .accessibilityValue("俯仰 \(Int(flight.pitch.rounded()))°，坡度 \(Int(flight.bank.rounded()))°")
        .accessibilityHint(assisted ? "切换至手动后可调整" : "上下调整俯仰，使用操作调整坡度。双击平飞")
        .accessibilityAdjustableAction { direction in
            guard !assisted else { return }
            flight.pitch = min(20, max(-20, flight.pitch + (direction == .increment ? 1 : -1)))
        }
        .accessibilityAction(named: "左倾") { if !assisted { flight.bank = max(-30, flight.bank - 1) } }
        .accessibilityAction(named: "右倾") { if !assisted { flight.bank = min(30, flight.bank + 1) } }
        .accessibilityAction { center() }
    }

    private func center() {
        guard !assisted else { return }
        flight.pitch = 0
        flight.bank = 0
    }

    private func deflection(limit: CGFloat) -> CGSize {
        let delta = touch?.translation ?? .zero
        let ratio = max(1, hypot(delta.width, delta.height) / limit)
        return CGSize(width: delta.width / ratio, height: delta.height / ratio)
    }

    private func gesture(limit: CGFloat) -> some Gesture {
        // Classify both taps and movement in a single touch stream so an
        // in-progress spring animation cannot intercept the second contact.
        DragGesture(minimumDistance: 0)
            .updating($touch) { value, state, _ in state = value }
            .onChanged { value in
                guard !assisted, hypot(value.translation.width, value.translation.height) >= 2 else { return }
                firstTap = nil
                let start = trim ?? CGSize(width: flight.bank, height: flight.pitch)
                if trim == nil { trim = start }
                // Relative movement permits small corrections without jumping at first contact.
                let gain = max(42, limit * 1.6)
                flight.pitch = min(20, max(-20, start.height + value.translation.height * 20 / gain))
                flight.bank = min(30, max(-30, start.width + value.translation.width * 30 / gain))
            }
            .onEnded { value in
                defer { trim = nil }
                guard !assisted, trim == nil,
                      hypot(value.translation.width, value.translation.height) < 2 else {
                    firstTap = nil
                    return
                }
                if let first = firstTap, value.time.timeIntervalSince(first.time) <= 0.42,
                   hypot(value.location.x - first.point.x, value.location.y - first.point.y) <= 24 {
                    center()
                    firstTap = nil
                } else {
                    firstTap = (value.time, value.location)
                }
            }
    }

    private func reading(_ title: String, _ degrees: Double) -> some View {
        HStack(spacing: 2) {
            Text(title).font(.system(size: 10, weight: .medium)).foregroundStyle(.white)
            Text("\(Int(degrees.rounded()))°")
                .font(.system(size: 12, weight: .bold, design: .monospaced))
                .foregroundStyle(GripFinish.mint)
        }
    }

    private var bezel: some View {
        ZStack {
            Circle().fill(GripFinish.rim)
            Circle().fill(GripFinish.graphite).padding(2)
            Canvas { context, size in
                let r = size.width * 0.5
                context.translateBy(x: r, y: r)
                for index in 0..<40 {
                    let main = index.isMultiple(of: 5)
                    let mark = CGRect(x: -0.65, y: 3 - r, width: 1.3, height: main ? 6 : 3)
                    context.fill(Path(mark), with: .color(.white.opacity(main ? 0.75 : 0.35)))
                    context.rotate(by: .degrees(9))
                }
                var axes = Path()
                axes.move(to: CGPoint(x: -r * 0.72, y: 0))
                axes.addLine(to: CGPoint(x: r * 0.72, y: 0))
                axes.move(to: CGPoint(x: 0, y: -r * 0.55))
                axes.addLine(to: CGPoint(x: 0, y: r * 0.55))
                context.stroke(axes, with: .color(.white.opacity(0.4)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
            }
            VStack {
                Text("推低")
                Spacer()
                Text("拉升")
            }
            .font(.system(size: 10, weight: .semibold))
            .foregroundStyle(.white.opacity(0.85))
            .padding(.vertical, 9)
        }
    }

    @ViewBuilder private func handle(side: CGFloat, motion: Double) -> some View {
        Group {
            if column == .sideStick {
                ZStack {
                    Circle().fill(GripFinish.metal)
                    Circle().fill(GripFinish.steel).padding(3)
                    Circle().strokeBorder(.black.opacity(0.65), lineWidth: 1).padding(4)
                    Circle().fill(GripFinish.amber).frame(width: side * 0.075)
                        .offset(x: side * 0.065, y: -side * 0.055)
                }
                .frame(width: side * 0.37, height: side * 0.37)
            } else {
                Canvas { context, size in
                    let w = size.width, h = size.height
                    var yoke = Path()
                    yoke.move(to: CGPoint(x: w * 0.1, y: h * 0.15))
                    yoke.addQuadCurve(to: CGPoint(x: w * 0.9, y: h * 0.15),
                                      control: CGPoint(x: w * 0.5, y: h * 1.55))
                    let style = StrokeStyle(lineWidth: w * 0.16, lineCap: .round)
                    context.stroke(yoke, with: .color(GripFinish.steel), style: style)
                    context.stroke(yoke, with: .color(.white.opacity(0.35)), lineWidth: 1)
                    let hub = CGRect(x: w * 0.36, y: h * 0.4, width: w * 0.28, height: h * 0.5)
                    context.fill(Path(roundedRect: hub, cornerRadius: 3), with: .color(GripFinish.mint))
                }
                .frame(width: side * 0.52, height: side * 0.29)
                .rotationEffect(.degrees(motion * 35))
            }
        }
        .shadow(color: .black, radius: 3, y: 3)
    }
}
