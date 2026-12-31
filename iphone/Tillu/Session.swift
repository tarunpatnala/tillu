import SwiftUI
import TilluKit

/// One conversation: what is said, what is done, and what is still being asked.
@MainActor @Observable
final class Session {
    static let shared = Session()

    struct Line: Identifiable, Equatable {
        enum Who { case you, tillu }
        let id = UUID()
        let who: Who
        var text: String
    }

    enum State: Equatable { case resting, waiting, listening, thinking }

    private(set) var lines: [Line] = []
    private(set) var state = State.resting
    private(set) var hearing = ""  // what is being said right now
    private(set) var level: Float = 0
    /// Choices for the question that is open, such as two people called Sam.
    private(set) var choices: [String] = []
    var settings: Settings {
        didSet {
            settings.save()
            if settings.listensForName != oldValue.listensForName { stop() }
        }
    }
    var talk: Talk { didSet { Store.save(talk, as: "talk") } }

    @ObservationIgnored private let ear: Ear
    @ObservationIgnored private let voice: Voice
    @ObservationIgnored private let brain = Brain()
    @ObservationIgnored private lazy var hands = Hands(session: self)
    @ObservationIgnored private var answer: CheckedContinuation<String?, Never>?
    @ObservationIgnored private var inFront = false
    @ObservationIgnored private var hearingTask: Task<Void, Never>?
    @ObservationIgnored private var misses = 0  // how often listening for its name failed in a row

    private init() {
        #if DEBUG
        if CommandLine.arguments.contains("-fresh") {  // for the tests: nothing remembered, and no microphone
            for name in ["talk", "settings", "timers"] { Store.remove(name) }
            var quiet = Settings()
            (quiet.listensForName, quiet.asksAloud) = (false, false)
            Store.save(quiet, as: "settings")
        }
        #endif
        let sound = Sound()
        (ear, voice) = (Ear(sound), Voice(sound))
        settings = Settings.load()
        talk = Store.load("talk") ?? Talk()
    }

    // MARK: - Being spoken to

    /// The button: start listening, or stop.
    func tapped() {
        if state == .listening { stop() } else { listen() }
    }

    func listen() {
        voice.hush()
        hear(named: false)
    }

    func stop() {
        voice.hush()
        hearingTask?.cancel()
        ear.stop()
        (hearing, level) = ("", 0)
        if state == .listening || state == .waiting { state = .resting }
        waitForName()
    }

    /// The app came to the front or left it. In the background iOS stops it, so it does not pretend to listen.
    func seen(_ now: Bool) {
        guard now != inFront else { return }
        inFront = now
        if now { waitForName() } else {
            hearingTask?.cancel()
            voice.hush()
            ear.close()
            if state != .thinking { state = .resting }
            (hearing, level) = ("", 0)
        }
    }

    /// With "Listen for Tillu" on, it hears its name for as long as it is open. Otherwise it lets go of the microphone.
    func waitForName() {
        guard state == .resting else { return }
        guard settings.listensForName, inFront, ear.mayListen else { return ear.close() }
        hear(named: true)
    }

    private func hear(named: Bool) {
        hearingTask?.cancel()
        hearingTask = Task {
            state = named ? .waiting : .listening
            for _ in 0..<30 where !inFront {  // the Action button is quicker than the app
                try? await Task.sleep(for: .milliseconds(100))
            }
            guard !Task.isCancelled else { return }
            let began = ContinuousClock.now
            do {
                let heard = try await ear.hear(named: named, words: Places.all.map(\.name) + talk.shortcuts + talk.routines.keys) { text, level in
                    self.level = level
                    let said = named ? Name.after(text) : text
                    if let said { (self.hearing, self.state) = (said, .listening) }
                }
                guard !Task.isCancelled else { return }
                (hearing, level, state, misses) = ("", 0, .resting, 0)
                if let heard, !heard.isEmpty { submit(heard) } else {
                    // iOS may end it at once, for example during a call. Then don't ask again and again.
                    if ContinuousClock.now - began < .seconds(1) { try? await Task.sleep(for: .seconds(1)) }
                    if !Task.isCancelled { waitForName() }
                }
            } catch {
                guard !Task.isCancelled else { return }
                (hearing, level, state) = ("", 0, .resting)
                guard named else {
                    tell(error.localizedDescription)
                    return waitForName()
                }
                misses += 1
                guard misses < 4 else {
                    ear.close()
                    return tell("I can't listen for my name now. Tap the button to talk. \(error.localizedDescription)")
                }
                try? await Task.sleep(for: .seconds(3))  // never again and again without a pause
                if !Task.isCancelled { waitForName() }
            }
        }
    }

    /// A request, or the answer to the question that is open. It may be typed as well.
    func submit(_ text: String) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        hearingTask?.cancel()
        ear.stop()
        voice.hush()
        lines.append(Line(who: .you, text: text))
        if let answer {
            (self.answer, choices) = (nil, [])
            answer.resume(returning: text)
            return
        }
        Task { await take(talk.hear(text), text) }
    }

    // MARK: - Answering

    private func take(_ reply: Reply, _ said: String, fromModel: Bool = false) async {
        switch reply {
        case .act(let acts, let instead):
            state = .thinking
            if instead { await hands.undo() }
            var done: [String] = []
            for act in acts {
                do { done.append(try await hands.perform(act)) } catch { done.append(error.localizedDescription) }
            }
            finish(done.joined(separator: "\n"))
        case .undo:
            finish(await hands.undo() ?? "There is nothing to take back.")
        case .say(let text):
            finish(text)
        case .ask(let question):
            state = .resting
            tell(question)
            await speakAndListen(question)
        case .think(let said):
            guard !fromModel, settings.usesModel else { return finish("I don't know how to do that. Say “what can you do” for examples.") }
            state = .thinking
            switch await brain.read(said) {
            case .request(let text): await take(talk.hear(fromModel: text, for: said), said, fromModel: true)
            case .answer(let text): finish(text)
            case .nothing(let why): finish(why)
            }
        }
    }

    private func finish(_ text: String) {
        talk.did(text)
        state = .resting
        tell(text)
        if settings.speaksAnswers { Task { await voice.say(text); waitForName() } } else { waitForName() }
    }

    private func tell(_ text: String) {
        lines.append(Line(who: .tillu, text: text))
        if lines.count > 60 { lines.removeFirst(lines.count - 60) }
    }

    private func speakAndListen(_ question: String) async {
        guard settings.asksAloud else { return waitForName() }
        await voice.say(question)
        if inFront, ear.mayListen { hear(named: false) }
    }

    /// Ask for something that only turns up while doing it, such as which Sam. nil when there is no answer.
    func ask(_ question: String, choices: [String] = []) async -> String? {
        tell(question)
        self.choices = choices
        state = .resting
        Task { await speakAndListen(question) }
        let said = await withCheckedContinuation { answer = $0 }
        state = .thinking
        return said.flatMap { ["never mind", "cancel", "stop", "nothing", "no"].contains($0.lowercased()) ? nil : $0 }
    }

    /// The Shortcuts app comes back here after a shortcut that Tillu ran.
    func shortcutCameBack(_ url: URL) {
        guard url.scheme == "tillu", url.host() == "failed" else { return }
        finish("That shortcut did not run. Its name in the Shortcuts app has to be the same as in my settings.")
    }
}

/// What the user can choose.
struct Settings: Codable, Equatable {
    var listensForName = true
    var asksAloud = true
    var speaksAnswers = false
    var usesModel = true
    var home = ""
    var notes = ""  // "Obsidian" or "Notes", once it is known

    static func load() -> Settings { Store.load("settings") ?? Settings() }
    func save() { Store.save(self, as: "settings") }
}

/// Small files that stay on the phone.
enum Store {
    private static func file(_ name: String) -> URL { URL.applicationSupportDirectory.appending(path: "\(name).json") }

    static func remove(_ name: String) { try? FileManager.default.removeItem(at: file(name)) }

    static func load<T: Decodable>(_ name: String) -> T? {
        (try? Data(contentsOf: file(name))).flatMap { try? JSONDecoder().decode(T.self, from: $0) }
    }

    static func save(_ value: some Encodable, as name: String) {
        try? FileManager.default.createDirectory(at: .applicationSupportDirectory, withIntermediateDirectories: true)
        try? JSONEncoder().encode(value).write(to: file(name), options: [.atomic, .completeFileProtection])
    }
}
