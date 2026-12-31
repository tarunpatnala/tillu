import AppIntents

/// For the Action button, the back tap, a Home Screen icon, and "Hey Siri, talk to Tillu".
struct TalkToTillu: AppIntent {
    static let title: LocalizedStringResource = "Talk to Tillu"
    static let description = IntentDescription("Opens Tillu and starts listening.")
    static let openAppWhenRun = true

    @MainActor
    func perform() async throws -> some IntentResult {
        Session.shared.listen()
        return .result()
    }
}

/// "Hey Siri, ask Tillu": Siri writes the request down, and Tillu does it.
struct AskTillu: AppIntent {
    static let title: LocalizedStringResource = "Ask Tillu"
    static let description = IntentDescription("Opens Tillu and does what you say.")
    static let openAppWhenRun = true

    @Parameter(title: "Request", requestValueDialog: "What should I do?")
    var request: String

    @MainActor
    func perform() async throws -> some IntentResult {
        Session.shared.submit(request)
        return .result()
    }
}

struct TilluShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: TalkToTillu(), phrases: ["Talk to \(.applicationName)", "Hey \(.applicationName)", "Wake \(.applicationName)"],
                    shortTitle: "Talk to Tillu", systemImageName: "mic.fill")
        AppShortcut(intent: AskTillu(), phrases: ["Ask \(.applicationName)", "Tell \(.applicationName)"], shortTitle: "Ask Tillu", systemImageName: "text.bubble")
    }
}
