import Foundation

/// What Tillu answers to a request.
public enum Reply: Equatable {
    /// Do these. With `instead`, take back what the last ones made, because they were wrong.
    case act([Act], instead: Bool)
    /// Take back what the last request made: "cancel it".
    case undo
    case ask(String)
    case say(String)
    /// The rules do not know it. The model on the phone may.
    case think(String)
}

/// A conversation: what was asked last, what is still open, and what the user has taught Tillu. It is saved as it is.
public struct Talk: Codable, Equatable {
    /// "It" is something else after this many seconds.
    static let remembers: TimeInterval = 300
    static let mostSteps = 12

    public var routines: [String: [String]] = [:]
    public var shortcuts: [String] = []
    public var added: [Place] = []
    public var player: String?

    private(set) var last: [Act] = []
    private var lastSaid = ""
    private var lastAnswer = ""
    private var until = Date.distantPast
    private var waiting: String?  // the request with {} where the answer goes
    private var recent: [String] = []

    public init() {}

    private func rules(_ now: Date, _ calendar: Calendar) -> Understand {
        Understand(now: now, calendar: calendar, added: added, shortcuts: shortcuts, player: player)
    }

    // MARK: - Hearing

    public mutating func hear(_ text: String, now: Date = Date(), calendar: Calendar = .current) -> Reply {
        let said = text.core
        let small = said.lowercased()
        var answered: String?  // the answer in its place, when the rules do not understand it
        if let whole = waiting {
            waiting = nil
            if Self.never.fits(small) { return .say("OK.") }
            if whole == Self.meant { return hear("no, \(said)", now: now, calendar: calendar) }
            if whole.has("^play .+ on \\{\\}$"), let place = Places.named(said, added: added) { player = place.name }
            let filled = whole.replacingOccurrences(of: "{}", with: said)
            if let reading = rules(now, calendar).read(filled) { return settle(reading, filled, now) }
            answered = filled  // or it was no answer but something else
        }
        if Self.never.fits(small) { return .say("OK.") }
        if let reply = aboutRoutines(said, now, calendar) { return reply }
        if now < until, let reply = goesOn(said, now, calendar) { return reply }
        if Shape("(?:(?:ok|great|perfect|good|cool|nice)[ ,]*)*(?:thanks|thank you|thank you very much|good job|well done)?(?: tillu)?").fits(small), !small.isEmpty {
            return .say(small.has("thank") ? "You're welcome." : "OK.")
        }
        return settle(rules(now, calendar).read(said), answered ?? said, now)
    }

    /// The model on the phone wrote this for something that the rules did not know. The rules still decide.
    public mutating func hear(fromModel text: String, for said: String, now: Date = Date(), calendar: Calendar = .current) -> Reply {
        guard let reading = rules(now, calendar).read(text) else { return .say("I can't do that: “\(said)”.") }
        return settle(reading, text.core, now)
    }

    /// What came of it, for "what did you do?".
    public mutating func did(_ answer: String) { lastAnswer = answer }

    private static let meant = "\u{0}meant"
    private static let never = Shape("(?:no[ ,]+)?(?:never ?mind|stop|cancel|forget it|leave it|nothing|don't bother|that's (?:all|it|fine))")

    private mutating func settle(_ reading: Reading?, _ said: String, _ now: Date, instead: Bool = false) -> Reply {
        switch reading {
        case .acts(let acts):
            // What leaves Tillu comes last, because nothing can follow it.
            let sorted = acts.filter { !$0.leaves } + acts.filter(\.leaves).prefix(1)
            (last, lastSaid, until) = (sorted, said, now.addingTimeInterval(Self.remembers))
            recent = Array((instead ? recent.dropLast() : recent[...]) + [said]).suffix(Self.mostSteps)
            return .act(sorted, instead: instead)
        case .ask(let question, let whole):
            waiting = whole
            return .ask(question)
        case .say(let text):
            lastAnswer = text
            return .say(text)
        case nil:
            return .think(said)
        }
    }

    // MARK: - Going on from the last request

    private static let no = Shape("(?:(?:no|nope|nah|actually|sorry|wait|oops|i (?:meant|mean|said)|not that(?: one)?|make (?:it|that)|change (?:it|that)(?: to)?)[ ,.]+)+(?<rest>.+?)(?:,? (?:instead|rather))?")
    private static let instead = Shape("(?<rest>.+?),? (?:instead|rather|i (?:meant|mean))")
    private static let also = Shape("(?:(?:ok|then|now)[ ,]+)?(?:and|also|plus|and also|then|and then|now)[ ,]+(?<rest>.+?)(?:,? (?:too|as well|also))?")

    private mutating func goesOn(_ said: String, _ now: Date, _ calendar: Calendar) -> Reply? {
        let small = said.lowercased()
        if Shape("(?:(?:do|try|say) )?(?:(?:it|that|this|the same(?: thing)?) )?(?:again|once more|one more time)|repeat(?: (?:it|that|this))?|another one").fits(small) {
            return last.isEmpty ? nil : .act(last, instead: false)
        }
        if Shape("(?:so )?what (?:did you(?: just)? do|was that|have you done|did i(?: just)? (?:say|ask)(?: (?:you|for))*)").fits(small) {
            return .say("You asked: “\(lastSaid)”. \(lastAnswer)".trimmed)
        }
        if Shape("(?:no|nope|nah|wrong|(?:no[ ,]+)?(?:that's|that was|it's) (?:wrong|not (?:it|right|what i (?:meant|said|wanted)))|not that(?: one)?)").fits(small) {
            waiting = Self.meant
            return .ask("What did you mean?")
        }
        if Shape("(?:(?:no|ok|now|and)[ ,]+)*(?:(?:cancel|delete|remove|undo|stop|clear|turn off) (?:it|that|this|that one)|turn (?:it|that) off)(?: again)?").fits(small) {
            if case .torch(let on)? = last.last { return settle(.acts([.torch(!on)]), said, now) }
            return .undo
        }
        let rules = rules(now, calendar)
        if let more = more(small) { return settle(.acts([more]), said, now) }
        if let rest = (Self.no.match(said) ?? Self.instead.match(said))?["rest"] {
            if let changed = changed(rest, rules) { return settle(.acts(last.dropLast() + [changed]), said, now, instead: true) }
            guard let reading = rules.read(rest) else { return .think("\(lastSaid). \(said)") }
            return settle(reading, rest, now, instead: true)
        }
        if let rest = Self.also.match(said)?["rest"] {
            if let more = added(rest, rules) { return settle(.acts([more]), said, now) }
            if let reading = rules.read(rest) { return settle(reading, rest, now) }
        }
        // Without a "no", only what is no request by itself: "10 minutes", "tomorrow at 6", "on Spotify".
        if rules.one(said) == nil, let changed = changed(said, rules, plainly: true) { return settle(.acts(last.dropLast() + [changed]), said, now, instead: true) }
        return nil
    }

    private func more(_ small: String) -> Act? {
        let more = Shape("(?:(?:a )?(?:bit|little|lot|even|much|some)(?: bit)? )*(?:more|brighter|again)").fits(small)
        let less = Shape("(?:(?:a )?(?:bit|little|lot|even|much)(?: bit)? )*(?:less|darker|dimmer)|(?:that's |it's )?too (?:much|bright)").fits(small)
        guard more || less, case .brightness(let level)? = last.last else { return nil }
        let up = level == .down ? less : more
        return .brightness(up ? .up : .down)
    }

    /// The last act with one part changed. With `plainly` nothing said that it is a correction, so only what must be one.
    private func changed(_ rest: String, _ rules: Understand, plainly: Bool = false) -> Act? {
        guard let act = last.last else { return nil }
        let rest = rest.core
        let clock = Clock(now: rules.now, calendar: rules.calendar)
        let when = clock.only(rest, bare: !plainly)
        switch act {
        case .timer(let seconds, let name):
            let unit = seconds % 3600 == 0 ? "hours" : seconds % 60 == 0 ? "minutes" : "seconds"
            return (Length.seconds(rest) ?? (plainly ? nil : Length.seconds("\(rest) \(unit)"))).map { .timer(seconds: $0, name: name) }
        case .alarm(let old):
            return (clock.only(rest, bare: !plainly)).map { .alarm(Self.merged(old, $0, rest, rules)) }
        case .reminder(let text, let old):
            if let when { return .reminder(text: text, when: Self.merged(old, when, rest, rules)) }
            return plainly || rules.one(rest) != nil && !Self.isDuty(rest) ? nil : .reminder(text: Self.reworded(text, rest), when: old)
        case .event(let title, let old, let minutes):
            if let when { return .event(title: title, when: Self.merged(old, when, rest, rules), minutes: minutes) }
            return plainly || rules.one(rest) != nil ? nil : .event(title: rest.replacing("^(?:call(?:ed)? it|called|named) ", with: "").capitalisedFirst, when: old, minutes: minutes)
        case .open:
            return plainly ? nil : Places.named(rest, added: added).map { .open($0) }
        case .search(let place, let query):
            if let there = Shape("(?:on|in|using|with) (?<a>.+)").match(rest)?["a"] ?? (plainly ? nil : rest), let new = Places.named(there, added: added) {
                return new.links(query: query).isEmpty ? nil : .search(new, query: query)
            }
            return plainly || rules.one(rest) != nil ? nil : .search(place, query: rest.replacing("^for ", with: ""))
        case .directions(let goal, _):
            if let how = Shape("(?:by|on|via) (?<a>car|foot|train|bus|tram|public transport)|(?<b>walking|driving)").match(rest) {
                let said = (how["a"] ?? how["b"] ?? "").lowercased()
                return .directions(to: goal, how: said.has("foot|walk") ? .walk : said.has("car|driv") ? .car : .transit)
            }
            return plainly || rules.one(rest) != nil ? nil : .directions(to: rest.replacing("^to ", with: ""), how: .car)
        case .call(_, let video):
            return plainly || rules.one(rest) != nil ? nil : .call(rest, video: video)
        case .message(let who, let text, let app):
            if rest.has("^(?:on|via|with) what'?s ?app$") { return .message(to: who, text: text, app: Places.named("WhatsApp")) }
            if let to = Shape("to (?<a>.+)").match(rest)?["a"], !plainly { return .message(to: to, text: text, app: app) }
            if let new = Shape("(?:say|write|tell (?:him|her|them)) (?<a>.+)").match(rest)?["a"] { return .message(to: who, text: new.capitalisedFirst, app: app) }
            return nil
        case .brightness:
            return Number.value(rest.replacing(" ?(?:%|percent)$", with: "")).map { .brightness(.to(min(100, Int($0)))) }
        case .note:
            return plainly || rules.one(rest) != nil ? nil : .note(rest.capitalisedFirst)
        default:
            return nil
        }
    }

    /// Another one of the same kind: "and call dad" after a reminder, "and Notes" after opening an app.
    private func added(_ rest: String, _ rules: Understand) -> Act? {
        guard let act = last.last else { return nil }
        switch act {
        case .reminder:
            let known = rules.one(rest)
            guard known == nil || Self.isDuty(rest), case .acts(let acts)? = rules.one("remind me to \(rest)") else { return nil }
            return acts.first
        case .open: return Places.named(rest, added: added).map { .open($0) }
        case .search(let place, _): return rules.one(rest) == nil ? .search(place, query: rest.replacing("^for ", with: "")) : nil
        default: return nil
        }
    }

    private static let duties = #"(?:buy|get|call|ring|text|message|email|pay|book|pick|clean|water|take|go|do|make|check|finish|submit|renew|order|wash|visit|meet|cancel|return|charge|feed|walk|read|write|study|practise|practice|ask|tell|fix|bring|drink|eat|send|post|print|pack|collect|drop|leave|cook|iron|vacuum|exercise|stretch|sign|prepare|review|update|install|replace|measure|sell|clear|empty)"#

    private static func isDuty(_ text: String) -> Bool { text.has("^\(duties)\\b") }

    /// "Buy bread", then "no, milk": "Buy milk". Then "no, call mom": "Call mom".
    static func reworded(_ text: String, _ rest: String) -> String {
        let verb = text.split(separator: " ").first.map(String.init) ?? ""
        return (isDuty(rest) || !isDuty(text) ? rest : "\(verb) \(rest)").capitalisedFirst
    }

    /// "At 7" changes the hour of "tomorrow at 6" and leaves the day, and "Friday" the other way round.
    static func merged(_ old: When?, _ new: When, _ said: String, _ rules: Understand) -> When {
        guard let old else { return new }
        if !new.hasHour { return When(date: old.hasHour ? day(of: new.date, hourOf: old.date, rules.calendar) : new.date, hasHour: old.hasHour, again: new.again ?? old.again) }
        let clock = Clock(now: rules.calendar.startOfDay(for: old.date).addingTimeInterval(-1), calendar: rules.calendar)
        let onlyHour = !said.has("day\\b|tonight|tomorrow|morning|evening|afternoon|\\bevery|\\bin \\w+ (?:min|hour)|\\d(?:st|nd|rd|th)")
        guard onlyHour else { return new }
        // The same half of the day as before, unless it was said.
        if !said.has("[ap]\\.?m|noon|midnight"), let same = clock.only("\(said) \(rules.calendar.component(.hour, from: old.date) < 12 ? "am" : "pm")", bare: true) {
            return When(date: day(of: old.date, hourOf: same.date, rules.calendar), hasHour: true, again: old.again)
        }
        return When(date: day(of: old.date, hourOf: new.date, rules.calendar), hasHour: true, again: old.again)
    }

    private static func day(of day: Date, hourOf hour: Date, _ calendar: Calendar) -> Date {
        let time = calendar.dateComponents([.hour, .minute], from: hour)
        return calendar.date(bySettingHour: time.hour!, minute: time.minute!, second: 0, of: day) ?? hour
    }

    // MARK: - Routines

    private mutating func aboutRoutines(_ said: String, _ now: Date, _ calendar: Calendar) -> Reply? {
        let name = #"[\"“']?(?<name>[\p{L}\d][\p{L}\d' -]{1,40}?)[\"”']?"#
        let verbs = "open|set|start|turn|remind|play|search|call|text|send|message|run|take|make|add|go|navigate|launch|show|pause|put|google|watch|wake"
        if let parts = Shape("(?:from now on[ ,]+)?(?:when(?:ever)?|if|every time) i say[ ,:]+\(name)[ ,:.]+(?:then )?(?<what>(?:\(verbs))\\b.+)").match(said) {
            return keep(parts["name"]!, Understand.pieces(of: parts["what"]!.core), now, calendar)
        }
        if let parts = Shape("(?:save|remember) (?:this|that|it|these)(?: as)(?: (?:a|the|my))?(?: routine(?: called| named)?)? \(name)(?: routine)?").match(said) {
            let steps = recent
            return steps.isEmpty ? .say("I have done nothing yet that I could save.") : keep(parts["name"]!, steps, now, calendar)
        }
        if Shape("(?:(?:what|which)(?: are)? (?:my )?routines(?: (?:do i have|are there))?|(?:list|show|show me) (?:my|the) routines|(?:my )?routines)").fits(said) {
            let all = routines.sorted { $0.key < $1.key }.map { "\($0.key.capitalisedFirst): \($0.value.joined(separator: ", "))" }
            return .say(all.isEmpty ? "You have no routines yet. Say “when I say morning, open Spotify and set a timer for 10 minutes”." : all.joined(separator: "\n"))
        }
        if let known = Shape("(?:delete|remove|forget) (?:the |my )?\(name)(?: routine)").match(said)?["name"]?.lowercased(), routines[known] != nil {
            routines[known] = nil
            return .say("Deleted \(known).")
        }
        guard let known = Shape("(?:(?:run|start|do) )?(?:the |my )?\(name)(?: routine)?").match(said)?["name"]?.lowercased(),
              let steps = routines[known] ?? routines[said.lowercased()] else { return nil }
        return run(steps, said, now, calendar)
    }

    private mutating func keep(_ name: String, _ steps: [String], _ now: Date, _ calendar: Calendar) -> Reply {
        let name = name.lowercased()
        guard rules(now, calendar).one(name) == nil, !Self.never.fits(name) else { return .say("“\(name.capitalisedFirst)” already does something. Please use another name.") }
        guard steps.count <= Self.mostSteps else { return .say("That is more than \(Self.mostSteps) steps.") }
        for step in steps {
            guard case .acts? = rules(now, calendar).read(step) else { return .say("I don't understand this step: “\(step)”. Nothing was saved.") }
        }
        routines[name] = steps
        recent = []
        return .say("Saved. Say “\(name)” to run it: \(steps.joined(separator: ", ")).")
    }

    private mutating func run(_ steps: [String], _ said: String, _ now: Date, _ calendar: Calendar) -> Reply {
        var acts: [Act] = []
        for step in steps {  // read anew each time, so that "tomorrow" is the next day
            if case .acts(let more)? = rules(now, calendar).read(step) { acts += more }
        }
        let reply = settle(.acts(acts), said, now)
        recent.removeLast()
        return reply
    }
}
