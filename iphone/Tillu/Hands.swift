import AlarmKit
import AVFoundation
import Contacts
import EventKit
import MediaPlayer
import MessageUI
import SwiftUI
import TilluKit

/// Does things on the phone, with what Apple offers to every app. Messages and mail are only written: you press Send.
@MainActor
final class Hands: NSObject {
    private unowned let session: Session
    private let store = EKEventStore()
    /// What the last request made, so that a correction or "cancel it" can take it back.
    private var made: [Made] = []
    private var sent: CheckedContinuation<MessageComposeResult, Never>?

    private enum Made { case alarm(UUID, timer: Bool), reminder(EKReminder), event(EKEvent) }

    init(session: Session) { self.session = session }

    /// Take back what the last request made. nil when it made nothing that can be taken back.
    @discardableResult
    func undo() async -> String? {
        var gone: [String] = []
        for each in made.reversed() {
            switch each {
            case .alarm(let id, let timer):
                try? AlarmManager.shared.cancel(id: id)
                Countdowns.shared.remove(id)
                gone.append(timer ? "the timer" : "the alarm")
            case .reminder(let reminder):
                if (try? store.remove(reminder, commit: true)) != nil { gone.append("the reminder “\(reminder.title ?? "")”") }
            case .event(let event):
                if (try? store.remove(event, span: .thisEvent)) != nil { gone.append("the event “\(event.title ?? "")”") }
            }
        }
        made = []
        return gone.isEmpty ? nil : "Cancelled \(gone.formatted(.list(type: .and).locale(Locale(identifier: "en_AU"))))."
    }

    func perform(_ act: Act) async throws -> String {
        switch act {
        case .timer(let seconds, let name):
            let end = Date.now.addingTimeInterval(Double(seconds))
            let id = try await ring(.fixed(end), title: "\(name ?? "Time is up"): \(Length.words(seconds))", timer: true)
            Countdowns.shared.add(id, until: end, name: name)
            return "Timer for \(Length.words(seconds))\(name.map { ", \($0)" } ?? ""), until \(end.formatted(date: .omitted, time: .shortened))."
        case .timeLeft:
            let running = Countdowns.shared.all.filter { $0.end > .now }
            if running.isEmpty { return "I have no timer running." }
            return running.map { "\($0.name.map { "\($0): " } ?? "")\(Length.words(max(1, Int($0.end.timeIntervalSinceNow)))) left." }.joined(separator: "\n")
        case .alarm(let when):
            _ = try await ring(schedule(when), title: "Alarm", timer: false)
            return "Alarm for \(shown(when))."
        case .agenda(let day): return try await agenda(day)
        case .reminders: return try await openReminders()
        case .cancelTimer: return cancel(timers: true)
        case .cancelAlarms: return cancel(timers: false)
        case .reminder(let text, let when): return try await remind(text, when)
        case .event(let title, let when, let minutes): return try await plan(title, when, minutes)
        case .note(let text): return try await note(text)
        case .open(let place): return try await leave(place.links(), "Opened \(place.name).", else: "\(place.name) is not on this iPhone, or its link has changed.")
        case .search(let place, let query): return try await leave(place.links(query: query), "Searched \(place.name) for “\(query)”.", else: "I could not search \(place.name).")
        case .web(let url): return try await leave([url], "Opened \(url.host() ?? "the page").", else: "I could not open \(url.absoluteString).")
        case .directions(let goal, let how): return try await directions(goal, how)
        case .call(let who, let video): return try await call(who, video: video)
        case .message(let who, let text, let app): return try await message(who, text, app)
        case .mail(let who, let text): return try await mail(who, text)
        case .torch(let on): return try torch(on)
        case .brightness(let level): return brightness(level)
        case .music(let what): return try await music(what)
        case .battery:
            UIDevice.current.isBatteryMonitoringEnabled = true
            let level = UIDevice.current.batteryLevel
            return level < 0 ? "I can't read the battery here." : "The battery is at \(Int((level * 100).rounded())) percent."
        case .shortcut(let name):
            var link = URLComponents(string: "shortcuts://x-callback-url/run-shortcut")!
            link.queryItems = [URLQueryItem(name: "name", value: name), URLQueryItem(name: "x-success", value: "tillu://done"),
                               URLQueryItem(name: "x-error", value: "tillu://failed")]
            return try await leave([link.url].compactMap { $0 }, "Running “\(name)”.", else: "The Shortcuts app is not on this iPhone.")
        }
    }

    // MARK: - Timers and alarms

    /// A timer is an alarm at a certain moment, so it rings when Tillu is closed and the phone is locked or silent.
    private func ring(_ schedule: Alarm.Schedule, title: String, timer: Bool) async throws -> UUID {
        let allowed = try await AlarmManager.shared.requestAuthorization()
        guard allowed == .authorized else { throw Trouble("I may not set alarms. Allow it in Settings > Apps > Tillu.\(Trouble.detail(allowed))") }
        let id = UUID()
        let alert = AlarmPresentation.Alert(title: LocalizedStringResource(stringLiteral: title))
        let looks = AlarmAttributes<NoDetails>(presentation: AlarmPresentation(alert: alert), tintColor: .sky)
        _ = try await AlarmManager.shared.schedule(id: id, configuration: .alarm(schedule: schedule, attributes: looks))
        made = [.alarm(id, timer: timer)]
        return id
    }

    private func schedule(_ when: When) -> Alarm.Schedule {
        guard let again = when.again else { return .fixed(when.date) }
        let week: [Locale.Weekday] = [.sunday, .monday, .tuesday, .wednesday, .thursday, .friday, .saturday]
        let days: [Locale.Weekday] = switch again {
        case .daily: week
        case .weekdays: Array(week[1...5])
        case .weekends: [.saturday, .sunday]
        case .weekly: [week[Calendar.current.component(.weekday, from: when.date) - 1]]
        }
        let time = Calendar.current.dateComponents([.hour, .minute], from: when.date)
        return .relative(.init(time: .init(hour: time.hour!, minute: time.minute!), repeats: .weekly(days)))
    }

    private func cancel(timers: Bool) -> String {
        let running = Set(Countdowns.shared.all.map(\.id))
        let mine = ((try? AlarmManager.shared.alarms) ?? []).map(\.id).filter { running.contains($0) == timers }
        for id in mine {
            try? AlarmManager.shared.cancel(id: id)
            Countdowns.shared.remove(id)
        }
        made = []
        let what = timers ? "timer" : "alarm"
        return mine.isEmpty ? "I have set no \(what). Those of the Clock app I can't reach." : "Cancelled \(mine.count == 1 ? "the \(what)" : "\(mine.count) \(what)s")."
    }

    // MARK: - Reminders, calendar, notes

    private func remind(_ text: String, _ when: When?) async throws -> String {
        guard try await store.requestFullAccessToReminders(), let list = store.defaultCalendarForNewReminders() else {
            throw Trouble("I may not add reminders. Allow it in Settings > Apps > Tillu.")
        }
        let reminder = EKReminder(eventStore: store)
        (reminder.title, reminder.calendar) = (text, list)
        if let when {
            let parts: Set<Calendar.Component> = when.hasHour ? [.year, .month, .day, .hour, .minute] : [.year, .month, .day]
            reminder.dueDateComponents = Calendar.current.dateComponents(parts, from: when.date)
            if when.hasHour { reminder.addAlarm(EKAlarm(absoluteDate: when.date)) }
            reminder.recurrenceRules = again(when).map { [$0] }
        }
        try store.save(reminder, commit: true)
        made = [.reminder(reminder)]
        return "Reminder: “\(text)”\(when.map { ", \(shown($0))" } ?? "")."
    }

    private func again(_ when: When) -> EKRecurrenceRule? {
        func on(_ days: [EKWeekday]) -> EKRecurrenceRule {
            EKRecurrenceRule(recurrenceWith: .weekly, interval: 1, daysOfTheWeek: days.map(EKRecurrenceDayOfWeek.init), daysOfTheMonth: nil, monthsOfTheYear: nil,
                             weeksOfTheYear: nil, daysOfTheYear: nil, setPositions: nil, end: nil)
        }
        return switch when.again {
        case .daily: EKRecurrenceRule(recurrenceWith: .daily, interval: 1, end: nil)
        case .weekdays: on([.monday, .tuesday, .wednesday, .thursday, .friday])
        case .weekends: on([.saturday, .sunday])
        case .weekly: EKRecurrenceRule(recurrenceWith: .weekly, interval: 1, end: nil)
        case nil: nil
        }
    }

    private func openReminders() async throws -> String {
        guard try await store.requestFullAccessToReminders() else { throw Trouble("I may not see your reminders. Allow it in Settings > Apps > Tillu.") }
        let due = store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)
        let all: [String] = await withCheckedContinuation { done in
            store.fetchReminders(matching: due) { @Sendable found in
                let sorted = (found ?? []).sorted { ($0.dueDateComponents?.date ?? .distantFuture) < ($1.dueDateComponents?.date ?? .distantFuture) }
                done.resume(returning: sorted.map { "• \($0.title ?? "")" + ($0.dueDateComponents?.date.map { ", \($0.formatted(.dateTime.weekday().day().month()))" } ?? "") })
            }
        }
        return all.isEmpty ? "You have no open reminders." : (all.prefix(12) + (all.count > 12 ? ["and \(all.count - 12) more"] : [])).joined(separator: "\n")
    }

    private func agenda(_ day: Date) async throws -> String {
        guard try await store.requestFullAccessToEvents() else { throw Trouble("I may not see your calendar. Allow it in Settings > Apps > Tillu.") }
        let end = Calendar.current.date(byAdding: .day, value: 1, to: day)!
        let events = store.events(matching: store.predicateForEvents(withStart: day, end: end, calendars: nil)).sorted { $0.startDate < $1.startDate }
        let name = shown(When(date: day, hasHour: false))
        if events.isEmpty { return "Nothing in your calendar \(name)." }
        return ([name.capitalisedFirst + ":"] + events.prefix(12).map {
            "• \($0.isAllDay ? "all day" : $0.startDate.formatted(date: .omitted, time: .shortened))  \($0.title ?? "")"
        }).joined(separator: "\n")
    }

    private func plan(_ title: String, _ when: When, _ minutes: Int) async throws -> String {
        guard try await store.requestFullAccessToEvents(), let calendar = store.defaultCalendarForNewEvents else {
            throw Trouble("I may not add events. Allow it in Settings > Apps > Tillu.")
        }
        let event = EKEvent(eventStore: store)
        (event.title, event.calendar, event.startDate, event.isAllDay) = (title, calendar, when.date, !when.hasHour)
        event.endDate = when.hasHour ? when.date.addingTimeInterval(Double(minutes) * 60) : when.date
        event.recurrenceRules = again(when).map { [$0] }
        try store.save(event, span: .thisEvent)
        made = [.event(event)]
        return "In your calendar: “\(title)”, \(shown(when))."
    }

    private func note(_ text: String) async throws -> String {
        if session.settings.notes.isEmpty {
            guard let said = await session.ask("In Obsidian or Notes?", choices: ["Obsidian", "Notes"]) else { throw Trouble("I did not write the note.") }
            session.settings.notes = said.lowercased().contains("obs") ? "Obsidian" : "Notes"
        }
        if session.settings.notes == "Obsidian" {
            var link = URLComponents(string: "obsidian://new")!
            link.queryItems = [URLQueryItem(name: "name", value: String(text.prefix(40)).replacingOccurrences(of: "[/\\\\:#^|\\[\\]]", with: " ", options: .regularExpression)),
                               URLQueryItem(name: "content", value: text)]
            if let url = link.url, await UIApplication.shared.open(url) { return "New note in Obsidian: “\(text)”." }
            session.settings.notes = ""
            throw Trouble("Obsidian is not on this iPhone.")
        }
        // Apple gives no way into Notes but the share sheet.
        guard let top = Self.top else { throw Trouble("I can't show the share sheet.") }
        top.present(UIActivityViewController(activityItems: [text], applicationActivities: nil), animated: true)
        return "Choose Notes to save “\(text)”."
    }

    // MARK: - Other apps

    private func leave(_ links: [URL], _ done: String, else failed: String) async throws -> String {
        for link in links where await UIApplication.shared.open(link) { return done }
        throw Trouble(failed)
    }

    private func directions(_ goal: String, _ how: Act.Travel) async throws -> String {
        var to = goal
        if goal.lowercased() == "home" {
            if session.settings.home.isEmpty {
                guard let said = await session.ask("What is your home address?") else { throw Trouble("I don't know where home is.") }
                session.settings.home = said
            }
            to = session.settings.home
        }
        var link = URLComponents(string: "maps://")!
        link.queryItems = [URLQueryItem(name: "daddr", value: to), URLQueryItem(name: "dirflg", value: how.rawValue)]
        return try await leave([link.url].compactMap { $0 }, "Directions to \(goal).", else: "The Maps app is not on this iPhone.")
    }

    /// The name as it is shown, and the number. It asks when several fit.
    private func find(_ who: String, _ part: KeyPath<Person, [String]>, called what: String) async throws -> (name: String, value: String) {
        if part == \.numbers, let number = People.number(who) { return (who, number) }
        if part == \.addresses, who.contains("@") { return (who, who) }
        let contacts = CNContactStore()
        guard (try? await contacts.requestAccess(for: .contacts)) == true else {
            throw Trouble("I may not look in your contacts. Allow it in Settings > Apps > Tillu, or say the number.")
        }
        let all = try await Task.detached { try Self.people(in: contacts) }.value
        let found = People.named(who, in: all).filter { !$0[keyPath: part].isEmpty }
        guard var person = found.first else { throw Trouble("I found nobody called \(who) with \(what) in your contacts.") }
        if found.count > 1 {
            let names = found.prefix(5).map(\.name)
            guard let said = await session.ask("Which \(who.capitalisedFirst)?", choices: Array(names)), let n = People.chosen(said, among: Array(names)) else {
                throw Trouble("I did not find out which \(who.capitalisedFirst) you mean.")
            }
            person = found[n]
        }
        return (person.name, person[keyPath: part][0])
    }

    nonisolated private static func people(in store: CNContactStore) throws -> [Person] {
        let keys = [CNContactFormatter.descriptorForRequiredKeys(for: .fullName), CNContactNicknameKey as CNKeyDescriptor,
                    CNContactPhoneNumbersKey as CNKeyDescriptor, CNContactEmailAddressesKey as CNKeyDescriptor]
        var all: [Person] = []
        try store.enumerateContacts(with: CNContactFetchRequest(keysToFetch: keys)) { contact, _ in
            // The mobile number first, because that one can take messages too.
            let numbers = contact.phoneNumbers.sorted { a, _ in [CNLabelPhoneNumberMobile, CNLabelPhoneNumberiPhone].contains(a.label) }
            all.append(Person(id: contact.identifier, name: CNContactFormatter.string(from: contact, style: .fullName) ?? "", nickname: contact.nickname,
                              numbers: numbers.map { $0.value.stringValue.filter { $0.isNumber || $0 == "+" } }, addresses: contact.emailAddresses.map { $0.value as String }))
        }
        return all
    }

    /// iOS asks "Call …?" itself before it dials.
    private func call(_ who: String, video: Bool) async throws -> String {
        let (name, number) = try await find(who, \.numbers, called: "a number")
        return try await leave([URL(string: "\(video ? "facetime" : "tel")://\(number)")].compactMap { $0 }, "Calling \(name).", else: "This device can't call.")
    }

    private func message(_ who: String, _ text: String, _ app: Place?) async throws -> String {
        let (name, number) = try await find(who, \.numbers, called: "a number")
        if app?.name == "WhatsApp" {
            var link = URLComponents(string: "whatsapp://send")!
            // WhatsApp wants the number with its country. Without that you choose the chat there.
            link.queryItems = (number.hasPrefix("+") ? [URLQueryItem(name: "phone", value: String(number.dropFirst()))] : []) + [URLQueryItem(name: "text", value: text)]
            return try await leave([link.url].compactMap { $0 }, "Written in WhatsApp for \(name). Press Send there.", else: "WhatsApp is not on this iPhone.")
        }
        guard MFMessageComposeViewController.canSendText(), let top = Self.top else { throw Trouble("This device can't send messages.") }
        let sheet = MFMessageComposeViewController()
        (sheet.recipients, sheet.body, sheet.messageComposeDelegate) = ([number], text, self)
        top.present(sheet, animated: true)
        let result = await withCheckedContinuation { sent = $0 }
        return result == .sent ? "Sent to \(name): “\(text)”." : "The message to \(name) was not sent."
    }

    private func mail(_ who: String, _ text: String) async throws -> String {
        let (name, address) = try await find(who, \.addresses, called: "an e-mail address")
        var link = URLComponents()
        (link.scheme, link.path) = ("mailto", address)
        if !text.isEmpty { link.queryItems = [URLQueryItem(name: "body", value: text)] }
        return try await leave([link.url].compactMap { $0 }, "A mail to \(name) is ready. Press Send there.", else: "No mail app is set up on this iPhone.")
    }

    // MARK: - The phone itself

    private func torch(_ on: Bool) throws -> String {
        guard let lamp = AVCaptureDevice.default(for: .video), lamp.hasTorch else { throw Trouble("This device has no torch.") }
        try lamp.lockForConfiguration()
        lamp.torchMode = on ? .on : .off
        lamp.unlockForConfiguration()
        return on ? "The torch is on." : "The torch is off."
    }

    private func brightness(_ level: Act.Level) -> String {
        guard let screen = Self.scene?.screen else { return "I can't reach the screen." }
        switch level {
        case .up: screen.brightness = min(1, screen.brightness + 0.2)
        case .down: screen.brightness = max(0, screen.brightness - 0.2)
        case .to(let percent): screen.brightness = CGFloat(percent) / 100
        }
        return "Brightness is at \(Int((screen.brightness * 100).rounded())) percent."
    }

    private func music(_ what: Act.Music) async throws -> String {
        guard await MPMediaLibrary.requestAuthorization() == .authorized else { throw Trouble("I may not control Music. Allow it in Settings > Apps > Tillu.") }
        let player = MPMusicPlayerController.systemMusicPlayer
        switch what {
        case .play: player.play(); return "Playing in the Music app."
        case .pause: player.pause(); return "Paused the Music app."
        case .next: player.skipToNextItem(); return "Next song."
        case .previous: player.skipToPreviousItem(); return "Previous song."
        }
    }

    // MARK: -

    private func shown(_ when: When) -> String {
        let day = when.again.map { ["every day", "every weekday", "every weekend", "every \(when.date.formatted(.dateTime.weekday(.wide)))"][[When.Again.daily, .weekdays, .weekends, .weekly].firstIndex(of: $0)!] }
            ?? (Calendar.current.isDateInToday(when.date) ? "today" : Calendar.current.isDateInTomorrow(when.date) ? "tomorrow" : nil)
            ?? when.date.formatted(.dateTime.weekday(.wide).day().month(.wide))
        return when.hasHour ? "\(day) at \(when.date.formatted(date: .omitted, time: .shortened))" : day
    }

    private static var scene: UIWindowScene? { UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first }
    private static var top: UIViewController? {
        var top = scene?.keyWindow?.rootViewController
        while let next = top?.presentedViewController { top = next }
        return top
    }
}

nonisolated struct NoDetails: AlarmMetadata {}

extension Hands: @MainActor MFMessageComposeViewControllerDelegate {
    func messageComposeViewController(_ controller: MFMessageComposeViewController, didFinishWith result: MessageComposeResult) {
        controller.dismiss(animated: true)
        sent?.resume(returning: result)
        sent = nil
    }
}

extension String {
    var capitalisedFirst: String { prefix(1).uppercased() + dropFirst() }
}

/// The timers that are running, to show what is left of them.
@MainActor @Observable
final class Countdowns {
    static let shared = Countdowns()

    struct One: Codable, Identifiable, Equatable { let id: UUID; let end: Date; var name: String? }

    private(set) var all: [One] { didSet { Store.save(all, as: "timers") } }

    private init() { all = (Store.load("timers") ?? []).filter { $0.end > .now } }

    func add(_ id: UUID, until end: Date, name: String?) { all = all.filter { $0.end > .now } + [One(id: id, end: end, name: name)] }
    func remove(_ id: UUID) { all.removeAll { $0.id == id } }
}
