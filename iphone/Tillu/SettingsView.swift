import SwiftUI
import TilluKit

struct SettingsView: View {
    @Environment(Session.self) private var session
    @Environment(\.dismiss) private var dismiss
    @State private var shortcut = ""
    @State private var app = ""
    @State private var link = ""

    var body: some View {
        @Bindable var session = session
        NavigationStack {
            Form {
                Section {
                    Toggle("Listen for “Tillu” while the app is open", isOn: $session.settings.listensForName)
                    Toggle("Ask questions aloud", isOn: $session.settings.asksAloud)
                    Toggle("Read answers aloud", isOn: $session.settings.speaksAnswers)
                    Toggle("Use Apple's model on this iPhone", isOn: $session.settings.usesModel)
                } footer: {
                    Text("Everything happens on this iPhone. Your voice is never stored or sent. Other apps and sites that you open see what you search there.")
                }
                Section {
                    LabeledContent("Home") { TextField("Address", text: $session.settings.home).multilineTextAlignment(.trailing) }
                    Picker("Notes go to", selection: $session.settings.notes) { Text("Ask me").tag(""); Text("Obsidian").tag("Obsidian"); Text("Notes").tag("Notes") }
                    Picker("Music plays in", selection: $session.talk.player) {
                        Text("Ask me").tag(String?.none)
                        ForEach(["Spotify", "YouTube", "Music"], id: \.self) { Text($0).tag(String?.some($0)) }
                    }
                }
                Section {
                    ForEach(session.talk.routines.sorted { $0.key < $1.key }, id: \.key) { name, steps in
                        VStack(alignment: .leading) { Text(name.capitalisedFirst); Text(steps.joined(separator: ", ")).font(.footnote).foregroundStyle(.secondary) }
                    }
                    .onDelete { which in
                        let names = session.talk.routines.keys.sorted()
                        for n in which { session.talk.routines[names[n]] = nil }
                    }
                } header: { Text("Routines") } footer: { Text("Say “when I say morning, set a timer for 10 minutes and open Spotify”.") }
                Section {
                    ForEach(session.talk.shortcuts, id: \.self) { Text($0) }.onDelete { session.talk.shortcuts.remove(atOffsets: $0) }
                    HStack {
                        TextField("Name in the Shortcuts app", text: $shortcut)
                        Button("Add") { session.talk.shortcuts.append(shortcut.trimmingCharacters(in: .whitespaces)); shortcut = "" }
                            .disabled(shortcut.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                } header: { Text("Your shortcuts") } footer: {
                    Text("Say a name and Tillu runs it. This is the way to things that Apple keeps from apps: “Wi-Fi off”, “Do not disturb on”, or “Open” and the name of an app.")
                }
                Section {
                    ForEach(session.talk.added, id: \.name) { place in LabeledContent(place.name, value: place.app ?? "") }.onDelete { session.talk.added.remove(atOffsets: $0) }
                    TextField("App", text: $app)
                    TextField("Its link, such as myapp://", text: $link).textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                    Button("Add app") { session.talk.added.append(Place(name: app.trimmingCharacters(in: .whitespaces), link: link)); (app, link) = ("", "") }
                        .disabled(app.isEmpty || URL(string: link)?.scheme == nil)
                } header: { Text("More apps") } footer: { Text("Tillu knows \(Places.all.count) apps and sites.") }
                Section("Start it quickly") {
                    Text("Action button: Settings > Action Button > Shortcut > Talk to Tillu")
                    Text("Back tap: Settings > Accessibility > Touch > Back Tap > Talk to Tillu")
                    Text("Siri: “Talk to Tillu”, or “Ask Tillu”")
                }
                .font(.footnote)
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
        }
    }
}
