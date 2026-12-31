import AVFoundation

/// Says questions aloud, and answers too if the user wants that.
@MainActor
final class Voice: NSObject, AVSpeechSynthesizerDelegate {
    private let speaker = AVSpeechSynthesizer()
    private var done: CheckedContinuation<Void, Never>?

    override init() {
        super.init()
        speaker.delegate = self
    }

    func say(_ text: String) async {
        hush()
        try? AVAudioSession.sharedInstance().setCategory(.playAndRecord, options: [.duckOthers, .defaultToSpeaker, .allowBluetoothHFP])
        try? AVAudioSession.sharedInstance().setActive(true)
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
