import SwiftUI
import TilluKit

struct TalkView: View {
    @Environment(Session.self) private var session
    @State private var typed = ""
    @State private var showsSettings = false
    @FocusState private var typing: Bool

    private let examples = ["Set a timer for 5 minutes", "Remind me to call mum tomorrow at 6 pm", "Search YouTube for lofi beats", "Directions to Bondi Beach",
                            "When I say morning, turn on the torch and open Spotify"]

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                conversation
                if !session.choices.isEmpty { choices }
                timers
                button
                field
            }
            .background(Color.ink.ignoresSafeArea())
            .navigationTitle("Tillu")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Settings", systemImage: "gearshape") { showsSettings = true } }
            .sheet(isPresented: $showsSettings) { SettingsView().environment(session) }
        }
    }

    private var conversation: some View {
        ScrollViewReader { scroll in
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    if session.lines.isEmpty { hello }
                    ForEach(session.lines) { line in Bubble(text: line.text, mine: line.who == .you).id(line.id) }
                    if !session.hearing.isEmpty { Bubble(text: session.hearing, mine: true).opacity(0.6).id("hearing") }
                }
                .padding()
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: session.lines) { withAnimation { scroll.scrollTo(session.lines.last?.id, anchor: .bottom) } }
            .onChange(of: session.hearing) { scroll.scrollTo("hearing", anchor: .bottom) }
        }
    }

    private var hello: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("What should I do?").font(.title2.bold())
            ForEach(examples, id: \.self) { example in
                Button { session.submit(example) } label: {
                    Text(example).multilineTextAlignment(.leading).padding(.horizontal, 14).padding(.vertical, 10)
                        .background(Color.white.opacity(0.08), in: .rect(cornerRadius: 14))
                }
                .foregroundStyle(Color.mist)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var choices: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack {
                ForEach(session.choices, id: \.self) { choice in Button(choice) { session.submit(choice) }.buttonStyle(.bordered) }
            }
            .padding(.horizontal)
        }
        .padding(.vertical, 6)
    }

    private var timers: some View {
        ForEach(Countdowns.shared.all) { timer in
            TimelineView(.periodic(from: .now, by: 1)) { _ in
                if timer.end > .now {
                    Label { Text("\(Text(timer.end, style: .timer))\(timer.name.map { "  \($0)" } ?? "")").monospacedDigit() } icon: { Image(systemName: "timer") }
                        .font(.headline).foregroundStyle(Color.sky).padding(.vertical, 4)
                }
            }
        }
    }

    private var button: some View {
        VStack(spacing: 8) {
            Button(action: session.tapped) {
                ZStack {
                    Circle().stroke(Color.sky.opacity(0.35), lineWidth: 3).frame(width: 92, height: 92)
                        .scaleEffect(session.state == .listening ? 1 + CGFloat(session.level) * 0.5 : 1).animation(.easeOut(duration: 0.12), value: session.level)
                    Circle().fill(session.state == .listening ? Color.sky : Color.white.opacity(0.10)).frame(width: 78, height: 78)
                    if session.state == .thinking { ProgressView().tint(.sky) } else {
                        Image(systemName: session.state == .listening ? "waveform" : "mic.fill").font(.system(size: 30, weight: .semibold))
                            .foregroundStyle(session.state == .listening ? Color.ink : Color.sky)
                    }
                }
            }
            .accessibilityLabel(session.state == .listening ? "Stop listening" : "Talk")
            Text(under).font(.footnote).foregroundStyle(.secondary)
        }
        .padding(.top, 10)
    }

    private var under: String {
        switch session.state {
        case .resting: "Tap and talk"
        case .waiting: "Say “Tillu”, or tap"
        case .listening: "Listening"
        case .thinking: "One moment"
        }
    }

    private var field: some View {
        HStack {
            TextField("Or type here", text: $typed).focused($typing).submitLabel(.send).onSubmit(send).accessibilityIdentifier("request")
            if !typed.isEmpty { Button("Send", systemImage: "arrow.up.circle.fill", action: send).labelStyle(.iconOnly).font(.title2) }
        }
        .padding(.horizontal, 16).padding(.vertical, 11)
        .background(Color.white.opacity(0.08), in: .capsule)
        .padding()
    }

    private func send() {
        let text = typed
        typed = ""
        session.submit(text)
    }
}

private struct Bubble: View {
    let text: String
    let mine: Bool

    var body: some View {
        Text(text)
            .padding(.horizontal, 14).padding(.vertical, 10)
            .foregroundStyle(mine ? Color.ink : Color.mist)
            .background(mine ? Color.sky : Color.white.opacity(0.10), in: .rect(cornerRadius: 18))
            .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
            .textSelection(.enabled)
            .accessibilityIdentifier(mine ? "you" : "tillu")
    }
}
