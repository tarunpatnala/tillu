import Foundation

/// A day, and perhaps an hour, as it was said.
public struct When: Equatable, Codable {
    public enum Again: String, Codable { case daily, weekdays, weekends, weekly }

    public var date: Date
    public var hasHour: Bool
    /// "Every day at 7". `date` is the first time.
    public var again: Again?

    public init(date: Date, hasHour: Bool, again: Again? = nil) {
        (self.date, self.hasHour, self.again) = (date, hasHour, again)
    }
}

/// Finds "tomorrow at 6 pm" in a sentence.
struct Clock {
    var now: Date
    var calendar: Calendar
    /// "At 6 tomorrow" is early for an alarm, and late for anything else.
    var early = false

    private static let hour = #"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"#
    private static let part = "(?: ?(?:in the |at )?(?<PART>a\\.?m\\b\\.?|p\\.?m\\b\\.?|morning|afternoon|evening|night|o'clock))?"
    private static func time(_ n: Int) -> String {
        "(?:(?:at |by |for )?(?:(?<half\(n)>half past |quarter past |quarter to )?(?<hour\(n)>\(hour))"
            + "(?:[:. ](?<minute\(n)>[0-5]\\d))?\(part.replacingOccurrences(of: "PART", with: "part\(n)"))|(?<noon\(n)>noon|midday|midnight)))"
    }
    private static let weekdays = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
    private static let months = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                                 "november", "december"]
    private static let day = "(?<day>(?:on |this |next |by )*(?:" + weekdays.joined(separator: "|") + ")|today|tonight|tomorrow"
        + "|the day after tomorrow|(?:this )?(?:morning|afternoon|evening|night)"
        + "|(?:on )?(?:the )?\\d{1,2}(?:st|nd|rd|th)?(?: of)? (?:" + months.joined(separator: "|") + ")"
        + "|(?:on )?(?:" + months.joined(separator: "|") + ") (?:the )?\\d{1,2}(?:st|nd|rd|th)?|(?:on )?the \\d{1,2}(?:st|nd|rd|th))"
    private static let dayPart = "(?: (?<dayPart>morning|afternoon|evening|night))?"
    private static let span = "in (?<count>\(Number.pattern)|a couple of) (?<unit>minute|min|hour|day|week)s?(?<andHalf> and a half)?"

    /// Longest first, and an hour alone only with "at", because "5" can be anything.
    private static let shapes = [
        "\(day)\(dayPart),? \(time(1))", "\(time(2)),? \(day)\(dayPart)", span,
        "(?:at|by) \(time(3))", #"(?<hour4>\d{1,2})(?:[:.](?<minute4>[0-5]\d))? ?(?<part4>a\.?m\b\.?|p\.?m\b\.?)"#,
        "(?:at )?(?<noon5>noon|midday|midnight)", "\(day)\(dayPart)",
    ].map { try! NSRegularExpression(pattern: "(?<![\\w])(?:\($0))(?![\\w])", options: .caseInsensitive) }

    private static let every = try! NSRegularExpression(
        pattern: "\\b(?:every ?|each |on )(?:(?<days>day|weekday|weekend)|(?<part>morning|afternoon|evening|night)|(?<name>" + weekdays.joined(separator: "|") + "))(?<many>s)?\\b|\\bdaily\\b",
        options: .caseInsensitive)

    /// "Every Monday at 6" is "Monday at 6", again and again.
    private func repeated(in text: String) -> (when: When, rest: String)? {
        for found in Self.every.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
            guard let range = Range(found.range, in: text) else { continue }
            let (said, parts) = (text[range].lowercased(), Parts(text: text, found: found))
            if said.hasPrefix("on "), parts["many"] == nil { continue }  // "on Monday" is only once
            let days = parts["days"]?.lowercased()
            let first = parts["name"] ?? parts["part"].map { "tomorrow \($0)" } ?? "tomorrow"
            guard case (var when, let rest)? = findOnce(in: text.replacingCharacters(in: range, with: first)) else { continue }
            func wanted(_ date: Date) -> Bool { days == "weekday" ? !calendar.isDateInWeekend(date) : days == "weekend" ? calendar.isDateInWeekend(date) : true }
            if parts["name"] == nil, when.hasHour, let today = calendar.date(byAdding: .day, value: -1, to: when.date), today > now { when.date = today }
            while !wanted(when.date) { when.date = calendar.date(byAdding: .day, value: 1, to: when.date)! }
            when.again = parts["name"] != nil ? .weekly : days == "weekday" ? .weekdays : days == "weekend" ? .weekends : .daily
            return (when, rest)
        }
        return nil
    }

    /// The time in a text, and the text without it. The last one counts: "call the 9 am team tomorrow at 6".
    func find(in text: String) -> (when: When, rest: String)? { repeated(in: text) ?? findOnce(in: text) }

    private func findOnce(in text: String) -> (when: When, rest: String)? {
        for shape in Self.shapes {
            let all = shape.matches(in: text, range: NSRange(text.startIndex..., in: text))
            guard let found = all.last, let when = read(Parts(text: text, found: found)), let range = Range(found.range, in: text)
            else { continue }
            let rest = (text[..<range.lowerBound] + " " + text[range.upperBound...]).description
                .replacing(#"\s+"#, with: " ").replacing(#"\s+(?:at|on|for|by)\s*$"#, with: "")
                .trimmingCharacters(in: CharacterSet(charactersIn: " ,.!?"))
            return (when, rest)
        }
        return nil
    }

    /// The text is a time and nothing else. "7" and "seven" count when `bare` is set, as an answer to "for what time?".
    func only(_ text: String, bare: Bool = false) -> When? {
        let said = text.core
        if let (when, rest) = find(in: said), rest.isEmpty { return when }
        guard bare, let (when, rest) = find(in: "at \(said)"), rest.isEmpty else { return nil }
        return when
    }

    private func read(_ parts: Parts) -> When? {
        func part(_ name: String) -> String? {
            (1...5).lazy.compactMap { parts["\(name)\($0)"] }.first
        }
        if let said = parts["count"]?.lowercased(), let unit = parts["unit"]?.lowercased() {
            let count = (said == "a couple of" ? 2 : Number.value(said) ?? 1) + (parts["andHalf"] == nil ? 0 : 0.5)
            let seconds = count * ["min": 60, "hou": 3600, "day": 86400, "wee": 604_800][String(unit.prefix(3))]!
            if unit == "day" || unit == "week" {
                let days = Int(count * (unit == "week" ? 7 : 1))
                return calendar.date(byAdding: .day, value: days, to: calendar.startOfDay(for: now)).map { When(date: $0, hasHour: false) }
            }
            return When(date: now.addingTimeInterval(seconds), hasHour: true)
        }
        let day = parts["day"]?.lowercased()
        let dayPart = parts["dayPart"]?.lowercased()
            ?? ["morning", "afternoon", "evening", "night"].first { day?.hasSuffix($0) == true }
        guard let start = self.day(day) else { return nil }
        if let noon = part("noon")?.lowercased() {
            return at(noon == "midnight" ? 0 : 12, 0, on: start, isToday: day == nil, tomorrowIfPast: true)
        }
        guard let said = part("hour"), var hour = Number.value(said).map(Int.init) else {
            guard let dayPart else { return When(date: start, hasHour: false) }
            return at(["morning": 9, "afternoon": 15, "evening": 18, "night": 20][dayPart]!, 0, on: start, isToday: false)
        }
        guard hour < 24 else { return nil }
        var minute = part("minute").flatMap(Int.init) ?? 0
        switch part("half")?.lowercased().split(separator: " ").prefix(2).joined(separator: " ") {
        case "half past": minute = 30
        case "quarter past": minute = 15
        case "quarter to": (hour, minute) = ((hour + 23) % 24, 45)
        default: break
        }
        let half = (part("part")?.lowercased().replacingOccurrences(of: ".", with: "")).flatMap { $0 == "o'clock" ? nil : $0 } ?? dayPart
        if hour > 12 || hour == 0 { return at(hour, minute, on: start, isToday: day == nil, tomorrowIfPast: true) }
        switch half {
        case "am", "morning": return at(hour % 12, minute, on: start, isToday: day == nil, tomorrowIfPast: true)
        case "pm", "afternoon", "evening": return at(hour % 12 + 12, minute, on: start, isToday: day == nil, tomorrowIfPast: true)
        case "night": return at(hour % 12 + (hour == 12 ? 0 : 12), minute, on: start, isToday: day == nil, tomorrowIfPast: true)
        default: break
        }
        // Nobody says whether it is morning or evening, so take the next one, and on another day the usual one.
        if calendar.isDate(start, inSameDayAs: now) {
            for candidate in [hour % 12, hour % 12 + 12] {
                if let when = at(candidate, minute, on: start, isToday: false), when.date > now { return when }
            }
            return day == nil ? at(hour % 12, minute, on: calendar.date(byAdding: .day, value: 1, to: start)!, isToday: false) : nil
        }
        return at(hour == 12 ? 12 : hour < (early ? 3 : 7) ? hour + 12 : hour, minute, on: start, isToday: false)
    }

    private func at(_ hour: Int, _ minute: Int, on day: Date, isToday: Bool, tomorrowIfPast: Bool = false) -> When? {
        guard var date = calendar.date(bySettingHour: hour, minute: minute, second: 0, of: day) else { return nil }
        if tomorrowIfPast, isToday, date <= now { date = calendar.date(byAdding: .day, value: 1, to: date)! }
        return When(date: date, hasHour: true)
    }

    private func day(_ said: String?) -> Date? {
        let today = calendar.startOfDay(for: now)
        guard let said else { return today }
        if said == "the day after tomorrow" { return calendar.date(byAdding: .day, value: 2, to: today) }
        if said.hasPrefix("tomorrow") { return calendar.date(byAdding: .day, value: 1, to: today) }
        if let n = Self.weekdays.firstIndex(where: said.hasSuffix) {
            let weekday = calendar.component(.weekday, from: today)
            var ahead = (n + 1 - weekday + 7) % 7
            if ahead == 0 { ahead = 7 }
            // "Next Friday", said on a Thursday, is the one in the next week. Weeks begin on Monday here.
            if said.hasPrefix("next "), (weekday + 5) % 7 + ahead < 7 { ahead += 7 }
            return calendar.date(byAdding: .day, value: ahead, to: today)
        }
        if let number = said.range(of: #"\d{1,2}"#, options: .regularExpression).flatMap({ Int(said[$0]) }) {
            var wanted = DateComponents(day: number)
            wanted.month = Self.months.firstIndex(where: said.contains).map { $0 + 1 }
            guard (1...31).contains(number) else { return nil }
            return calendar.nextDate(after: today.addingTimeInterval(-1), matching: wanted, matchingPolicy: .strict)
        }
        return today
    }
}
