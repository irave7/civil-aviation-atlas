import SwiftUI

private enum Deck {
    static let base = Color(red: 0.055, green: 0.094, blue: 0.141)
    static let steel = Color(red: 0.18, green: 0.26, blue: 0.33)
    static let mint = Color(red: 0.5, green: 0.91, blue: 0.83)
    static let amber = Color(red: 1, green: 0.75, blue: 0.36)
}

private struct DeckKey: ButtonStyle {
    var lamp: Color?
    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: 7, style: .continuous)
        configuration.label
            .foregroundStyle(lamp ?? .white)
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(.rect)
            .background {
                shape.fill(.linearGradient(colors: [Deck.steel, Deck.base], startPoint: .top, endPoint: .bottom))
                shape.fill((lamp ?? .clear).opacity(0.10))
                shape.strokeBorder(.white.opacity(configuration.isPressed ? 0.05 : 0.21))
            }
            .brightness(configuration.isPressed ? 0.16 : 0)
            .scaleEffect(configuration.isPressed ? 0.96 : 1)
    }
}

/// The same lever bank is available during cockpit preparation and in flight.
struct FlightLeverBank: View {
    @Binding var flight: FlightSimulation
    var prefix = "simulator"
    var goAround: (() -> Void)?
    private var gearLocked: Bool { flight.onGround && flight.gearDown }
    private var deploying: Bool { abs(flight.gearExtension - (flight.gearDown ? 1 : 0)) > 0.01 }

    var body: some View {
        let bank = prefix == "cockpit" ? AnyLayout(VStackLayout(spacing: 8)) : AnyLayout(HStackLayout(spacing: 4))
        bank {
            HStack(spacing: 2) {
                ForEach(FlightSimulation.Flaps.allCases) { position in
                    let selected = flight.flaps == position
                    Button {
                        flight.flaps = position
                    } label: {
                        VStack(spacing: 3) {
                            Capsule().fill(selected ? Deck.mint : Color.black.opacity(0.55))
                                .frame(width: 22, height: 3)
                            Text(position.title)
                        }
                    }
                    .buttonStyle(DeckKey(lamp: selected ? Deck.mint : nil))
                    .accessibilityLabel("襟翼" + position.title)
                    .accessibilityAddTraits(selected ? .isSelected : [])
                    .accessibilityIdentifier("\(prefix)-flap-\(position.rawValue)")
                }
            }
            .overlay(alignment: .top) {
                Text("襟翼").font(.system(size: 10, weight: .bold))
                    .padding(.horizontal, 4).background(Deck.base, in: .capsule)
                    .offset(y: -7).allowsHitTesting(false).accessibilityHidden(true)
            }
            .layoutPriority(1)
            .frame(minWidth: 136)
            HStack(spacing: 4) {
                gear
                Button {
                    flight.brake.toggle()
                } label: {
                    VStack(spacing: 2) {
                        Image(systemName: "parkingsign.circle.fill")
                        Text(flight.brake ? "松刹" : "刹车")
                    }
                }
                .buttonStyle(DeckKey(lamp: flight.brake ? Deck.amber : nil))
                .accessibilityLabel("刹车")
                .accessibilityValue(flight.brake ? "已设" : "解除")
                .accessibilityIdentifier("\(prefix)-brake")
                .frame(minWidth: 44, maxWidth: 86)
                if flight.canUseReverseThrust {
                    Button { flight.reverseThrust.toggle() } label: {
                        VStack(spacing: 2) { Image(systemName: "arrow.uturn.backward"); Text("反推") }
                    }
                    .buttonStyle(DeckKey(lamp: flight.reverseThrust ? Deck.amber : nil))
                    .accessibilityValue(flight.reverseThrust ? "已设" : "解除")
                    .accessibilityIdentifier("\(prefix)-reverse")
                    .frame(minWidth: 44, maxWidth: 84)
                } else if flight.canGoAround, let goAround {
                    Button(action: goAround) {
                        VStack(spacing: 2) { Image(systemName: "airplane.departure"); Text("复飞") }
                    }
                    .buttonStyle(DeckKey(lamp: Deck.amber))
                    .accessibilityIdentifier("simulator-go-around")
                    .frame(minWidth: 44, maxWidth: 84)
                }
            }
        }
        .font(.system(size: 13, weight: .semibold, design: .rounded))
        .lineLimit(1).minimumScaleFactor(0.78)
        .sensoryFeedback(.selection, trigger: flight.flaps)
        .sensoryFeedback(.selection, trigger: flight.gearDown)
    }

    private var gear: some View {
        let lamp = deploying ? Deck.amber : (flight.gearDown ? Deck.mint : .white)
        return Button { flight.gearDown.toggle() } label: {
            HStack(spacing: 4) {
                Capsule().fill(.black.opacity(0.7)).frame(width: 7, height: 30)
                    .overlay {
                        Circle().fill(.black).frame(width: 15, height: 15)
                            .overlay(Circle().strokeBorder(lamp, lineWidth: 3))
                            .offset(y: flight.gearDown ? 8 : -8)
                            .animation(.snappy(duration: 0.2), value: flight.gearDown)
                    }
                VStack(spacing: 1) {
                    Text("起落架").font(.system(size: 11))
                    Text(flight.gearDown ? "放下" : "收起")
                }
            }
        }
        .simultaneousGesture(DragGesture(minimumDistance: 10).onEnded { touch in
            if !gearLocked && abs(touch.translation.height) > 12 {
                flight.gearDown = touch.translation.height > 0
            }
        })
        .buttonStyle(DeckKey(lamp: lamp))
        .accessibilityLabel("起落架")
        .accessibilityValue(flight.gearDown ? "放下" : "收起")
        .accessibilityHint(gearLocked ? "地面锁定" : "点按或上下拖动手柄")
        .accessibilityIdentifier("\(prefix)-gear")
        .disabled(gearLocked).frame(minWidth: 63, maxWidth: 94)
    }
}

/// A low, fixed console leaves all touch targets outside the map and camera gestures.
struct FlightDeck<Scene: View>: View {
    @Binding var flight: FlightSimulation
    @Binding var assisted: Bool
    @Binding var accelerated: Bool
    let running: Bool
    let expanded: Bool
    let layout: FlightCockpitLayout?
    let heading: Double
    let phase: String
    let caption: String?
    let hold: () -> Void
    let voice: () -> Void
    let details: () -> Void
    let goAround: () -> Void
    @ViewBuilder let scene: Scene

    var body: some View {
        GeometryReader { geometry in
            let w = geometry.size.width, h = geometry.size.height
            let compact = h < 450 && w >= 535
            let wide = w >= 722
            let side = min(175, max(105, min(w * 0.314, h * 0.23)))
            let rail = min(160, max(105, (h - 65) / 2))
            VStack(spacing: 0) {
                HStack(spacing: 0) {
                    if compact && !expanded {
                        VStack(spacing: 4) {
                            FlightDeckDisplay(flight: flight, heading: heading)
                                .frame(width: max(122, rail), height: max(80, min(rail, h - rail - 65)))
                            throttle(rail)
                        }.padding(.horizontal, 5)
                    }
                    scene.frame(maxWidth: .infinity, maxHeight: .infinity).clipped()
                    if compact && !expanded {
                        VStack(spacing: 4) {
                            mode
                            HStack(spacing: 4) { rate; pause }
                            stick(rail)
                        }.frame(width: rail).padding(.horizontal, 6)
                    }
                }
                if !expanded {
                    Rectangle().fill(Deck.mint).frame(height: 2)
                        .scaleEffect(x: max(0.003, min(1, flight.progress)), y: 1, anchor: .leading)
                        .background(.white.opacity(0.12))
                        .accessibilityLabel("航程进度").accessibilityValue("\(Int(flight.progress*100))%")
                    if compact {
                        HStack(spacing: 5) {
                            status(compact: true)
                            if w > 620 { radio.frame(width: 44) }
                            info.frame(width: 44)
                            levers.frame(width: min(370, w * 0.53))
                        }.padding(.horizontal, 8).padding(.vertical, 7)
                    } else {
                        status(compact: false)
                            .padding(.horizontal, 12).padding(.top, 6)
                        HStack(spacing: w > 520 ? 18 : 5) {
                            throttle(side)
                            if w > 745 { telemetry }
                            FlightDeckDisplay(flight: flight, heading: heading)
                                .frame(maxWidth: 360).frame(height: side)
                            if w > 745 { configuration }
                            stick(side)
                        }
                        .padding(.horizontal, w > 520 ? 16 : 6)
                        .padding(.vertical, 6)
                        let rows = wide ? AnyLayout(HStackLayout(spacing: 14)) : AnyLayout(VStackLayout(spacing: 6))
                        rows {
                            levers
                            HStack(spacing: 5) { mode; radio; info; rate; pause }
                                .frame(maxWidth: wide ? 390 : .infinity)
                        }
                        .padding(.horizontal, 9).padding(.top, 3).padding(.bottom, 5)
                    }
                }
            }
        }
        .foregroundStyle(.white)
        .background(Deck.base.ignoresSafeArea())
        .tint(Deck.mint)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("simulator-flight-controls")
    }

    private func throttle(_ size: CGFloat) -> some View {
        FlightDeckThrottle(flight: $flight, engines: layout?.engines ?? 2, assisted: assisted)
            .frame(width: min(105, max(78, size * 0.64)), height: size)
    }
    private func stick(_ size: CGFloat) -> some View {
        FlightDeckStick(flight: $flight, column: layout?.column ?? .sideStick, assisted: assisted)
            .frame(width: size, height: size)
    }
    private var levers: some View {
        FlightLeverBank(flight: $flight, goAround: goAround).disabled(assisted)
    }

    private func status(compact: Bool) -> some View {
        let rack = compact ? AnyLayout(VStackLayout(alignment: .leading, spacing: 1)) : AnyLayout(HStackLayout(spacing: 10))
        return rack {
            VStack(alignment: .leading, spacing: 0) {
                Text(phase).font(.system(size: 15, weight: .bold)).accessibilityIdentifier("simulator-phase")
                if let ground = flight.groundStage {
                    Text(ground.title).font(.system(size: 12, weight: .medium)).foregroundStyle(Deck.mint)
                        .accessibilityIdentifier("simulator-ground-stage")
                }
            }.lineLimit(1).layoutPriority(1)
            if !compact || flight.groundStage == nil {
                Text(caption ?? flight.instruction)
                    .font(.system(size: 13, weight: .medium))
                    .lineLimit(compact ? 1 : 2).minimumScaleFactor(0.85)
                    .foregroundStyle(.white.opacity(0.88))
                    .accessibilityIdentifier(caption == nil ? "simulator-instruction" : "simulator-live-caption")
            }
        }
        .frame(maxWidth: .infinity, minHeight: 32, alignment: .leading)
    }

    private var telemetry: some View {
        VStack(alignment: .leading, spacing: 9) {
            readout("地速", "\(Int(flight.groundSpeedKnots)) kt")
            readout("场高差", "\(Int(flight.heightAboveField)) ft")
            readout("坡度", "\(Int(flight.airframeBank))°")
        }.frame(maxWidth: .infinity)
    }

    private var configuration: some View {
        VStack(alignment: .leading, spacing: 9) {
            readout("发动机转速", "\(Int(flight.engineSpool * 100))%")
            readout("襟翼展开", "\(Int(flight.flapExtension * 100))%")
            readout("起落架放下", "\(Int(flight.gearExtension * 100))%")
        }.frame(maxWidth: .infinity)
    }
    private func readout(_ name: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(name).font(.system(size: 12)).foregroundStyle(.white.opacity(0.76))
            Text(value).font(.system(size: 17, weight: .semibold, design: .monospaced)).foregroundStyle(Deck.mint)
        }.lineLimit(1).minimumScaleFactor(0.72)
    }

    private var mode: some View {
        Button { assisted.toggle() } label: {
            Label(assisted ? "接手" : "导览", systemImage: assisted ? "hand.point.up.left.fill" : "airplane")
                .font(.system(size: 14, weight: .semibold))
                .lineLimit(1).minimumScaleFactor(0.85)
        }
        .buttonStyle(DeckKey(lamp: assisted ? Deck.mint : Deck.amber))
        .accessibilityLabel(assisted ? "接手手动操纵" : "恢复导览")
        .accessibilityValue(assisted ? "导览" : "手动")
        .accessibilityIdentifier("simulator-assist")
        .sensoryFeedback(.selection, trigger: assisted)
        .frame(minWidth: 70)
    }
    private var radio: some View {
        Button("语音互动", systemImage: "waveform", action: voice)
            .labelStyle(.iconOnly).buttonStyle(DeckKey()).accessibilityIdentifier("simulator-flight-voice")
    }
    private var info: some View {
        Button("操作提示与检查单", systemImage: "checklist", action: details)
            .labelStyle(.iconOnly).buttonStyle(DeckKey()).accessibilityIdentifier("simulator-flight-info")
    }
    private var rate: some View {
        Button(accelerated ? "2×" : "1×") { accelerated.toggle() }
            .font(.system(size: 17, weight: .semibold, design: .rounded))
            .buttonStyle(DeckKey(lamp: accelerated ? Deck.amber : nil))
            .accessibilityIdentifier("simulator-rate")
    }
    private var pause: some View {
        Button(running ? "暂停" : "继续", systemImage: running ? "pause.fill" : "play.fill", action: hold)
            .labelStyle(.iconOnly).buttonStyle(DeckKey(lamp: Deck.mint))
            .accessibilityIdentifier("simulator-pause")
    }
}
