import AVFoundation
import Speech

/// The microphone and the speaker, on a thread of their own, because iOS can take its time to switch them.
///
/// The microphone stays open between two sentences. Opening it anew takes a moment in which the name would be missed.
final class Sound: @unchecked Sendable {
    private let queue = DispatchQueue(label: "tillu.sound", qos: .userInitiated)
    // Only touched on the queue.
    private let engine = AVAudioEngine()
    private var active = false
    private var tapped = false

    // Touched from everywhere, so only with the lock.
    private let lock = NSLock()
    private var sink: SFSpeechAudioBufferRecognitionRequest?
    private var loudness: Float = 0
    private var broken = false

    init() {
        let center = NotificationCenter.default
        // Headphones were plugged in or out, or a call came: what is open now stays silent.
        center.addObserver(forName: .AVAudioEngineConfigurationChange, object: engine, queue: nil) { [weak self] _ in self?.lost() }
        center.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: nil) { [weak self] _ in self?.lost() }
        center.addObserver(forName: AVAudioSession.mediaServicesWereResetNotification, object: nil, queue: nil) { [weak self] _ in self?.lost() }
    }

    var level: Float { lock.withLock { loudness } }
    /// It has to be opened again.
    var isLost: Bool { lock.withLock { broken } }

    private func lost() { lock.withLock { broken = true } }

    /// Send what the microphone hears to this request from now on.
    func listen(into request: SFSpeechAudioBufferRecognitionRequest) async throws {
        try await onQueue { [self] in
            if isLost { shut() }
            if !(tapped && engine.isRunning) { try open() }
            lock.withLock { (sink, loudness) = (request, 0) }
        }
    }

    /// Nobody listens for a while, but the microphone stays open.
    func pause() { lock.withLock { (sink, loudness) = (nil, 0) } }

    /// Let go of the microphone, and give other apps their sound back.
    func close() {
        pause()
        queue.async { [self] in shut() }
    }

    func prepareToSpeak() async { try? await onQueue { [self] in try activate() } }

    private func onQueue(_ work: @escaping @Sendable () throws -> Void) async throws {
        try await withCheckedThrowingContinuation { (done: CheckedContinuation<Void, Error>) in
            queue.async { done.resume(with: Result(catching: work)) }
        }
    }

    // MARK: - On the queue

    private func activate() throws {
        guard !active else { return }
        let session = AVAudioSession.sharedInstance()
        // Together with your music, and without making it quieter while Tillu only waits for its name.
        try session.setCategory(.playAndRecord, options: [.mixWithOthers, .defaultToSpeaker, .allowBluetoothHFP])
        try session.setActive(true)
        active = true
    }

    private func open() throws {
        try activate()
        let input = engine.inputNode
        if tapped { input.removeTap(onBus: 0) }
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else { throw Trouble("iOS gives me no microphone right now. Another app may be using it.") }
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in self?.heard(buffer) }
        tapped = true
        engine.prepare()
        try engine.start()
        lock.withLock { broken = false }
    }

    private func shut() {
        if tapped { engine.inputNode.removeTap(onBus: 0) }
        tapped = false
        engine.stop()
        if active { try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation) }
        active = false
        lock.withLock { broken = false }
    }

    // MARK: - On the thread of the sound

    private func heard(_ buffer: AVAudioPCMBuffer) {
        lock.lock()
        defer { lock.unlock() }
        guard let sink else { return }
        sink.append(buffer)
        guard let samples = buffer.floatChannelData?[0], buffer.frameLength > 0 else { return }
        var sum: Float = 0
        for n in 0..<Int(buffer.frameLength) { sum += samples[n] * samples[n] }
        loudness = min(1, (sum / Float(buffer.frameLength)).squareRoot() * 14)
    }
}
