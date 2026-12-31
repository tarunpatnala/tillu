import AVFoundation

/// Says questions aloud, and answers too if the user wants that.
@MainActor
final class Voice: NSObject, AVSpeechSynthesizerDelegate {
    private let sound: Sound
    private let speaker = AVSpeechSynthesizer()
    private var done: CheckedContinuation<Void, Never>?

    init(_ sound: Sound) {
        self.sound = sound
        super.init()
        speaker.delegate = self
    }

    func say(_ text: String) async {
        hush()
        await sound.prepareToSpeak()
        await withCheckedContinuation {
            done = $0
            speaker.speak(AVSpeechUtterance(string: text.replacingOccurrences(of: "[“”]", with: "", options: .regularExpression)))
        }
    }

    func hush() {
        speaker.stopSpeaking(at: .immediate)
        over()
    }

    private func over() {
        done?.resume()
        done = nil
    }

    nonisolated func speechSynthesizer(_: AVSpeechSynthesizer, didFinish _: AVSpeechUtterance) { Task { @MainActor in over() } }
}
