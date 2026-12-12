import UIKit
import XCTest

final class FlightDeckUITests: XCTestCase {
    #if !MAINLAND_DISTRIBUTION
    func testFlightDeckControls() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)", "-AppleLocale", "zh_CN",
                               "-atlas.qa.flight", "climb"]
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }

        let assist = app.buttons["simulator-assist"].firstMatch
        let throttle = app.descendants(matching: .any).matching(identifier: "simulator-throttle").firstMatch
        let stick = app.descendants(matching: .any).matching(identifier: "simulator-stick").firstMatch
        let landing = app.buttons["simulator-flap-landing"].firstMatch
        let gear = app.buttons["simulator-gear"].firstMatch
        let neutral = "俯仰 0°，坡度 0°"
        expect("以暂停的自动爬升进入飞行台", timeout: 40) {
            assist.exists && assist.isHittable && assist.value as? String == "导览"
        }
        assist.tap()
        expect("接管后可以操纵推力和姿态") {
            assist.value as? String == "手动" && throttle.exists && stick.exists
                && throttle.isHittable && stick.isHittable && throttle.isEnabled && stick.isEnabled
        }
        let previousPower = throttle.value as? String
        drag(throttle, from: CGVector(dx: 0.5, dy: 0.23), to: CGVector(dx: 0.5, dy: 0.64))
        expect("推力杆回拉后读数降低") {
            guard let original = previousPower, let current = throttle.value as? String,
                  let before = Int(original.dropLast()), let after = Int(current.dropLast()) else { return false }
            return current.hasSuffix("%") && after >= 0 && after < before
        }
        let adjustedPower = throttle.value as? String
        let previousTrim = stick.value as? String
        drag(stick, from: CGVector(dx: 0.48, dy: 0.41), to: CGVector(dx: 0.76, dy: 0.62))
        expect("斜向拉杆后姿态指令同时改变，推力保持") {
            guard let trim = stick.value as? String, let previous = previousTrim else { return false }
            let values = trim.split(separator: "，"), old = previous.split(separator: "，")
            return values.count == 2 && old.count == 2 && values[0] != old[0] && values[1] != old[1]
                && throttle.value as? String == adjustedPower
        }
        capture("手动爬升 · 操纵杆与推力")
        // Tap the centre of the grip itself, above the pitch/bank legend.
        let grip = stick.coordinate(withNormalizedOffset: CGVector(dx: 0.50, dy: 0.41))
        grip.doubleTap()
        expect("双击平飞") { stick.value as? String == neutral }

        expect("可以选择着陆档") { landing.exists && landing.isHittable && !landing.isSelected }
        landing.tap()
        expect("着陆襟翼到位") { landing.isSelected }
        expect("爬升时起落架手柄在收起位") {
            gear.exists && gear.isHittable && gear.value as? String == "收起"
        }
        gear.tap()
        expect("放下起落架") { gear.value as? String == "放下" }
        capture("飞行台 · 竖屏")

        XCUIDevice.shared.orientation = .landscapeLeft
        expect("旋转后左右手操纵件留在可操作的画面内") {
            let window = app.frame.insetBy(dx: -1, dy: -1)
            return window.width > window.height && [throttle, stick, gear, landing, assist].allSatisfy {
                $0.exists && $0.isHittable && window.contains($0.frame)
            }
        }
        XCTAssertEqual(stick.value as? String, neutral)
        XCTAssertEqual(throttle.value as? String, adjustedPower)
        XCTAssertEqual(gear.value as? String, "放下")
        XCTAssertTrue(landing.isSelected)
        capture("飞行台 · 横屏")
        assist.tap()
        expect("重新进入导览") { assist.value as? String == "导览" }
        capture("导览重新接管")
        app.buttons["simulator-expand-stage"].firstMatch.tap()
        let takeControl = app.buttons["simulator-take-control"].firstMatch
        let hold = app.descendants(matching: .any).matching(identifier: "simulator-immersive-hold").firstMatch
        expect("全屏自动飞行让出操纵区") { takeControl.isHittable && !stick.exists && hold.exists }
        XCTAssertTrue(hold.waitForExistence(timeout: 10))
        hold.tap()
        expect("全屏继续飞行") { hold.exists && hold.label.contains("暂停") }
        capture("全屏自动飞行")
        takeControl.tap()
        expect("直接接手且继续飞行") {
            assist.value as? String == "手动" && stick.isEnabled && throttle.isEnabled
                && app.buttons["simulator-pause"].firstMatch.label.contains("暂停")
        }
        capture("飞行中接手")
    }

    private func drag(_ control: XCUIElement, from: CGVector, to: CGVector) {
        let start = control.coordinate(withNormalizedOffset: from)
        start.press(forDuration: 0.15, thenDragTo: control.coordinate(withNormalizedOffset: to))
    }

    private func expect(_ message: String, timeout: TimeInterval = 15, _ condition: @escaping () -> Bool) {
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in condition() }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: timeout), .completed, message)
    }

    private func capture(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
    #endif
}
