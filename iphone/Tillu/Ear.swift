import AVFAudio
import Speech
import TilluKit

struct Trouble: LocalizedError {
    let errorDescription: String?
    init(_ text: String) { errorDescription = text }

    /// What went wrong exactly, only in the tests.
    static func detail(_ what: Any) -> String {
        #if DEBUG
        return CommandLine.arguments.contains("-fresh") ? " [\(what)]" : ""
        #else
        return ""
        #endif
    }
}

/// Writes down what is said, only on this phone. Sound is neither stored nor sent.
@MainActor
final class Ear {
    private let sound: Sound
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?

    /// After this long without a new word, the sentence is over.
    private let quiet: Duration = .milliseconds(1300)
    /// Nobody said anything after the button was pressed.
    private let patience: Duration = .seconds(7)
    /// While it waits for its name it begins anew after this long, because what is written down keeps growing.
    private let renew: Duration = .seconds(50)

    init(_ sound: Sound) { self.sound = sound }

    /// Has the user allowed it before? Asking belongs to the button, and not to opening the app.
    var mayListen: Bool {
        AVAudioApplication.shared.recordPermission == .granted && SFSpeechRecognizer.authorizationStatus() == .authorized
    }

    /// Stop writing down. The microphone stays open for the next sentence, until `close`.
    func stop() {
        sound.pause()
        request?.endAudio()
        task?.cancel()
        (request, task) = (nil, nil)
    }

    func close() {
        stop()
        sound.close()
    }

    /// The sentence that is said now, or with `named` the one after its name. nil when there was none.
    func hear(named: Bool, words: [String], progress: @escaping (String, Float) -> Void) async throws -> String? {
        try await allow()
        stop()
        guard let recogniser = Self.recogniser() else {
            throw Trouble("This iPhone cannot write speech down by itself yet. Turn on Dictation in Settings > General > Keyboard, and wait for its download.")
        }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        request.contextualStrings = ["Tillu", "Hey Tillu"] + words.prefix(90)
        self.request = request
        defer { if self.request === request { stop() } }  // someone else may be listening by now
        try await sound.listen(into: request)
        try Task.checkCancellation()

        let heard = Heard()
        task = recogniser.recognitionTask(with: request) { @Sendable result, error in
            if let result {
                heard.add(result.bestTranscription.formattedString, pause: result.speechRecognitionMetadata != nil, over: result.isFinal)
            } else if let error { heard.end(error as NSError) }
        }

        let clock = ContinuousClock()
        let began = clock.now
        var (last, changed) = ("", clock.now)
        while true {
            try await Task.sleep(for: .milliseconds(80))
            let (text, over) = heard.now
            if text != last { (last, changed) = (text, clock.now) }
            progress(text, sound.level)
            if sound.isLost { try await sound.listen(into: request) }  // headphones came or went
            if over, text.isEmpty, let why = heard.trouble { throw Trouble("iOS could not write down what you said: \(why.localizedDescription) (\(why.code))") }
            let said = named ? Name.after(text) : text
            let still = clock.now - changed
            if let said, !said.isEmpty, still > quiet || over { return said }
            if named {
                if said != nil, still > patience { return nil }  // only its name
                if over || said == nil && clock.now - began > renew { return nil }
            } else if over || text.isEmpty && clock.now - began > patience { return nil }
        }
    }

    private func allow() async throws {
        guard await AVAudioApplication.requestRecordPermission() else { throw Trouble("I need the microphone to hear you. Allow it in Settings > Apps > Tillu, or type.") }
        let speech = await withCheckedContinuation { done in SFSpeechRecognizer.requestAuthorization { @Sendable status in done.resume(returning: status) } }
        guard speech == .authorized else { throw Trouble("I need Speech Recognition to hear you. Allow it in Settings > Apps > Tillu, or type.") }
    }

    /// One that works without the internet, in the user's kind of English if there is one.
    private static func recogniser() -> SFSpeechRecognizer? {
        [Locale.current, Locale(identifier: "en-AU"), Locale(identifier: "en-US"), Locale(identifier: "en-GB")]
            .filter { $0.language.languageCode?.identifier == "en" }.lazy.compactMap(SFSpeechRecognizer.init(locale:))
            .first { $0.supportsOnDeviceRecognition && $0.isAvailable }
    }
}

/// The words come from another thread.
private final class Heard: @unchecked Sendable {
    private let lock = NSLock()
    private var (said, over) = (Transcript(), false)
    private var error: NSError?
    var now: (String, Bool) { lock.withLock { (said.text, over) } }

    func add(_ text: String, pause: Bool, over: Bool) {
        lock.withLock {
            said.hear(text, pause: pause)
            self.over = over
        }
    }

    func end(_ why: NSError) { lock.withLock { (over, error) = (true, why) } }
    /// Not when nobody spoke (1110), or when it was stopped (216, 301).
    var trouble: NSError? { lock.withLock { error.flatMap { [1110, 216, 301].contains($0.code) ? nil : $0 } } }
}
