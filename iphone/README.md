# Tillu for iPhone

Talk to your iPhone and it does it. No account, no cloud, and your voice never leaves the phone.

| Say this | What happens |
|---|---|
| "Set a timer for 5 minutes", then "make it 10", "cancel it" | Sets it, changes it, takes it back. It rings when the phone is locked or silent |
| "Wake me at 6:30 tomorrow", "Set an alarm for every weekday at 7" | Sets the alarm |
| "Remind me to call mum tomorrow at 6 pm", then "no, dad" | Adds a reminder, and corrects it |
| "Add an event on Friday from 2 to 3 called Dentist", "What's on my calendar tomorrow?" | Adds it, reads the day out |
| "Open Spotify", "Search YouTube for lofi beats", "Play Queen on Spotify" | Opens the app, at the search |
| "Directions to Bondi Beach by train", "Where is the closest pharmacy?" | Opens Maps there |
| "Call mum", "Text Sam I'm running late", "WhatsApp Priya saying happy new year" | Finds the number and writes the message. **You press Send** |
| "Take a note saying the code is 4711" | In Obsidian or Notes, it asks once |
| "Turn on the torch", "Make it brighter", "What is 25 times 48?" | Does it at once |
| "When I say morning, turn on the torch and open Spotify", then "Morning" | A routine |

If something is missing, it asks: "Set a timer": "For how long?"

## Put it on your iPhone

You need a Mac with Xcode 27, and iOS 26.1 or later on the iPhone.

1. Get the newest version:

   ```bash
   cd ~/tillu && git pull && open iphone/Tillu.xcodeproj
   ```
2. In Xcode, click **Tillu** at the top of the list on the left, then **Signing & Capabilities**, and choose your team.
3. Connect the iPhone, choose it at the top of the window and press **Run**.
4. The first time, the iPhone may want two things: **Settings > Privacy & Security > Developer Mode**, and **Settings > General >
   VPN & Device Management** to trust your account.

With a free Apple Account the app stops opening after 7 days. Press **Run** again, and it keeps what it knows.

## Start it quickly

- **Action button:** Settings > Action Button > Shortcut > *Talk to Tillu*
- **Back tap:** Settings > Accessibility > Touch > Back Tap > *Talk to Tillu*
- **Siri:** "Talk to Tillu"
- **While it is open,** just say "Tillu" and what you want

## What Apple does not allow

These hold for every app, not only for this one:

- **It cannot tap, type or read in other apps.** It can only open them, at a search or a page if they have a link for it.
- **It cannot hear its name while it is closed** or in the background.
- **It cannot switch Wi-Fi, Bluetooth, Focus and the like, or change the volume.** The Shortcuts app can do most of these. Make a
  shortcut there, such as "Wi-Fi off", add its name in Tillu's settings, and Tillu runs it when you say it.
- **One app at a time.** Once it opens another app, iOS stops it. So it does everything else first.

## How it understands you

Speech is written down by iOS on the phone itself (`requiresOnDeviceRecognition`). Plain rules in `TilluKit` turn the text into one
of about 20 things that it can do. What the rules don't know goes to Apple's language model on the phone, if yours has Apple
Intelligence (iPhone 15 Pro or later). That model only rewrites your request, and the rules check it again, so it cannot make
the phone do anything else.

## For developers

```bash
cd iphone/TilluKit && swift test      # the rules, on a Mac or Linux
```

`TilluKit` is the understanding, `Tillu` the app (`Hands.swift` does things, `Ear.swift` hears, `Session.swift` leads the conversation),
and `TilluUITests` uses the app in the simulator. The links to other apps are in `TilluKit/Sources/TilluKit/Act.swift`. Those of
Apple's apps were checked in the simulator, except the ones it does not have, such as Notes. Those of other apps are not promised by
their makers and still have to be tried on a phone. Hearing, calls and messages also need a real iPhone.
