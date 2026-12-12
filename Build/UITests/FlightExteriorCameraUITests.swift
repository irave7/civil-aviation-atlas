import UIKit
import XCTest

final class FlightExteriorCameraUITests: XCTestCase {
    override func setUp() {
        super.setUp()
        continueAfterFailure = false
    }

    #if !MAINLAND_DISTRIBUTION
    func testFlightTerrainTransition() {
        let app = XCUIApplication()
        for checkpoint in ["terrain", "enroute", "inbound"] {
            app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN",
                                   "-atlas.qa.flight", checkpoint, "-atlas.qa.full", "YES", "-atlas.flight.relief", "YES"]
            app.launch()
            XCUIDevice.shared.orientation = checkpoint == "enroute" ? .landscapeLeft : .portrait
            let view = item("simulator-exterior-view", in: app)
            let name = checkpoint == "enroute" ? "离线三维地形" : "地形重建"
            wait(for: "地形就绪", timeout: 40) {
                view.exists && view.label.contains(name) && view.value as? String != "正在载入三维模型"
            }
            screenshot("三维地形 · " + checkpoint)
            XCTAssertTrue(app.frame.insetBy(dx: -1, dy: -1).contains(view.frame), "画面 \(view.frame) 窗口 \(app.frame)")
            app.terminate()
        }
        XCUIDevice.shared.orientation = .portrait
    }

    func testPausedClimbRotation() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN",
                               "-atlas.qa.flight", "climb"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        let exterior = item("simulator-exterior-view", in: app)
        wait(for: "暂停爬升场景就绪", timeout: 30) {
            exterior.exists && exterior.label.contains("三维机场") && exterior.value as? String != "正在载入三维模型"
        }
        let zoom = app.buttons["simulator-exterior-zoom"]
        // Start both contacts within the stage, away from the adjacent scrolling controls.
        exterior.pinch(withScale: 3.2, velocity: 2)
        wait(for: "近景加载完成") { zoom.value as? String == "1.18" }
        exterior.pinch(withScale: 0.25, velocity: -1.5)
        wait(for: "使用远景") { zoom.value as? String == "0.72" }
        XCUIDevice.shared.orientation = .landscapeLeft
        wait(for: "横屏画面保持远景") { app.frame.width > app.frame.height && zoom.value as? String == "0.72" }
        let settled = expectation(description: "横屏场景稳定")
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { settled.fulfill() }
        wait(for: [settled], timeout: 5)
        XCTAssertTrue(app.frame.insetBy(dx: -1, dy: -1).contains(exterior.frame))
        screenshot("暂停爬升 · 横屏远景")
        XCUIDevice.shared.orientation = .portrait
        wait(for: "竖屏画面恢复") { app.frame.width < app.frame.height && zoom.value as? String == "0.72" }
        XCUIDevice.shared.orientation = .landscapeLeft
        wait(for: "再次旋转保留远景") { app.frame.width > app.frame.height && zoom.value as? String == "0.72" }
        let second = expectation(description: "重复切换后画面稳定")
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) { second.fulfill() }
        wait(for: [second], timeout: 5)
        screenshot("暂停爬升 · 再次旋转")
        XCUIDevice.shared.orientation = .portrait
    }

    func testFinalApproachAndLanding() {
        let app = XCUIApplication()
        for (stage, title) in [("approach", "北京首都 · 五边进近"), ("flare", "北京首都 · 拉平"), ("touchdown", "北京首都 · 接地减速")] {
            app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN",
                                   "-atlas.qa.flight", stage, "-atlas.qa.full", "YES"]
            app.launch()
            let exterior = item("simulator-exterior-view", in: app)
            wait(for: title, timeout: 35) {
                exterior.exists && exterior.label.contains("三维机场") && exterior.value as? String == "起落架放下"
            }
            let settled = expectation(description: "机外镜头就绪")
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { settled.fulfill() }
            wait(for: [settled], timeout: 4)
            screenshot(title)
            app.terminate()
        }
    }

    func testRunwayCheckpointAndCameraControls() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN",
                               "-atlas.qa.flight", "rotation", "-atlas.qa.full", "YES"]
        app.launch()
        let exterior = item("simulator-exterior-view", in: app)
        wait(for: "跑道和飞机三维场景就绪", timeout: 30) {
            exterior.exists && exterior.label.contains("三维机场") && exterior.value as? String == "起落架放下"
        }
        screenshot("虹桥 · 抬轮")
        let orbit = app.buttons["simulator-orbit"].firstMatch
        tap(orbit, description: "打开机外镜头菜单")
        tap(app.buttons["机尾追踪"].firstMatch, description: "切到机尾")
        wait(for: "机尾追踪已选中") { orbit.value as? String == "机尾追踪" }
        let point = exterior.coordinate(withNormalizedOffset: CGVector(dx: 0.68, dy: 0.49))
        let other = exterior.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.66))
        // Wait for the preset to finish interpolating before collecting the comparison view.
        let settled = expectation(description: "机尾视角稳定")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.1) { settled.fulfill() }
        wait(for: [settled], timeout: 4)
        screenshot("虹桥 · 沿跑道追踪")
        point.press(forDuration: 0.20, thenDragTo: other)
        screenshot("虹桥 · 手动镜头")
        wait(for: "手指环绕") { orbit.value as? String == "自由环绕" }
        exterior.doubleTap()
        wait(for: "双击返回跟拍") { orbit.value as? String == "自动跟拍" }
        tap(app.buttons["simulator-immersive-hold"], description: "展开视图中继续飞行")
        wait(for: "离地后收轮", timeout: 30) { exterior.value as? String == "起落架收起" }
        screenshot("虹桥 · 正爬升")
    }
    #endif

    func testExteriorAircraftAndTerrainRemainVisibleAfterRotation() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        app.openAtlasExploration()
        tap(app.buttons["exploration-route-PEK"].firstMatch, description: "京沪航线")
        let views = app.segmentedControls["simulator-camera"].firstMatch
        tap(views.buttons["机外"].firstMatch, description: "机外视角")

        let exterior = item("simulator-exterior-view", in: app)
        let telemetry = item("simulator-exterior-telemetry", in: app)
        XCTAssertTrue(telemetry.waitForExistence(timeout: 12))
        wait(for: "机外三维机场") { exterior.label.contains("三维机场") }

        assertView(exterior: exterior, telemetry: telemetry, in: app)
        screenshot("机外跟拍 · 竖屏")

        XCUIDevice.shared.orientation = .landscapeLeft
        wait(for: "横屏") { app.frame.width > app.frame.height }
        assertView(exterior: exterior, telemetry: telemetry, in: app)
        screenshot("机外跟拍 · 横屏")
        let expand = app.buttons["simulator-expand-stage"]
        tap(expand, description: "全屏展示")
        wait(for: "全屏飞行") { expand.label == "显示飞行面板" && !app.buttons["exploration-simulator-start"].exists }
        assertView(exterior: exterior, telemetry: telemetry, in: app)
        screenshot("三维机场 · 横屏全景")
        let orbit = app.buttons["simulator-orbit"].firstMatch
        tap(orbit, description: "打开机外镜头菜单")
        tap(app.buttons["机头迎视"].firstMatch, description: "切换机头迎视")
        wait(for: "预设机头镜头生效") { orbit.value as? String == "机头迎视" }
        screenshot("机头迎视 · 发动机和起落架")
        let from = exterior.coordinate(withNormalizedOffset: CGVector(dx: 0.6, dy: 0.44))
        let to = exterior.coordinate(withNormalizedOffset: CGVector(dx: 0.32, dy: 0.64))
        from.press(forDuration: 0.1, thenDragTo: to)
        wait(for: "手指环绕锁定机外镜头") { orbit.value as? String == "自由环绕" }
        screenshot("三维机场 · 自由环绕")
        exterior.doubleTap()
        wait(for: "双击返回自动跟拍") { orbit.value as? String == "自动跟拍" }
        tap(expand, description: "恢复飞行面板")
        wait(for: "恢复航程面板") { app.buttons["exploration-simulator-start"].exists }

        tap(views.buttons["航图"].firstMatch, description: "航图")
        tap(views.buttons["机外"].firstMatch, description: "返回机外视角")
        assertView(exterior: exterior, telemetry: telemetry, in: app)
        XCUIDevice.shared.orientation = .portrait
    }

    func testAirfieldFollowsFlightFromDepartureToArrival() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        app.openAtlasExploration()
        tap(app.buttons["exploration-route-PEK"].firstMatch, description: "京沪航线")
        let views = app.segmentedControls["simulator-camera"].firstMatch
        tap(views.buttons["机外"].firstMatch, description: "机外视角")
        tap(app.buttons["exploration-simulator-start"], description: "开始飞行")

        let exterior = item("simulator-exterior-view", in: app)
        let phase = item("simulator-phase", in: app)
        let ground = item("simulator-ground-stage", in: app)
        let rate = app.buttons["simulator-rate"].firstMatch
        tap(rate, description: "模拟倍速")
        wait(for: "进入起飞滑跑", timeout: 60) {
            ground.exists && ground.label.contains("起飞滑跑") && exterior.label.contains("三维机场")
        }
        screenshot("起飞滑跑 · 上海虹桥机场三维跑道")
        wait(for: "离开本场进入巡航", timeout: 90) {
            phase.exists && phase.label.contains("巡航") && !exterior.label.contains("三维机场")
        }
        screenshot("巡航 · 从本场三维空间过渡至航线")
        wait(for: "着陆后进入目的地三维机场", timeout: 120) {
            exterior.label.contains("三维机场") && (ground.exists || app.staticTexts["飞行记录"].exists)
        }
        screenshot("抵达北京首都 · 目的地三维机场")
        XCTAssertTrue(app.staticTexts["飞行记录"].firstMatch.waitForExistence(timeout: 90))
    }

    func testTakeoffZoomLimitsOnMapAndExterior() {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }
        app.openAtlasExploration()
        tap(app.buttons["exploration-route-PEK"].firstMatch, description: "京沪航线")
        let views = app.segmentedControls["simulator-camera"].firstMatch
        let ground = item("simulator-ground-stage", in: app)
        let phase = item("simulator-phase", in: app)
        let pause = app.buttons["simulator-pause"]
        tap(app.buttons["exploration-simulator-start"], description: "开始飞行")
        tap(app.buttons["simulator-rate"], description: "模拟倍速")
        wait(for: "进入跑道实际滑跑", timeout: 80) { ground.exists && ground.label == "起飞滑跑" }
        tap(pause, description: "暂停滑跑")
        #if !MAINLAND_DISTRIBUTION || MAINLAND_APPROVED_MAPS
        let globe = item("simulator-globe", in: app)
        let miniature = item("simulator-map-aircraft-3d", in: app)
        wait(for: "航图飞机可见") { miniature.exists && globe.frame.intersects(miniature.frame) }
        for _ in 0..<2 { globe.pinch(withScale: 3.5, velocity: 3) }
        let closeMapWidth = miniature.frame.width
        XCTAssertLessThanOrEqual(closeMapWidth, globe.frame.width * 0.40 + 1)
        screenshot("起飞滑跑 · 航图近景")
        for _ in 0..<3 { globe.pinch(withScale: 0.25, velocity: -3) }
        wait(for: "地球缩小时保留可读的飞机") {
            miniature.exists && miniature.frame.width >= 36 && miniature.frame.width < closeMapWidth - 1
        }
        screenshot("起飞滑跑 · 航图远景")
        #endif
        tap(views.buttons["机外"], description: "机外跟拍")
        let exterior = item("simulator-exterior-view", in: app)
        let zoom = app.buttons["simulator-exterior-zoom"]
        wait(for: "同一场景中的三维机场与飞机") { exterior.label.contains("三维机场") && exterior.value as? String == "起落架放下" }
        exterior.pinch(withScale: 4, velocity: 3)
        wait(for: "机外近端边界") { zoom.value as? String == "1.18" }
        screenshot("起飞滑跑 · 跑道机外最近视距")
        exterior.pinch(withScale: 0.20, velocity: -3)
        wait(for: "机外远端边界") { zoom.value as? String == "0.72" }
        screenshot("起飞滑跑 · 跑道机外最远视距")
        tap(app.buttons["simulator-rate"], description: "恢复正常速度观察离地")
        tap(pause, description: "继续起飞")
        wait(for: "进入离地阶段", timeout: 60) { phase.exists && phase.label.contains("离地与爬升") }
        tap(pause, description: "暂停初始爬升")
        XCUIDevice.shared.orientation = .landscapeLeft
        wait(for: "旋转维持机外视距") { app.frame.width > app.frame.height && zoom.value as? String == "0.72" }
        screenshot("初始爬升 · 横屏机外最远视距")
        exterior.pinch(withScale: 3.2, velocity: 2)
        exterior.pinch(withScale: 3.2, velocity: 2)
        wait(for: "横屏离地近端边界") { zoom.value as? String == "1.18" }
        screenshot("初始爬升 · 横屏机外最近视距")
        XCTAssertTrue(zoom.exists && zoom.isEnabled)
        XCTAssertTrue(app.frame.insetBy(dx: -1, dy: -1).contains(zoom.frame))
        XCTAssertGreaterThanOrEqual(zoom.frame.height, 44)
        let diagnostic = XCTAttachment(string: "按钮 \(zoom.frame)，自动命中 \(zoom.isHittable)，应用 \(app.frame)\n\(app.debugDescription)")
        diagnostic.name = "横屏倍率按钮命中"
        diagnostic.lifetime = .keepAlways
        add(diagnostic)
        zoom.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        wait(for: "标准取景") { zoom.value as? String == "1.00" }
    }

    private func assertView(exterior: XCUIElement, telemetry: XCUIElement, in app: XCUIApplication) {
        wait(for: "机外三维模型和飞行数据") {
            telemetry.exists && exterior.exists
                && exterior.label.contains("C919")
                && (exterior.value as? String) == "起落架放下"
        }
        XCTAssertTrue(app.frame.insetBy(dx: -1, dy: -1).contains(exterior.frame))
        XCTAssertTrue(exterior.frame.insetBy(dx: -1, dy: -1).contains(telemetry.frame))
    }

    private func item(_ id: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    private func wait(for description: String, timeout: TimeInterval = 15, when ready: @escaping () -> Bool) {
        let predicate = NSPredicate { _, _ in ready() }
        let expectation = XCTNSPredicateExpectation(predicate: predicate, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [expectation], timeout: timeout), .completed, description)
    }

    private func tap(_ element: XCUIElement, description: String) {
        wait(for: "无法点按\(description)") { element.exists && element.isHittable && element.isEnabled }
        element.tap()
    }

    private func screenshot(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
