import UIKit
import XCTest

final class UniversalAtlasUITests: XCTestCase {
    override func setUp() {
        super.setUp()
        continueAfterFailure = false
    }

    func testUniversalAirportEntryAndDistributionControls() {
        let app = launchAtlas()
        #if MAINLAND_DISTRIBUTION && !MAINLAND_APPROVED_MAPS
        XCTAssertTrue(control("mainland-airport-browse", in: app).waitForExistence(timeout: 20))
        XCTAssertFalse(control("world-globe", in: app).exists)
        attachScreenshot(app.screenshot(), named: "大陆版机场浏览首页")
        #else
        XCTAssertTrue(control("world-globe", in: app).waitForExistence(timeout: 20))
        #endif

        tap("globe-featured-HKG", in: app, allowsCenterTap: true)
        #if MAINLAND_DISTRIBUTION
        XCTAssertTrue(control("airport-localized-title", in: app).waitForExistence(timeout: 15))
        XCTAssertFalse(control("airport-mode-model", in: app).exists)
        XCTAssertFalse(control("airport-mode-plan", in: app).exists)
        XCTAssertFalse(control("airport-mode-imagery", in: app).exists)
        XCTAssertFalse(control("model-viewport", in: app).exists)
        attachScreenshot(app.screenshot(), named: "大陆版香港国际机场资料")
        tap("airport-mode-routes", in: app)
        XCTAssertTrue(control("route-search-field", in: app).waitForExistence(timeout: 15))
        XCTAssertFalse(control("hkg-open-history", in: app).exists)
        XCTAssertFalse(control("airport-live-departures", in: app).exists)
        XCTAssertFalse(control("airport-live-arrivals", in: app).exists)
        #else
        XCTAssertTrue(control("model-viewport", in: app).waitForExistence(timeout: 20))
        XCTAssertTrue(control("airport-mode-model", in: app).exists)
        XCTAssertTrue(control("airport-mode-plan", in: app).exists)
        XCTAssertTrue(control("airport-mode-imagery", in: app).exists)
        attachScreenshot(app.screenshot(), named: "香港国际机场三维模型")
        #endif
    }

    #if MAINLAND_DISTRIBUTION && !MAINLAND_APPROVED_MAPS
    func testOfflineHomeOpensSavedAirportAircraftAndExploration() {
        let app = launchAtlas(extra: ["-AtlasFavoriteIDs.airport", "(FOC)", "-AtlasFavoriteIDs.aircraft", "(c919)"])
        let home = app.scrollViews["mainland-airport-browse"].firstMatch
        XCTAssertTrue(home.waitForExistence(timeout: 15))
        attachScreenshot(app.screenshot(), named: "大陆首页 · 收藏与探索")

        tap("globe-featured-FOC", in: app)
        let airport = control("airport-localized-title", in: app)
        XCTAssertTrue(airport.waitForExistence(timeout: 15))
        XCTAssertTrue(airport.label.contains("福州"))
        openDirectory(in: app)
        tap("entry-globe", in: app)

        let aircraft = home.buttons.matching(NSPredicate(format: "label CONTAINS %@", "C919")).firstMatch
        XCTAssertTrue(aircraft.waitForExistence(timeout: 15))
        aircraft.tap()
        XCTAssertTrue(control("model-viewport", in: app).waitForExistence(timeout: 20))
        openDirectory(in: app)
        tap("entry-globe", in: app)

        let explore = home.buttons["进入探索"].firstMatch
        XCTAssertTrue(explore.waitForExistence(timeout: 15))
        explore.tap()
        app.selectExplorationCategory("机场")
        XCTAssertTrue(control("flight-airport-chapter-SHA", in: app).waitForExistence(timeout: 15))
    }
    #endif

    func testUniversalAircraftControlsAndPrivacy() {
        let app = launchAtlas()
        openDirectory(in: app)
        tap("entry-privacy", in: app)
        let privacy = control("atlas-privacy", in: app)
        XCTAssertTrue(privacy.waitForExistence(timeout: 15))
        attachScreenshot(app.screenshot(), named: "隐私与数据")
        let clearFavorites = control("privacy-clear-favorites", in: app)
        for _ in 0..<4 where !clearFavorites.exists { privacy.swipeUp() }
        XCTAssertTrue(clearFavorites.exists)

        openDirectory(in: app)
        tap("entry-aircraft", in: app)
        tap("aircraft-a350-900", in: app)
        let viewport = control("model-viewport", in: app)
        XCTAssertTrue(viewport.waitForExistence(timeout: 20))
        XCTAssertTrue(control("aircraft-mode-model", in: app).exists)
        attachScreenshot(app.screenshot(), named: "A350-900 外观与模型展台")
        viewport.doubleTap()
        waitForMode("透视", in: app)
        viewport.tap(withNumberOfTaps: 2, numberOfTouches: 2)
        waitForMode("剖视", in: app)
        viewport.tap(withNumberOfTaps: 2, numberOfTouches: 2)
        waitForMode("外观", in: app)
        let originalViewport = viewport.frame
        tap("model-mode-拆分", in: app, allowsCenterTap: true)
        let separation = app.sliders["model-separation"].firstMatch
        XCTAssertTrue(separation.waitForExistence(timeout: 10))
        XCTAssertEqual(viewport.frame, originalViewport, "拆分控件出现时应保留整个 3D 操作区域")
        XCTAssertTrue(viewport.frame.insetBy(dx: -1, dy: -1).contains(separation.frame))
        XCTAssertTrue(control("model-split-zoom", in: app).exists)
        attachScreenshot(app.screenshot(), named: "A350-900 拆分与镜头缩放")

        tap("model-parts", in: app, allowsCenterTap: true)
        XCTAssertTrue(control("part-overview", in: app).waitForExistence(timeout: 12))
        if UIDevice.current.userInterfaceIdiom == .phone {
            tap("model-parts-sheet-done", in: app)
            XCUIDevice.shared.orientation = .landscapeLeft
            let landscape = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                app.frame.width > app.frame.height && viewport.exists && viewport.frame.width > viewport.frame.height
            }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [landscape], timeout: 15), .completed)
            XCTAssertTrue(control("model-split-zoom", in: app).exists)
            attachScreenshot(XCUIScreen.main.screenshot(), named: "iPhone 横屏客机拆分")
            XCUIDevice.shared.orientation = .portrait
        }
    }

    #if !MAINLAND_DISTRIBUTION
    func testExpandedFleet() {
        let app = XCUIApplication()
        checkFleet(["a380-800", "b747-8i", "b787-9"], app: app)
    }

    func testNewFleetAndCabins() {
        checkFleet(UIDevice.current.userInterfaceIdiom == .pad ? ["a340-600", "b777-200lr"] : ["a321xlr", "b737-500"],
                   app: XCUIApplication())
    }

    private func checkFleet(_ ids: [String], app: XCUIApplication) {
        for id in ids {
            app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN", "-atlas.qa.aircraft", id]
            app.launch()
            XCUIDevice.shared.orientation = .portrait
            let viewport = control("model-viewport", in: app)
            XCTAssertTrue(viewport.waitForExistence(timeout: 25))
            if app.buttons["aircraft-model-options"].exists { tap("aircraft-model-options", in: app) }
            tap("aircraft-blender-toggle", in: app)
            XCTAssertTrue(viewport.waitForExistence(timeout: 25))
            XCTAssertFalse(app.alerts.firstMatch.exists)
            viewport.doubleTap()
            waitForMode("透视", in: app)
            attachScreenshot(XCUIScreen.main.screenshot(), named: "\(id) · 透视")
            tap("model-mode-内部", in: app, allowsCenterTap: true)
            waitForMode("内部", in: app)
            tap("model-interior-view", in: app, allowsCenterTap: true)
            attachScreenshot(XCUIScreen.main.screenshot(), named: "\(id) · 主舱")
            if ["a380-800", "b747-8i"].contains(id) {
                tap("model-switch-deck", in: app, allowsCenterTap: true)
                XCUIDevice.shared.orientation = .landscapeLeft
                XCTAssertTrue(control("model-switch-deck", in: app).waitForExistence(timeout: 10))
                attachScreenshot(XCUIScreen.main.screenshot(), named: "\(id) · 上层")
                tap("model-switch-deck", in: app, allowsCenterTap: true)
            }
            tap("model-mode-拆分", in: app, allowsCenterTap: true)
            waitForMode("拆分", in: app)
            attachScreenshot(XCUIScreen.main.screenshot(), named: "\(id) · 拆分")
            app.terminate()
        }
    }

    func testExpandedTerminals() {
        checkTerminals(["FOC", "LHR", "ZWLT", "PEK", "HKG"])
    }

    func testNewTerminalInteriors() {
        checkTerminals(UIDevice.current.userInterfaceIdiom == .pad ? ["HET", "LHR"] : ["ZZH", "CN-GA-1005"])
    }

    func testHallCloseUp() {
        checkTerminals(UIDevice.current.userInterfaceIdiom == .pad ? ["PEK", "LHR"] : ["ZWLT", "FOC"])
    }

    private func checkTerminals(_ codes: [String]) {
        let app = XCUIApplication()
        for code in codes {
            app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN", "-atlas.qa.airport", code]
            app.launch()
            XCUIDevice.shared.orientation = .portrait
            let viewport = control("model-viewport", in: app)
            XCTAssertTrue(viewport.waitForExistence(timeout: 30))
            if code == "HKG" {
                tap("hkg-model-toggle", in: app, allowsCenterTap: true)
                XCTAssertTrue(viewport.waitForExistence(timeout: 30))
            }
            tap("model-parts", in: app, allowsCenterTap: true)
            tap("part-site-terminals", in: app, allowsCenterTap: true)
            if code == "ZWLT" {
                let terminal = "part-site-terminals-illustrative-ZWLT"
                tap(terminal, in: app, allowsCenterTap: true)
                tap(terminal + "-Roof", in: app, allowsCenterTap: true)
                XCTAssertTrue(control(terminal + "-Roof", in: app).isSelected)
                tap(terminal, in: app, allowsCenterTap: true)
            }
            if control("model-parts-sheet-done", in: app).exists { tap("model-parts-sheet-done", in: app) }
            attachScreenshot(XCUIScreen.main.screenshot(), named: "\(code) · 航站楼")
            tap("model-mode-内部", in: app, allowsCenterTap: true)
            waitForMode("内部", in: app)
            tap("model-interior-view", in: app, allowsCenterTap: true)
            XCUIDevice.shared.orientation = .landscapeLeft
            XCTAssertTrue(viewport.waitForExistence(timeout: 20))
            attachScreenshot(XCUIScreen.main.screenshot(), named: "\(code) · 候机区")
            tap("model-mode-拆分", in: app, allowsCenterTap: true)
            waitForMode("拆分", in: app)
            app.terminate()
        }
    }

    func testBlenderModels() {
        let app = XCUIApplication()
        let locale = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"]
        app.launchArguments = locale + ["-atlas.qa.aircraft", "c919"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        let viewport = control("model-viewport", in: app)
        XCTAssertTrue(viewport.waitForExistence(timeout: 20))
        if app.buttons["aircraft-model-options"].exists { tap("aircraft-model-options", in: app) }
        tap("aircraft-blender-toggle", in: app)
        XCTAssertTrue(viewport.waitForExistence(timeout: 20))
        XCTAssertFalse(app.alerts.firstMatch.exists)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "C919 · Blender 外形")
        tap("model-mode-内部", in: app, allowsCenterTap: true)
        waitForMode("内部", in: app)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "C919 · 内部")
        tap("model-interior-view", in: app, allowsCenterTap: true)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "C919 · 客舱视角")
        tap("model-mode-剖视", in: app, allowsCenterTap: true)
        waitForMode("剖视", in: app)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "C919 · 真实网格剖视")
        tap("model-mode-拆分", in: app, allowsCenterTap: true)
        waitForMode("拆分", in: app)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "C919 · 分件")
        app.terminate()
        app.launchArguments = locale + ["-atlas.qa.airport", "PKX"]
        app.launch()
        XCTAssertTrue(viewport.waitForExistence(timeout: 25))
        tap("model-parts", in: app, allowsCenterTap: true)
        tap("part-site-terminals", in: app, allowsCenterTap: true)
        let close = control("model-parts-sheet-done", in: app)
        if close.exists { tap("model-parts-sheet-done", in: app) }
        attachScreenshot(XCUIScreen.main.screenshot(), named: "大兴 · 航站楼")
        tap("model-mode-内部", in: app, allowsCenterTap: true)
        waitForMode("内部", in: app)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "大兴 · 结构与内部")
        tap("model-interior-view", in: app, allowsCenterTap: true)
        attachScreenshot(XCUIScreen.main.screenshot(), named: "大兴 · 近看候机区")
    }
    #endif

    func testAircraftWingAndSpoilerGuide() {
        let app = launchAtlas()
        openDirectory(in: app)
        tap("entry-aircraft", in: app)
        tap("aircraft-a350-900", in: app)
        checkPartGuide("wing-right", child: "wing-right-spoilers", name: "扰流板",
                       explanation: "升力", in: app)
    }

    #if !MAINLAND_DISTRIBUTION
    func testAirportTerminalAndCheckInGuide() {
        let app = launchAtlas()
        tap("globe-featured-HKG", in: app, allowsCenterTap: true)
        checkPartGuide("hkg-terminal", child: "hkg-checkin", name: "值机大堂",
                       explanation: "行李", in: app)
    }
    #endif

    private func checkPartGuide(_ parent: String, child: String, name: String,
                                explanation: String, in app: XCUIApplication) {
        XCTAssertTrue(control("model-viewport", in: app).waitForExistence(timeout: 20))
        tap("model-parts", in: app, allowsCenterTap: true)
        tap("part-\(parent)", in: app)
        tap("model-guide-open", in: app)
        let scroll = control("model-guide-scroll", in: app)
        XCTAssertTrue(scroll.waitForExistence(timeout: 10))
        let link = app.buttons["model-guide-link-\(child)"].firstMatch
        for _ in 0..<6 {
            if link.exists && link.isHittable { break }
            scroll.swipeUp(velocity: .slow)
        }
        tap("model-guide-link-\(child)", in: app)
        let text = control("model-guide-explanation", in: app)
        XCTAssertTrue(text.waitForExistence(timeout: 10))
        XCTAssertTrue(text.label.contains(explanation))
        XCTAssertGreaterThanOrEqual(text.frame.minX, app.frame.minX)
        XCTAssertLessThanOrEqual(text.frame.maxX, app.frame.maxX)
        XCTAssertTrue(control("model-guide-title", in: app).label.contains(name))
        attachScreenshot(app.screenshot(), named: "\(name)详解")
        tap("model-guide-directory", in: app)
        XCTAssertTrue(control("part-\(child)", in: app).waitForExistence(timeout: 10))
        let done = control("model-parts-sheet-done", in: app)
        if done.exists { tap("model-parts-sheet-done", in: app) }
        let chip = control("model-part-guide", in: app)
        XCTAssertTrue(chip.waitForExistence(timeout: 10))
        XCTAssertTrue(chip.label.contains(name))
        attachScreenshot(app.screenshot(), named: "\(name)三维模型")
        tap("model-part-guide", in: app, allowsCenterTap: true)
        XCTAssertTrue(text.waitForExistence(timeout: 10))
        XCTAssertTrue(text.label.contains(explanation))
        let button = app.buttons["model-guide-observe"].firstMatch
        for _ in 0..<3 {
            if button.exists && button.isHittable { break }
            scroll.swipeUp(velocity: .slow)
        }
        tap("model-guide-observe", in: app)
        waitForMode(parent == "hkg-terminal" ? "剖视" : "拆分", in: app)
        attachScreenshot(app.screenshot(), named: "\(name)所在结构")
    }

    private func launchAtlas(extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN"] + extra
        app.launch()
        XCUIDevice.shared.orientation = UIDevice.current.userInterfaceIdiom == .phone ? .portrait : .landscapeLeft
        XCTAssertTrue(control("atlas-sidebar-toggle", in: app).waitForExistence(timeout: 20))
        return app
    }

    private func openDirectory(in app: XCUIApplication) {
        let directory = control("entry-airports", in: app)
        if !directory.exists || !directory.isHittable {
            tap("atlas-sidebar-toggle", in: app)
        }
        XCTAssertTrue(directory.waitForExistence(timeout: 15))
    }

    private func control(_ id: String, in app: XCUIApplication) -> XCUIElement {
        let button = app.buttons.matching(identifier: id).firstMatch
        return button.exists ? button : app.descendants(matching: .any).matching(identifier: id).firstMatch
    }

    private func tap(_ id: String, in app: XCUIApplication, allowsCenterTap: Bool = false) {
        let element = control(id, in: app)
        if id == "entry-privacy" {
            let sidebar = app.descendants(matching: .any).matching(identifier: "atlas-directory-list").firstMatch
            if sidebar.exists {
                for _ in 0..<5 {
                    if element.exists && element.isHittable { break }
                    sidebar.swipeUp(velocity: .slow)
                }
            }
        }
        if allowsCenterTap {
            XCTAssertTrue(element.waitForExistence(timeout: 15), "找不到 \(id)")
            if !element.isHittable {
                // Glass controls over a map or native 3D canvas may lack an inferred accessibility hit point.
                element.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
                return
            }
        }
        let visible = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            element.exists && element.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [visible], timeout: 15), .completed, "无法点按 \(id)")
        element.tap()
    }

    private func waitForMode(_ mode: String, in app: XCUIApplication) {
        let selectedMode = control("model-mode-\(mode)", in: app)
        let selection = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            selectedMode.exists && selectedMode.isSelected
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [selection], timeout: 10), .completed)
    }

    private func attachScreenshot(_ screenshot: XCUIScreenshot, named name: String) {
        let attachment = XCTAttachment(screenshot: screenshot)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
