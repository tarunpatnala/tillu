import Foundation

/// What a request turned out to be.
enum Reading: Equatable {
    case acts([Act])
    /// Something is missing. The answer goes where {} is.
    case ask(String, whole: String)
    case say(String)
}

/// Plain rules for what people say to a phone. They are quick, work offline and cannot make anything up. What they do not
/// know goes to Apple's model on the phone, and what that writes has to pass these rules too.
struct Understand {
    var now = Date()
    var calendar = Calendar.current
    var added: [Place] = []
    var shortcuts: [String] = []
    /// Where music is played, once the user has said it.
    var player: String?

    private var clock: Clock { Clock(now: now, calendar: calendar) }

    static let examples = """
        Say things like:
        What's on my calendar tomorrow? Where is the closest pharmacy?
        Set a timer for 10 minutes. Wake me at 6:30 tomorrow.
        Remind me to pay rent on Friday. Add an event tomorrow at 3 pm called Dentist.
        Open Spotify. Search YouTube for lofi beats. Directions to Bondi Beach by train.
        Call mum. Text Sam I'm running late.
        Turn on the torch. What is 25 times 48?
        When I say morning, turn on the torch and open Spotify.
        """

    // MARK: - Several things at once

    /// A request, or several: "set a timer for 5 minutes and open Spotify".
    func read(_ text: String) -> Reading? {
        let said = text.core
        let pieces = Self.pieces(of: said).reduce(into: [String]()) { all, piece in
            // "Open YouTube and search for cats" is one thing.
            if let last = all.last, last.has("^(?:open|launch|go to) "), piece.has("^(?:search|play|find|look up)\\b") {
                all[all.count - 1] = "\(last) and \(piece)"
            } else { all.append(piece) }
        }
        guard pieces.count > 1 else { return one(said) }
        var acts: [Act] = []
        for piece in pieces {
            switch one(piece) {
            case .acts(let more): acts += more
            case .ask(let question, let whole):  // finish the first ones once this is known
                return .ask(question, whole: said.replacingOccurrences(of: piece, with: whole))
            case .say(let why): return .say(why)
            case nil: return one(said)
            }
        }
        return .acts(acts)
    }

    private static let begins = #"(?:open|launch|set (?:a|an|the|another|my)|start (?:a|the)|turn (?:on|off|the|up|down)|remind me|play|pause|search|navigate|take me to|google|add .+ to my|cancel the|run (?:my|the)|make a note|take a note)\b"#
    /// After these, "and call dad" is a part of what they say.
    private static let holds = #"^(?:remind me|(?:take|make|write|add|create) (?:a |another )?note|note|text|message|tell|send|e?-?mail|whatsapp|add .+ to)\b"#

    static func pieces(of said: String) -> [String] {
        let sign = #"(?:,? and then |,? and |,? then |, )"#
        let other = begins + (said.has(holds) ? "" : #"|(?:call|text|message|e?-?mail|directions|wake me|torch|flashlight)\b"#)
        guard let split = try? NSRegularExpression(pattern: "\(sign)(?=(?:please )?(?:\(other)))", options: .caseInsensitive) else { return [said] }
        var pieces: [String] = []
        var from = said.startIndex
        for found in split.matches(in: said, range: NSRange(said.startIndex..., in: said)) {
            guard let range = Range(found.range, in: said) else { continue }
            pieces.append(String(said[from..<range.lowerBound]))
            from = range.upperBound
        }
        pieces.append(String(said[from...]))
        return pieces.map(\.trimmed).filter { !$0.isEmpty }
    }

    // MARK: - One thing

    func one(_ text: String) -> Reading? {
        let said = text.core
        guard !said.isEmpty else { return nil }
        for rule in [timer, alarm, agenda, reminder, event, note, ride, nearby, directions, message, mail, call, light, music, phone, shortcut, play, search, open, facts] {
            if let reading = rule(said) { return reading }
        }
        return nil
    }

    private static let make = "(?:set|start|create|make|add|give me|put on|new)(?: me)?"
    private static let an = "(?:(?:a|an|the|another|new|my|quick|short) )*"

    private func timer(_ said: String) -> Reading? {
        if Shape("(?:stop|cancel|end|turn off|clear|delete|remove) (?:(?:the|my|all|that|all the|of) )*timers?").fits(said) {
            return .acts([.cancelTimer])
        }
        if Shape("how (?:much time|long)(?: is| do i have)?(?: left)?(?: (?:is )?(?:left )?(?:on|for|of) (?:the |my )?(?:.+ )?timer)|how long left").fits(said) { return .acts([.timeLeft]) }
        let length = Length.pattern
        let shape = Shape("(?:\(Self.make) )?\(Self.an)(?:(?<name>\\p{L}+ )?timer (?:for|of|to) (?<after>\(length))|(?<before>\(length)) (?<name>\\p{L}+ )?timer)(?: (?:for|called|named) (?:the |my )?(?<name>.+))?"
                          + "|(?:count ?down(?: from)?|time) (?<count>\(length))|wake me(?: up)? in (?<wake>\(length))")
        if let parts = shape.match(said) {
            let said = parts["after"] ?? parts["before"] ?? parts["count"] ?? parts["wake"]
            return said.flatMap(Length.seconds).map { .acts([.timer(seconds: $0, name: parts["name"]?.capitalisedFirst)]) }
        }
        return Shape("(?:\(Self.make) )?\(Self.an)timer").fits(said) ? .ask("For how long?", whole: "set a timer for {}") : nil
    }

    private func alarm(_ said: String) -> Reading? {
        if Shape("(?:stop|cancel|turn off|clear|delete|remove) (?:(?:the|my|all|that|all the|of) )*alarms?").fits(said) {
            return .acts([.cancelAlarms])
        }
        let ask = Reading.ask("For what time?", whole: "set an alarm for {}")
        if Shape("(?:\(Self.make) )?\(Self.an)alarm|wake me(?: up)?").fits(said) { return ask }
        let shape = Shape("(?:\(Self.make) )?\(Self.an)alarm(?: clock)?(?: for| at| to)? (?<a>.+)|wake me(?: up)?(?: at| by)? (?<b>.+)"
                          + "|(?:\(Self.make) )\(Self.an)(?<c>.+) alarm")
        guard let time = shape.match(said).flatMap({ $0["a"] ?? $0["b"] ?? $0["c"] }), 
              let when = Clock(now: now, calendar: calendar, early: true).only(time, bare: true) else { return nil }
        guard when.hasHour else { return .ask("At what time?", whole: "set an alarm for \(time) at {}") }
        return .acts([.alarm(when)])
    }

    private func agenda(_ said: String) -> Reading? {
        if Shape("(?:what(?:'s| are| is)|show me|read(?: me)?|list|do i have(?: any)?) (?:on )?(?:my |the |all my )?(?:open )?(?:reminders?|to-?dos?|to-?do list|tasks|shopping list)(?: list)?").fits(said) { return .acts([.reminders]) }
        let shape = Shape("(?:what(?:'s| is| do i have|'ve i got| have i got)|do i have (?:anything|something)|show me what(?:'s| is))(?: happening)? (?:on|in) (?:my |the )?(?:calendar|schedule|diary|agenda)(?<a> .+)?"
                          + "|(?:what(?:'s| is) (?:my |the )?(?:next )?(?:schedule|agenda|day)(?: like)?|what do i have(?: on)?|what am i doing|am i (?:free|busy)|do i have (?:anything|any (?:events|meetings|appointments))(?: on)?)(?<b> .+)?")
        guard let parts = shape.match(said) else { return nil }
        guard let day = parts["a"] ?? parts["b"] else { return .acts([.agenda(calendar.startOfDay(for: now))]) }
        return clock.only(day).map { .acts([.agenda(calendar.startOfDay(for: $0.date))]) }
    }

    private func reminder(_ said: String) -> Reading? {
        let list = "(?:reminders?|reminders list|to-?do list|to do list|shopping list|grocery list|groceries|list|tasks)"
        let shape = Shape("remind me(?<a> .+)?|(?:\(Self.make) )\(Self.an)(?:reminder|to-?do|to do|task)(?<b> .+)?"
                          + "|(?:add|put) (?<c>.+) (?:to|on|in|onto) (?:my |the )?\(list)")
        guard let parts = shape.match(said) else { return nil }
        let text = parts["a"] ?? parts["b"] ?? parts["c"] ?? ""
        if text.has(#"\bwhen(?:ever)? (?:i|we|he|she|they) (?:get|arrive|leave|reach|come|am|are)"#) { return .say("I can remind you at a time, but not at a place. Please say when.") }
        let (when, rest) = clock.find(in: text).map { (Optional($0.when), $0.rest) } ?? (nil, text)
        let what = rest.replacing(#"^(?:(?:to|about|that|of|for|saying|that says|called|named)\b[ :,]*)+"#, with: "")
            .replacing(#" (?:is|are)$"#, with: "").trimmingCharacters(in: CharacterSet(charactersIn: " .,!\""))
        guard !what.isEmpty else { return .ask("What should I remind you of?", whole: "remind me to {}\(text.isEmpty ? "" : " " + text)") }
        return .acts([.reminder(text: what.capitalisedFirst, when: when)])
    }

    /// "From 2 to 3 pm" as "at 2 pm", and how long that is.
    private func span(_ said: String) -> (said: String, minutes: Int)? {
        let hour = #"\d{1,2}(?:[:.][0-5]\d)?"#
        guard let shape = try? NSRegularExpression(pattern: "\\bfrom (?<a>\(hour))(?<ah> ?[ap]\\.?m\\.?)? (?:to|until|till) (?<b>\(hour))(?<bh> ?[ap]\\.?m\\.?)?(?![\\w])", options: .caseInsensitive),
              let found = shape.firstMatch(in: said, range: NSRange(said.startIndex..., in: said)), let range = Range(found.range, in: said) else { return nil }
        let parts = Parts(text: said, found: found)
        let half = parts["ah"] ?? parts["bh"] ?? ""
        guard let from = clock.only("tomorrow at \(parts["a"]!)\(half)"), let to = clock.only("tomorrow at \(parts["b"]!)\(parts["bh"] ?? "")") else { return nil }
        let minutes = Int(to.date.timeIntervalSince(from.date) / 60)
        return (said.replacingCharacters(in: range, with: "at \(parts["a"]!)\(half)"), ((minutes % 720) + 720) % 720)
    }

    private func event(_ whole: String) -> Reading? {
        let span = span(whole)
        let said = span?.said ?? whole
        let (when, rest) = clock.find(in: said).map { (Optional($0.when), $0.rest) } ?? (nil, said)
        let calendar = "(?: (?:to|in|on) (?:my |the )?(?:calendar|schedule|diary))"
        let shape = Shape("(?:\(Self.make)|set up|arrange|organi[sz]e|schedule|book|put|plan) \(Self.an)(?:calendar )?(?<kind>event|appointment|meeting|entry|call|lunch|dinner|breakfast|party)\(calendar)?"
                          + "(?<how> (?:called|named|titled|for|about|with|to|saying)\\b)?(?: (?<title>.+?))?\(calendar)?"
                          + "|(?:add|put|schedule) (?<a>.+?)\(calendar)|schedule (?:(?:a|an|the) )?(?<b>.+)")
        guard let parts = shape.match(rest) else { return nil }
        let kind = parts["kind"]?.lowercased()
        var title = parts["a"] ?? parts["b"] ?? parts["title"] ?? ""
        let how = parts["how"]?.lowercased()
        if let kind, how == "with" || !["event", "entry", "appointment", "meeting"].contains(kind) {
            title = [kind, how, title].compactMap { $0 }.joined(separator: " ").trimmed
        } else if title.isEmpty, let kind, kind == "meeting" || kind == "appointment" {
            title = kind
        }
        guard !title.isEmpty else { return .ask(when == nil ? "What is it, and when?" : "What is it?", whole: when == nil ? "add an event called {}" : "\(said) called {}") }
        guard let when else { return .ask("When is it?", whole: "add an event called \(title) {}") }
        return .acts([.event(title: title.capitalisedFirst, when: when, minutes: span.map { $0.minutes == 0 ? 60 : $0.minutes } ?? 60)])
    }

    private func ride(_ said: String) -> Reading? {
        guard Shape("(?:call|order|get|book)(?: me)? (?:an? )?(?:uber|taxi|cab|ride)(?: (?:to|for) .+)?").fits(said), let uber = Places.named("Uber") else { return nil }
        return .acts([.open(uber)])
    }

    /// "Where is the closest pharmacy", "find a coffee shop near me".
    private func nearby(_ said: String) -> Reading? {
        let near = "(?: (?:near (?:me|here|by)|nearby|around here|close by|in the area))"
        let shape = Shape("(?:(?:find|show|search|look)(?: me)?(?: for)?|where(?:'s| is| are| can i find)|is there) (?:(?:a|an|the|some|any|good) )*(?:(?:closest|nearest) (?<a>.+)|(?<b>.+?)\(near))|(?<c>.+?)\(near)")
        guard let what = shape.match(said).flatMap({ $0["a"] ?? $0["b"] ?? $0["c"] }), let maps = Places.named("Maps") else { return nil }
        return .acts([.search(maps, query: what.replacing("\(near)$", with: ""))])
    }

    private func note(_ said: String) -> Reading? {
        let shape = Shape("(?:\(Self.make)|take|write|write down|jot down|leave) \(Self.an)note(?:(?: (?:that|saying|which says|that says|of|to self|down))? ?:?(?<a> .+))?"
                          + "|(?:note|note down|make a note|take note|write down|jot down)(?: that| of|:)? (?<b>.+)")
        guard let parts = shape.match(said) else { return nil }
        guard let text = parts["a"] ?? parts["b"] else { return .ask("What should the note say?", whole: "take a note saying {}") }
        return .acts([.note(text.replacing(#"^(?:called|named|titled|to self|myself)[\s:,]+"#, with: "").capitalisedFirst)])
    }

    private func directions(_ said: String) -> Reading? {
        let by = "(?: (?:by|on|via|using) (?<how>car|foot|train|bus|tram|public transport|transit|metro|walking|driving))?"
        let shape = Shape("(?:(?:get|give me|show me|find)(?: me)? )?(?:(?<adverb>driving|walking|transit) )?directions (?:to|for) (?<a>.+?)\(by)"
                          + "|(?:navigate|(?:take|drive|walk|get) me|drive|walk|(?:find |show me )?(?:the |a )?(?:route|way)|how (?:do|can) i get) (?:to|home)(?: (?<b>.+?))?\(by)"
                          + "|how (?:far|long)(?: is it| does it take)?(?: to get)? to (?<c>.+)")
        guard let parts = shape.match(said) else { return nil }
        let goal = parts["a"] ?? parts["b"] ?? parts["c"] ?? (said.has(#"\bhome\b"#) ? "home" : "")
        guard !goal.isEmpty else { return .ask("Where to?", whole: "directions to {}") }
        guard Places.named(goal, added: added) == nil || goal.lowercased() == "home" else { return nil }  // "take me to Instagram"
        let how = "\(parts["how"] ?? "") \(parts["adverb"] ?? "") \(said.lowercased().hasPrefix("walk") ? "walking" : "")"
        let travel: Act.Travel = how.has("foot|walk") ? .walk : how.has("train|bus|tram|public|transit|metro") ? .transit : .car
        return .acts([.directions(to: goal, how: travel)])
    }

    private static let who = #"(?:my )?[\p{L}\d][\p{L}\d'.-]*(?:(?-i: (?!I\b)\p{Lu}[\p{L}'-]+))*"#
    private static let through = "(?: (?:on|via|with|using|in|over|through) (?<app>whatsapp|whats app|messages|imessage|sms))?"

    private func message(_ said: String) -> Reading? {
        let saying = #"(?:,? (?:saying|to say|that says|and say|and tell (?:him|her|them)|that)|:|,)"#
        let kind = "(?<kind>text message|whatsapp message|whatsapp|message|text|imessage|sms)"
        let shape = Shape("(?:send|write) (?:a |an )?(?<none>text message|whatsapp message|whatsapp|message|text)|(?:text|message|(?<w>whatsapp)|tell|let) (?<a>\(Self.who))(?: know)?\(Self.through)(?:\(saying)? (?<at>.+?))?"
                          + "|(?:send|write) (?:a |an )?\(kind) to (?<b>.+?)\(Self.through)(?:\(saying) (?<bt>.+?))?"
                          + "|(?:send|write) (?<c>\(Self.who)) (?:a |an )?(?<k2>text message|whatsapp message|whatsapp|message|text)\(Self.through)(?:\(saying) (?<ct>.+?))?")
        guard let parts = shape.match(said) else { return nil }
        let app = parts["app"] ?? parts["w"] ?? parts["kind"] ?? parts["k2"] ?? parts["none"] ?? ""
        let whatsApp = app.lowercased().has("whats") ? Places.named("WhatsApp") : nil
        let on = whatsApp == nil ? "" : " on WhatsApp"
        if parts["none"] != nil { return .ask("Who is it for?", whole: "send a message to {}\(on)") }
        guard let who = parts["a"] ?? parts["b"] ?? parts["c"], !who.lowercased().has("^(?:me|us|it|this|that|him|her|them)$") else {
            return said.lowercased().has("^(?:tell|let) me") ? nil : .ask("Who do you mean?", whole: "send a message to {}\(on)")
        }
        guard let text = parts["at"] ?? parts["bt"] ?? parts["ct"] else {
            return said.lowercased().hasPrefix("let ") ? nil : .ask("What should it say?", whole: "send a message to \(who)\(on) saying {}")
        }
        return .acts([.message(to: who, text: text.capitalisedFirst, app: whatsApp)])
    }

    private func mail(_ said: String) -> Reading? {
        let word = "(?:e-?mail|mail)"
        let shape = Shape("(?:\(word)|(?:send|write|draft|compose) (?:an? |another )?\(word) to) (?<a>.+?)(?:,? (?:saying|about|that says|to say|that|:) (?<at>.+))?"
                          + "|(?:send|write) (?<b>\(Self.who)) an? \(word)(?:,? (?:saying|about|that says|to say) (?<bt>.+))?"
                          + "|(?:send|write|draft|compose) (?:an? |another )?(?<none>\(word))")
        guard let parts = shape.match(said) else { return nil }
        if parts["none"] != nil { return .ask("Who is it for?", whole: "send an email to {}") }
        guard let who = parts["a"] ?? parts["b"] else { return nil }
        return .acts([.mail(to: who, text: (parts["at"] ?? parts["bt"] ?? "").capitalisedFirst)])
    }

    private func call(_ said: String) -> Reading? {
        let shape = Shape("(?<video>facetime|video ?call|face time)(?: (?<a>.+))?|(?:call|ring|phone|dial|give)(?: up)?(?: (?<b>.+?))?(?: a (?:call|ring))?(?: on (?:the )?(?:speaker|phone|mobile))?")
        guard let parts = shape.match(said) else { return nil }
        let who = parts["a"] ?? parts["b"]
        if said.lowercased().hasPrefix("give"), !said.lowercased().has("a (?:call|ring)") { return nil }
        guard let who, !who.lowercased().has("^(?:someone|somebody|him|her|them)$") else { return .ask("Who?", whole: parts["video"] == nil ? "call {}" : "facetime {}") }
        guard who.split(separator: " ").count < 6 else { return nil }
        return .acts([.call(who, video: parts["video"] != nil)])
    }

    private func light(_ said: String) -> Reading? {
        let torch = "(?:torch|flash ?light|flash|lamp|light)"
        if let parts = Shape("(?:turn|switch|put) (?<a>on|off) (?:the |my )?\(torch)|(?:turn|switch|put) (?:the |my )?\(torch) (?<b>on|off)|\(torch) (?<c>on|off)|(?<d>torch|flash ?light)").match(said) {
            return .acts([.torch((parts["a"] ?? parts["b"] ?? parts["c"])?.lowercased() != "off")])
        }
        let screen = "(?:the |my )?(?:screen )?brightness"
        if let parts = Shape("(?:turn|set|put|change|bring) \(screen)(?: up| down)? to (?<n>\(Number.pattern)|full|max|half)(?: ?%| percent)?").match(said), let level = parts["n"]?.lowercased() {
            let value = ["full": 100, "max": 100, "half": 50][level] ?? Number.value(level).map { Int($0) } ?? 50
            return .acts([.brightness(.to(min(100, max(0, value))))])
        }
        if Shape("(?:turn|bring) \(screen) up|turn up \(screen)|(?:raise|increase) \(screen)|(?:make (?:the screen|it) )?brighter|brighten(?: the)? screen").fits(said) { return .acts([.brightness(.up)]) }
        if Shape("(?:turn|bring) \(screen) down|turn down \(screen)|(?:lower|reduce|decrease) \(screen)|(?:make (?:the screen|it) )?(?:darker|dimmer)|dim(?: the)? screen").fits(said) { return .acts([.brightness(.down)]) }
        return nil
    }

    private func music(_ said: String) -> Reading? {
        let it = "(?:(?:the |this |my |some )?(?:music|song|track|playback)|it)"
        for (act, pattern) in [(Act.Music.pause, "(?:pause|stop)(?: \(it))|pause"), (.play, "(?:play|resume|unpause|continue)(?: \(it))|resume"),
                               (.next, "(?:(?:play |skip to )?(?:the )?next (?:song|track)|skip(?: \(it))?|next)"),
                               (.previous, "(?:play |go back to )?(?:the )?(?:previous|last) (?:song|track)")] where Shape(pattern).fits(said) {
            return .acts([.music(act)])
        }
        return nil
    }

    /// Things that iOS keeps from apps. A shortcut of the user's own can do most of them.
    private func phone(_ said: String) -> Reading? {
        if Shape("(?:(?:turn|bring) )?(?:the |my )?(?:volume|sound)(?: up| down)?(?: to .+)?|(?:turn|bring) (?:up|down) (?:the |my )?(?:volume|sound)|turn (?:it|the music) (?:up|down)|set (?:the )?volume.*|louder|quieter|(?:make it )(?:louder|quieter)|(?:un)?mute").fits(said) {
            return .say("Apple does not let apps change the volume. The buttons on the side do.")
        }
        if Shape("(?:read|check|show)(?: me)? (?:my |the )?(?:(?:last|latest|new|unread|newest) )*(?:messages?|texts?|e-?mails?|mail|whatsapps?|whatsapp messages|notifications?)(?: from .+)?|reply to .+").fits(said) {
            return .say("Apple does not let apps read your messages. I can open the app: say “open Messages”.")
        }
        let thing = "(?:wi-?fi|bluetooth|air ?plane mode|flight mode|low power mode|battery saver|do not disturb|dnd|focus(?: mode)?|silent mode|dark mode|light mode|hotspot|personal hotspot|mobile data|cellular(?: data)?|rotation lock|vpn|location(?: services)?|(?:the )?lights|fan|heater|air ?con(?:ditioning)?|tv)"
        let shape = Shape("(?:turn|switch) (?<a>on|off|up|down) (?:the |my )?(?<at>\(thing))|(?:turn|switch) (?:the |my )?(?<bt>\(thing)) (?<b>on|off|up|down)"
                          + "|(?<c>enable|disable|mute|unmute) (?:the |my )?(?<ct>\(thing)|phone)|(?<lock>lock|restart|turn off) (?:the |my |this )?(?:phone|iphone|screen)|(?<shot>(?:take a )?screenshot)")
        if let parts = shape.match(said) {
            let name: String
            if parts["shot"] != nil { name = "Screenshot" }
            else if let lock = parts["lock"] { name = lock.lowercased() == "turn off" ? "Shut down" : lock.capitalisedFirst + " screen" }
            else {
                let thing = (parts["at"] ?? parts["bt"] ?? parts["ct"] ?? "").replacing("^wi-?fi$", with: "Wi-Fi").capitalisedFirst
                let how = ["enable": "on", "disable": "off", "mute": "off", "unmute": "on"][parts["c"]?.lowercased() ?? ""]
                name = "\(thing) \(how ?? (parts["a"] ?? parts["b"] ?? "on").lowercased())"
            }
            if let own = shortcut(named: name) ?? shortcut(named: said) { return .acts([.shortcut(own)]) }
            return .say("Apple does not let apps do that. Make a shortcut called “\(name)” in the Shortcuts app, add it in my settings, and I'll run it when you say this.")
        }
        if Shape("(?:close|quit|kill|exit) .+").fits(said) { return .say("Apple does not let one app close another. Swipe it away in the app switcher.") }
        if Shape("(?:click|tap|press|scroll|swipe)(?: .+)?").fits(said) { return .say("Apple does not let me tap in other apps. I can open them at the right place, such as a search.") }
        return nil
    }

    func shortcut(named said: String) -> String? {
        shortcuts.first { $0.bare == said.bare || $0.bare.replacing("^(?:turn|switch)", with: "") == said.bare.replacing("^(?:turn|switch)", with: "") }
    }

    private func shortcut(_ said: String) -> Reading? {
        if let own = shortcut(named: said) { return .acts([.shortcut(own)]) }
        guard let name = Shape("(?:run|start|do|launch) (?:the |my )?(?<a>.+?) shortcut|run (?:the )?shortcut (?:called |named )?(?<b>.+)").match(said).flatMap({ $0["a"] ?? $0["b"] }) else { return nil }
        return .acts([.shortcut(shortcut(named: name) ?? name.capitalisedFirst)])
    }

    private func play(_ said: String) -> Reading? {
        guard let parts = Shape("(?:open|launch|go to) (?<where>[\\p{L} ]+?) and (?<verb>play) (?<what>.+)|(?<verb>play|listen to|put on|watch)(?: me)? (?<what>.+?)(?: (?:on|in|from|with|using) (?<where>[\\p{L} ]+))?").match(said),
              let verb = parts["verb"]?.lowercased(), var what = parts["what"] else { return nil }
        var place = parts["where"].flatMap { Places.named($0, added: added) }
        if place == nil, let said = parts["where"] { what = "\(what) on \(said)" }  // "play Money on my mind"
        if what.lowercased().has("^(?:something|a song|a video)$") { return .ask("What should I play?", whole: "play {}") }
        what = what.replacing("^(?:the song|the video|the movie|some|a video of|videos? (?:of|about)|songs? by) ", with: "")
        if place == nil { place = verb == "watch" ? Places.named("YouTube") : player.flatMap { Places.named($0, added: added) } }
        guard let place else { return .ask("On Spotify, YouTube or Music?", whole: "play \(what) on {}") }
        return .acts([.search(place, query: what)])
    }

    private func search(_ said: String) -> Reading? {
        if Shape("(?:search|google|look something up|find something)(?: for)?(?: something)?").fits(said) { return .ask("What should I search for?", whole: "search for {}") }
        let find = "(?:search for|look up|look for|find(?: me)?|search)"
        let shape = Shape("(?:open|go to|on|in|launch) (?<a>[\\p{L} ]+?),? (?:and )?(?:then )?(?:search|look|find)(?: up)?(?: for)? (?<aq>.+)"
                          + "|search (?:on |in )?(?<b>[\\p{L} ]+?) for (?<bq>.+)|\(find) (?<cq>.+) (?:on|in) (?<c>[\\p{L} ]+)|(?:google|\(find)) (?<q>.+)")
        guard let parts = shape.match(said) else { return nil }
        for (place, query) in [("a", "aq"), ("b", "bq"), ("c", "cq")] {
            if let query = parts[query], let place = parts[place].flatMap({ Places.named($0, added: added) }) {
                return place.links(query: "a").isEmpty ? .say("I can open \(place.name), but it has no way in to search.") : .acts([.search(place, query: query)])
            }
        }
        // The name was no app or site, so all of it is what to look for: "find a hotel in Rome".
        guard let query = Shape("(?:google|\(find)) (?<q>.+)").match(said)?["q"], let google = Places.named("Google") else { return nil }
        return .acts([.search(google, query: query)])
    }

    private func open(_ said: String) -> Reading? {
        guard let parts = Shape("(?:open|launch|start|go to|take me to|show me|show|bring up|switch to|visit)(?: up)?(?<what> .+)?").match(said) else {
            return Places.named(said, added: added).map { .acts([.open($0)]) }  // only its name
        }
        guard let what = parts["what"], !what.lowercased().has("^(?:something|an app|some app)$") else { return .ask("What should I open?", whole: "open {}") }
        if let place = Places.named(what, added: added) { return .acts([.open(place)]) }
        let address = what.lowercased().replacing(#"\s+dot\s+"#, with: ".")
        if Shape(#"(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?"#).fits(address), let url = URL(string: address.hasPrefix("http") ? address : "https://\(address)") {
            return .acts([.web(url)])
        }
        if let own = shortcut(named: "open \(what.replacing("^(?:the|my) ", with: ""))") { return .acts([.shortcut(own)]) }
        guard said.lowercased().has("^(?:open|launch)"), what.split(separator: " ").count < 5 else { return nil }
        let name = what.replacing("^(?:the|my) ", with: "")
        return .say("I don't know how to open \(name). Make a shortcut called “Open \(name.capitalisedFirst)” with the action Open App, add it in my settings, and I will.")
    }

    private func facts(_ said: String) -> Reading? {
        if Shape("(?:what can (?:you|i) (?:do|say|ask)(?: you)?|help(?: me)?|what do you do)(?: to do)?").fits(said) { return .say(Self.examples) }
        let shown = DateFormatter()
        (shown.calendar, shown.timeZone, shown.locale) = (calendar, calendar.timeZone, Locale(identifier: "en_AU"))
        if Shape("(?:what(?:'s| is) the time|what time is it|time)(?: now)?").fits(said) { shown.dateFormat = "h:mm a"; return .say("It's \(shown.string(from: now)).") }
        if Shape("what(?:'s| is) (?:the |today's )?(?:date|day)(?: today)?|what day is it(?: today)?").fits(said) { shown.dateFormat = "EEEE, d MMMM"; return .say("It's \(shown.string(from: now)).") }
        if Shape("(?:how much |what(?:'s| is) (?:my |the )?)?battery(?: level| percentage| life)?(?: (?:do i have|is|have i got)(?: left)?| left)?").fits(said) { return .acts([.battery]) }
        if said.has(#"^(?:what(?:'s| is|'ll| will)|how(?:'s| is)|will it|is it going to) .*(?:weather|rain|temperature|forecast)|^(?:the )?weather"#), let weather = Places.named("Weather") { return .acts([.open(weather)]) }
        return Sums.answer(said).map { .say($0) }
    }
}
