import XCTest

/// Uses the app in the simulator as a person would, by typing. Speech and calls need a real iPhone.
final class TilluUITests: XCTestCase {
    private let app = XCUIApplication()
    private let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() {
        continueAfterFailure = true
        app.launchArguments = ["-fresh"]
        app.launch()
    }

    private func say(_ text: String) {
        let field = app.textFields["request"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        field.tap()
        field.typeText(text + "\n")
    }

    /// Say it, allow what iOS asks for, and wait for an answer with these words.
    private func check(_ text: String, _ wanted: String, wait: TimeInterval = 8, file: StaticString = #filePath, line: UInt = #line) {
        say(text)
        let answer = app.staticTexts.matching(NSPredicate(format: "identifier == 'tillu' AND label CONTAINS %@", wanted)).firstMatch
        let end = Date.now.addingTimeInterval(wait)
        while !answer.exists, Date.now < end {
            allow()
            RunLoop.current.run(until: .now + 0.3)
        }
        let last = app.staticTexts.matching(identifier: "tillu").allElementsBoundByIndex.last?.label ?? "nothing"
        print("CHECK \(answer.exists ? "ok  " : "FAIL") \(text) -> \(last.replacingOccurrences(of: "\n", with: " / "))")
        XCTAssertTrue(answer.exists, "\(text): \(last)", file: file, line: line)
    }

    /// Say yes to what iOS asks.
    private func allow() {
        let alert = phone.alerts.firstMatch
        guard alert.exists else { return }
        let buttons = alert.buttons.allElementsBoundByIndex
        print("ASKS \(alert.label.replacingOccurrences(of: "\n", with: " ")) \(buttons.map(\.label))")
        (buttons.first { ["Allow", "Allow Full Access", "Open", "OK", "Continue"].contains($0.label) } ?? buttons.last)?.tap()
        RunLoop.current.run(until: .now + 0.5)
    }

    private func picture(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        (shot.name, shot.lifetime) = (name, .keepAlways)
        add(shot)
    }

    func testTalking() throws {
        picture("1-start")
        check("what is 25 times 48", "1,200")
        check("set a timer", "For how long?")
        check("thanks", "You're welcome")
    }

    func testTimersAndAlarms() throws {
        if #available(iOS 27, *) {
            throw XCTSkip("The simulator of iOS 27 refuses alarms without asking. A real iPhone asks. iOS 26 shows that they work.")
        }
        check("set a timer for 5 minutes", "Timer for 5 minutes", wait: 15)
        picture("2-timer")
        check("make it 10", "Timer for 10 minutes")
        check("cancel it", "Cancelled the timer")
        check("start a 9 minute timer for the pasta", "Timer for 9 minutes, Pasta")
        check("how much time is left on my timer", "left.")
        check("set an alarm for every weekday at 7", "every weekday at 7:00")
        check("cancel it", "Cancelled the alarm")
        check("wake me up at 6:30 tomorrow", "Alarm for tomorrow at 6:30")
        check("turn off my alarms", "Cancelled the alarm")
        check("set a timer", "For how long?")
        check("20 seconds", "Timer for 20 seconds")
        picture("3-talk")
    }

    func testRemindersAndCalendar() {
        check("remind me to buy bread tomorrow at 9 am", "Reminder: “Buy bread”, tomorrow at 9:00", wait: 15)
        check("no, milk", "Reminder: “Buy milk”, tomorrow at 9:00")
        check("actually at 10", "tomorrow at 10:00")
        check("cancel it", "Cancelled the reminder “Buy milk”")
        check("add an event tomorrow at 3 pm called Dentist", "“Dentist”, tomorrow at 3:00", wait: 15)
        check("no, at 4", "tomorrow at 4:00")
        check("what's on my calendar tomorrow", "4:00")
        check("cancel it", "Cancelled the event “Dentist”")
        check("remind me every day at 9 am to drink water", "every day at 9:00")
        check("what are my reminders", "Drink water")
        picture("4-reminders")
    }

    func testRoutinesAndLimits() {
        check("when I say tea, set a timer for 3 minutes and open Maps", "Saved. Say “tea”")
        check("what routines do I have", "Tea: set a timer")
        check("turn on bluetooth", "Apple does not let apps do that")
        check("close Instagram", "Apple does not let one app close another")
        check("turn on the torch", "no torch")
        check("text Kate Bell saying hello", "can't send messages", wait: 15)
        check("call Kate", "can't call", wait: 12)
        check("what can you do", "Say things like")
        picture("5-limits")
        app.buttons["Settings"].tap()
        XCTAssertTrue(app.staticTexts["Tea"].waitForExistence(timeout: 5))
        picture("6-settings")
        app.buttons["Done"].tap()
    }

    /// Something the rules do not know goes to Apple's model, or says that there is none.
    func testTheModel() {
        say("why is the sky blue")
        let answer = app.staticTexts.matching(identifier: "tillu").firstMatch
        XCTAssertTrue(answer.waitForExistence(timeout: 60))
        print("CHECK model: \(answer.label)")
        picture("7-model")
    }

    /// Nobody speaks here, but the button has to ask for the microphone, listen, and stop by itself.
    func testTheMicrophone() {
        app.buttons["Talk"].tap()
        for _ in 0..<12 {
            RunLoop.current.run(until: .now + 0.5)
            allow()
        }
        picture("9-microphone")
        let label = app.staticTexts.matching(identifier: "tillu").allElementsBoundByIndex.last?.label ?? "no message"
        print("CHECK microphone: \(app.staticTexts["Listening"].exists ? "listening" : label)")
        XCTAssertEqual(app.state, .runningForeground)
        RunLoop.current.run(until: .now + 9)
        XCTAssertTrue(app.staticTexts["Tap and talk"].exists || app.staticTexts["Say “Tillu”, or tap"].exists)
        check("what is 2 plus 2", "= 4")
    }

    /// Does the other app really come to the front? The simulator has only some of Apple's apps.
    func testOpeningOtherApps() {
        for (said, name) in [("open Maps", "Maps"), ("directions to Bondi Beach by train", "Maps"), ("open Reminders", "reminders"), ("open Messages", "MobileSMS"),
                             ("open Settings", "Preferences"), ("open Shortcuts", "shortcuts"), ("find a coffee shop near me", "Maps"), ("google lofi beats", "mobilesafari"),
                             ("search YouTube for lofi beats", "mobilesafari")] {
            say(said)
            let other = XCUIApplication(bundleIdentifier: "com.apple.\(name)")
            let end = Date.now.addingTimeInterval(60)  // the first start of an app is slow in the simulator
            while other.state != .runningForeground, Date.now < end {
                allow()
                RunLoop.current.run(until: .now + 0.5)
            }
            print("CHECK \(other.state == .runningForeground ? "ok  " : "FAIL") \(said) -> \(name)")
            XCTAssertEqual(other.state, .runningForeground, said)
            RunLoop.current.run(until: .now + 2)
            if said.hasPrefix("directions") { picture("8-directions") }
            app.activate()
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 20))
        }
    }
}
