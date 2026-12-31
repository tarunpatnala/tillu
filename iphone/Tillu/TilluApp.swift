import SwiftUI

@main
struct TilluApp: App {
    @State private var session = Session.shared
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            TalkView()
                .environment(session)
                .preferredColorScheme(.dark)
                .tint(.sky)
                .onOpenURL { session.shortcutCameBack($0) }
                .onChange(of: phase, initial: true) {
                    // In between it is "inactive", also while iOS asks whether Tillu may use the microphone.
                    if phase != .inactive { session.seen(phase == .active) }
                }
        }
    }
}

extension Color {
    static let sky = Color(red: 0.40, green: 0.78, blue: 1.0)
    static let ink = Color(red: 0.07, green: 0.08, blue: 0.10)
    static let mist = Color(white: 0.82)
}
