import SwiftUI

/// Lessons are keyed by the same component identifiers as the 3D selection tree.
/// Measurements and configuration notes come from the selected model, not this glossary.
struct ModelPartLesson {
    let explanation: String
    let observation: String

    private init(_ explanation: String, _ observation: String) {
        self.explanation = explanation
        self.observation = observation
    }

    static func lesson(for part: AtlasPart, parent: AtlasPart?) -> Self? {
        let id = part.id
        if id.hasPrefix("engine-") {
            let fullEngine = (parent ?? part).children.contains { $0.id.hasSuffix("-compressor") }
            return engine(component: id.split(separator: "-").last, fullEngine: fullEngine)
        }
        if id.hasPrefix("wing-") {
            let hasAileron = (parent ?? part).children.contains { $0.id.hasSuffix("-aileron") }
            return wing(component: id.split(separator: "-").last, label: part.label, hasAileron: hasAileron)
        }
        if id.hasPrefix("cabin-zone-") {
            return Self("同一排座椅会被过道分成几组。布局中的每个数字代表一组座位，组与组之间留出通行空间。",
                        "从正上方数一排有几组座位。再把视角降到座椅旁，比较椅背、坐垫和扶手的位置。")
        }
        if id.hasPrefix("main-gear-") {
            return Self("飞机着陆时，主轮通常先接触跑道。减震支柱吸收冲击，轮胎和刹车帮助飞机在地面减速。",
                        "从侧面找出轮胎中央的轮毂，再从正面数一数每根轮轴上有几个轮胎。")
        }
        if id.hasPrefix("body-gear-") {
            return Self("大型客机会在机身下方增加轮组，把重量分摊到更多轮胎和更大的地面范围。",
                        "关闭「仅显示此部件」，从机腹比较这组轮子和翼下主轮离机身中线的距离。")
        }
        switch id {
        case "fuselage":
            return Self("机身把机翼、尾翼和起落架连在一起。圆弧形的舱壁能分散高空飞行时舱内外压差产生的载荷。",
                        part.section == nil ? "拆分机身，沿着舷窗从前往后看。驾驶舱与客舱分别占了多长一段？" :
                            "切换到剖视，从机鼻沿着地板向后看。乘客的座椅和托运行李各在哪一层？")
        case "cockpit":
            return Self("驾驶舱位于机鼻。两名飞行员面前的显示屏集中呈现姿态、高度和航路信息，中间的操纵台便于双方使用。",
                        parent?.section == nil ? "从驾驶座的后方向前看。哪些仪表左右各有一组，哪些位于两个座位之间？" :
                            "从座椅后方看，找出中间的推力手柄、仪表板下方的脚蹬和头顶的控制面板。")
        case "cabin":
            return Self("机身内部的宽度决定了一排能安排多少座椅和过道。航司还要在座椅间距、服务区和载客量之间取舍。",
                        part.children.isEmpty ? "俯视客舱，沿中央过道向前看，数一数两侧分别有几个相邻的座位。" :
                            "俯视客舱，顺着过道从前往后看。找一找座位排列发生变化的位置。")
        case "cabin-roof":
            return Self("圆弧形舱顶两侧较低，适合布置行李架。中间留出较高的空间，让旅客站在过道上时能直起身。",
                        "拆分机身，从前方对照行李架与座椅的位置。过道上方和靠窗座位上方，哪里留出的头顶空间更大？")
        case "cabin-upper":
            return Self("双层客机在主客舱上方另设一层旅客空间。靠近弧形舱顶的部分可用宽度较小，各层的座位布局可能不同。",
                        "选回机身再切到剖视，比较上层和主层地板的长度与宽度。")
        case "cargo":
            return Self("旅客在航站楼交运的行李会被送到飞机旁，装进下层货舱。舱底和侧壁随圆弧形机身逐渐收窄。",
                        "从侧下方看货舱分布，再看它和上方客舱地板的位置关系。")
        case "tail":
            return Self("尾翼离飞机重心较远，较小的气动力就能带来明显的转动作用。水平和垂直的翼面分别帮助稳定俯仰和偏航。",
                        "从正后方看尾翼，找出一片竖直的翼面和两侧水平伸出的翼面。")
        case "tail-fin":
            return Self("飞机出现侧滑时，气流会从侧面吹向垂直安定面。它产生的侧向力有助于让机鼻重新朝向来流。",
                        "从侧面观察外轮廓。靠近后缘的是可以偏转的方向舵。")
        case "tail-rudder":
            return Self("方向舵偏转时会改变尾部的侧向气动力，使机鼻向左或向右转动。这种运动叫偏航。",
                        "回到尾翼并拆分，比较方向舵和垂直安定面的面积与连接位置。")
        case "tail-horizontal":
            return Self("水平安定面帮助飞机保持俯仰稳定，后缘的升降舵会改变尾部受力，使机鼻抬起或低下。",
                        "从侧面找出水平尾翼与主翼的位置。哪一对翼面离机鼻更远？")
        case "landing-gear":
            return Self("前轮帮助飞机在地面转向，主轮承担大部分重量。飞机离地后把轮组收进轮舱，能减小空气阻力。",
                        "转到机腹，比较前后轮组的轮胎数量。哪几组离机翼最近？")
        case "center-gear":
            return Self("部分四发客机在机身中线增加一组起落架，把飞机的重量分给更多机轮。", "转到机腹，对比中央轮组和左右主轮组的位置与轮轴数量。")
        case "nose-gear":
            return Self("前起落架负责支撑机鼻，也是地面转弯的重要部件。它转动时，飞机能沿着滑行道的弯道前进。",
                        "比较前轮与主轮的尺寸和位置，看看前轮是否位于机身中线附近。")
        default:
            return airport(id: id)
        }
    }

    private static func engine(component: Substring?, fullEngine: Bool) -> Self {
        switch component {
        case "fan":
            Self("风扇把大量空气向后加速。一部分空气进入核心机，另一部分绕过核心机。现代大型客机的大部分推力来自绕行的这股气流。",
                 fullEngine ? "正对进气口看扇叶，再从侧面比较风扇外径和后方核心机的直径。" :
                    "正对进气口看叶片，再换到侧面。叶片从轮毂到外缘的弯曲程度有什么变化？")
        case "compressor":
            Self("旋转的叶片把能量传给空气，静止的叶片调整气流方向。空气经过一级又一级叶片，压力逐步升高。",
                 "沿着发动机中轴看一看，压气机与最前方的大风扇在直径和排列上有什么区别？")
        case "combustor":
            Self("燃油和压缩空气在这里混合并持续燃烧。高温气体向后流动，把能量带给涡轮。",
                 "用发动机剖视找到这个环形空间。它的前后分别是哪一组叶片？")
        case "turbine":
            Self("高温气体推动涡轮转动。涡轮通过轴带动前方的压气机和风扇，流出涡轮的气体再经过尾喷管向后排出。",
                 "从尾部看喷口，再回到发动机剖视，沿中心轴找到最前方的风扇。")
        default:
            Self("进气口后方的大风扇把空气分成两路。核心机中的热气驱动涡轮，涡轮又带动风扇，把更多空气向后推。",
                 fullEngine ? "将发动机拆分，从进气口向后依次找出风扇、压气机、燃烧室和涡轮。" :
                    "把风扇从短舱中拆分出来，比较进气口和尾部喷口的直径。")
        }
    }

    private static func wing(component: Substring?, label: String, hasAileron: Bool) -> Self {
        switch component {
        case "flaps":
            return Self("襟翼放下会改变机翼的弯曲程度，有些还会向后伸展，增大机翼面积。这样飞机在较低速度下也能获得足够的升力。",
                        hasAileron ? "回到机翼，沿后缘从翼根往外看。襟翼和副翼哪一个更靠近机身？" :
                            "拆分机翼，沿后缘从翼根往外看，找出襟翼开始和结束的位置。")
        case "spoilers":
            return Self("这排小板掀起时，会打乱原本贴着机翼表面流动的空气，减少升力并增加阻力。有些扰流板还能只在一侧抬起，帮助飞机滚转。",
                        "从机翼上方向后看，找出襟翼前方一排可以抬起的小板，再比较它们和襟翼的宽度。")
        case "aileron":
            return Self("左右副翼通常向相反方向偏转，让两侧机翼的升力产生差异。飞机由此绕机身纵轴转动，形成滚转。",
                 "沿着机翼后缘找到外侧的小翼面。想象从飞机正后方看，一边机翼抬高时另一边会怎样？")
        case "tip":
            let shape: String
            switch label {
            case "分叉式翼尖": shape = "从正前方看，找出向上和向下伸展的两个分支。"
            case "后掠翼尖": shape = "俯视翼尖，看看最外侧向后延伸了多远。"
            case "翼尖翼栅": shape = "从前方看，比较翼尖小翼面在主翼上下两侧的形状。"
            default: shape = "从正前方和上方各看一次，找出翼尖轮廓改变方向的位置。"
            }
            return Self("机翼上下表面的压力不同，气流会绕过翼尖形成涡流。设计师会调整翼尖外形，减少这部分气流带来的阻力。", shape)
        default:
            return Self("飞行中的机翼改变周围气流的方向，翼面上的压力分布产生升力。翼根把载荷传给机身，外侧翼面则帮助飞机转弯。",
                        "从上方比较翼根和翼尖的宽度，沿着机翼后缘找一找襟翼与扰流板。")
        }
    }

    private static func airport(id: String) -> Self? {
        if id.contains("-runway-") {
            if id.hasSuffix("-markings") {
                return Self("跑道两端的数字通常取自飞机沿该方向起降时的磁航向，按十度取整。相互平行的跑道还会用 L、C、R 区分左、中、右。",
                            "俯视跑道两端的编号。换到另一端朝回看，原来位于左侧的平行跑道会在哪一侧？")
            }
            return Self("一条跑道可以从两端使用。机场通常根据风向和运行安排选择起降方向，跑道入口标线帮助飞行员辨认着陆区域的起点。",
                        "转到俯视，找一找跑道两端的编号、白色入口条纹和贯穿中间的虚线。")
        }
        if id.hasPrefix("site-terminals-"), let layer = id.split(separator: "-").last {
            switch layer {
            case "Roof": return Self("航站楼的屋面常需要跨越很宽的大厅。采光带让白天的自然光进入建筑中部。", "切到俯视，找一找屋面上反复出现的线条。哪些空间可能需要更多自然光？")
            case "Facade": return Self("轻质幕墙把风雨挡在室外，透明部分方便旅客观察停机坪。", "把镜头降到旅客的高度，比较靠机坪一面和入口一面的长度。")
            case "CheckIn": return Self("旅客可以在服务台或自助机办理乘机手续。托运行李会从柜台后方送往分拣区。", "切换到内部，找找自助机和服务台各自需要多少排队空间。")
            case "Wayfinding": return Self("机场用颜色、箭头和图标帮助旅客在陌生的大厅找到方向。", "把视角降到座椅高度，看看人群经过时哪些指示牌仍然容易看见。")
            case "Portal": return Self("入口雨棚给上下车、整理箱包的旅客挡雨。玻璃门把室外道路和室内大厅分开。", "从侧面查看雨棚伸出的距离，再拆开屋顶看看入口通向哪里。")
            case "Boarding": return Self("旅客从登机口走进登机桥，再通过与舱门相接的小段通道进入机舱。", "和航站楼一起观察。登机桥通向哪一侧的机坪？")
            case "Trusses": return Self("屋架把屋顶的重量传给立柱。减少大厅中间的立柱，便能为移动的人群留出空间。", "从大厅侧面观察柱距，想象过道与座椅可以如何布置。")
            case "Furnishings": return Self("候机座椅通常朝向航班信息屏或登机口。旅客需要能看见提示，也要能带着行李走到队尾。", "找出座椅间预留的过道，再回到整座航站楼，切换内部并点步行图标。")
            case "Floor": return Self("宽阔的大厅适合旅客集散，狭长的指廊沿着机坪边缘把各个登机口串在一起。", "沿楼板的边界寻找最宽的一块区域。这里适合人流集中还是快速通行？")
            default: break
            }
        }
        if id.hasPrefix("site-terminals") || id == "hkg-terminal" {
            return Self("航站楼连接城市交通与飞机。旅客从值机区经过安检前往登机口，托运行李沿着另一条路径被送到机坪。",
                        "俯视建筑轮廓。想一想，把候机长廊向机坪延伸，为什么能让更多飞机靠近登机口？")
        }
        if id.hasPrefix("site-towers") || id.hasPrefix("hkg-tower") {
            return Self("塔台的观察区通常高于周围建筑。管制员在这里协调机场附近的飞机以及地面上的起降和滑行活动。",
                        "关闭「仅显示此部件」，把视角降到楼顶附近。塔台与四周建筑的高度有什么差别？")
        }
        if id.hasPrefix("site-hangars") {
            return Self("机库为飞机检查和维护提供室内空间。为了容纳展开的机翼，建筑通常需要宽阔的开口和大跨度屋顶。",
                        "从上方比较机库的长边和短边。想象一架客机要通过哪一侧进入。")
        }
        if id.hasPrefix("site-buildings") {
            return Self("机场里的附属建筑可能用于设备、办公或地面保障。仅靠建筑外轮廓，很难判断一栋楼的具体用途。",
                        "对照周围建筑的朝向与间距，看看有哪些建筑彼此成组，又有哪些单独分布。")
        }
        switch id {
        case "hkg-runways":
            return Self("平行跑道让机场能更灵活地安排起飞与着陆。香港的三条跑道方向相近，从同一端看可分为左、中、右三条。",
                        "从北到南依次选中三条跑道，看看每条跑道两端的字母是如何变化的。")
        case "hkg-checkin":
            return Self("在值机区，旅客办理乘机手续并交运行李。岛式柜台把多组服务台排列在一起，旅客可以从不同方向排队进入。",
                        "从高处观察柜台间的空地，再把视角降下来，找出旅客抬头能看到的显示屏。")
        case "hkg-gate-hall":
            return Self("同一条长廊可以服务多个登机口。座椅通常靠近等候区，旅客和工作人员还需要一条连续的通行路线。",
                        "沿着座椅排布看向登机口。哪一片空地最适合让旅客带着行李通过？")
        case "site-taxiways":
            return Self("飞机通过滑行道在停机坪与跑道之间移动。宽缓的转弯为机翼和主轮留出空间，黄色中线帮助辨认滑行路径。",
                        "从上方找出滑行道的弯道和分支，沿一条连续的线看看它通向哪里。")
        case "site-aprons":
            return Self("飞机在机坪上停靠，旅客在这里上下机，地勤人员同时装卸行李、补给餐食，为下一段航程做准备。",
                        "从俯视图找出机坪最宽的部分。除了停放飞机，还需要给哪些车辆留出空间？")
        case "site-location":
            return Self("参考点用一组坐标表示整座机场的位置，适合在不同地图和机场目录中快速定位。它与航站楼或跑道中心可能相距很远。",
                        "关闭「仅显示此部件」，找到标志与周围地面的相对位置。")
        case "site-terrain":
            return Self("场址图用地面来说明机场所处的环境。有公开高程资料时，起伏表示周围地形的大致变化。平坦的基准面用于定位。",
                        "把镜头从俯视转到接近水平，分辨这座机场展示的是周边起伏还是定位基准面。")
        default:
            return nil
        }
    }
}

/// Reading a lesson keeps the same selected entity, camera and model controls.
struct ModelPartGuide: View {
    struct Observation {
        let title: String
        let symbol: String
        let perform: () -> Void
    }

    let part: AtlasPart
    let parent: AtlasPart?
    let palette: AtlasPalette
    let observation: Observation?
    @Binding var isolated: Bool
    let browse: () -> Void
    let select: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button(action: browse) {
                Label("部件目录", systemImage: "chevron.backward")
                    .font(AtlasTypography.font(.body, weight: .semibold))
                    .foregroundStyle(palette.accent)
                    .frame(minHeight: 44)
                    .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("model-guide-directory")
            .padding(.horizontal, palette.contentGap)
            Divider()
            ScrollView {
                LazyVStack(alignment: .leading, spacing: palette.contentGap) {
                    Label(part.label, systemImage: part.symbol)
                        .font(AtlasTypography.font(.title2, weight: .bold))
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("model-guide-title")
                    if let dimensions = part.sizeText {
                        Label(dimensions, systemImage: "ruler")
                            .font(AtlasTypography.font(.subheadline, weight: .medium).monospacedDigit())
                            .foregroundStyle(palette.accent)
                    }
                    if let lesson = ModelPartLesson.lesson(for: part, parent: parent) {
                        paragraph(lesson.explanation)
                            .accessibilityIdentifier("model-guide-explanation")
                        VStack(alignment: .leading, spacing: 6) {
                            Label("观察模型", systemImage: "viewfinder")
                                .font(AtlasTypography.font(.headline, weight: .semibold))
                                .accessibilityAddTraits(.isHeader)
                            paragraph(lesson.observation)
                                .accessibilityIdentifier("model-guide-observation")
                            if let observation {
                                Button(action: observation.perform) {
                                    Label(observation.title, systemImage: observation.symbol)
                                        .font(AtlasTypography.font(.subheadline, weight: .semibold))
                                        .fixedSize(horizontal: false, vertical: true)
                                        .multilineTextAlignment(.leading)
                                        .padding(.horizontal, 10)
                                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                        .background(palette.surface, in: .rect(cornerRadius: 12))
                                        .contentShape(.rect)
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("model-guide-observe")
                                .padding(.top, 4)
                            }
                        }
                        .foregroundStyle(palette.selectionInk)
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(palette.selection, in: .rect(cornerRadius: palette.corner))
                    }
                    Toggle("仅显示此部件", isOn: $isolated)
                        .font(AtlasTypography.font(.body, weight: .medium))
                        .accessibilityIdentifier("model-isolate")
                    Divider()
                    VStack(alignment: .leading, spacing: 6) {
                        Text("建模说明")
                            .font(AtlasTypography.font(.headline, weight: .semibold))
                            .accessibilityAddTraits(.isHeader)
                        paragraph(part.detail)
                            .foregroundStyle(palette.muted)
                    }
                    if let parent {
                        link(parent, back: true)
                    }
                    if !part.children.isEmpty {
                        Text("包含的部件")
                            .font(AtlasTypography.font(.headline, weight: .semibold))
                            .accessibilityAddTraits(.isHeader)
                        ForEach(part.children) { link($0) }
                    }
                }
                .padding(palette.contentGap)
            }
            .id(part.id)
            .accessibilityIdentifier("model-guide-scroll")
        }
        .background(palette.surface)
        .foregroundStyle(palette.ink)
        .tint(palette.accent)
    }

    private func paragraph(_ text: String) -> some View {
        Text(text)
            .font(AtlasTypography.font(.body))
            .lineSpacing(4)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func link(_ target: AtlasPart, back: Bool = false) -> some View {
        Button { select(target.id) } label: {
            HStack(spacing: 8) {
                Label(back ? "回到\(target.label)" : target.label, systemImage: back ? "arrow.turn.up.left" : target.symbol)
                    .font(AtlasTypography.font(.body, weight: .medium))
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if !back {
                    Image(systemName: "chevron.forward")
                        .font(.caption.weight(.semibold))
                        .accessibilityHidden(true)
                }
            }
            .foregroundStyle(palette.accent)
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .frame(minHeight: 44)
            .background(palette.subtle, in: .rect(cornerRadius: palette.corner))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityHint("查看模型和部件详解")
        .accessibilityIdentifier("model-guide-link-\(target.id)")
    }
}
