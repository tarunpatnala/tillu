# Settings and troubleshooting

## Settings

`~/.config/tillu/config.toml`. Every line is optional, and these are the defaults. Restart Tillu after a change.

```toml
hotkey = "ctrl+space"
listen = true            # listen for the name
sensitivity = 0.5        # 0 to 1. Higher hears you more easily, and wakes by mistake more often
microphone = ""          # part of a name, "system" for the one macOS uses, or empty for the Mac's own
accurate = true          # write requests down with Parakeet as well as Whisper. English only
whisper_model = "small.en"
language = "en"          # "te" or "hi" adds short commands in Telugu or Hindi, see below
words = []               # names you say often, such as ["Doomsday", "Priya Sharma"]
quieter = true           # turn the Mac's sound down to a quarter while it listens to a request
ask_aloud = true         # say questions aloud, and hear your answer without its name
speak = false            # read answers aloud as well
voice = ""               # a name from `say -v '?'`, or empty for the voice macOS uses
note_app = ""            # which app you prefer for notes, such as "Obsidian". Empty: it asks once and fills it in
message_app = ""         # the same for messages, mail, music and calls
mail_app = ""
music_app = ""
call_app = ""
keep_logs = 14           # days to keep the logs of your requests. 0 keeps them all
max_edge = 1280          # longest side of the screenshot. 1024 is faster, 1600 reads small text better
max_steps = 25
use_accessibility = true # give the model the list of controls macOS reports
ask_in_apps = ["Terminal", "iTerm2", "Ghostty", "Warp", "kitty", "Script Editor", "System Settings"]
blocked_apps = ["Passwords", "Keychain Access", "1Password", "Bitwarden", "KeePassXC", "Dashlane"]
```

- **`words`**: people, films, places or notes that come out as ordinary words. Tillu listens for them, and writes the name
  where it heard something that sounds almost the same: "doom's tray" becomes "Doomsday". A name of less than 8 letters
  has to sound the same, because short ones are too close to other words. Leave ordinary words out of this list.
- **`ask_aloud`**: only questions are spoken, never thoughts, steps or results. After a question it listens for 8 seconds.
  With `listen = false` the microphone stays closed, so you answer with the talk key or type. It is in Tillu's menu too.
- **`note_app`** and the others: "take a note" can mean Notes or Obsidian. Tillu asks the first time and remembers. Name an
  app to use another one for once: "take a note in Notes".
- **`voice`**: macOS has better ones to download in System Settings > Accessibility > Read & Speak > System Voice.
- **`ask_in_apps`**: every action in these waits for your approval. Take "System Settings" out if that gets tiresome.
- **`blocked_apps`**: Tillu never acts in these.
- **`max_edge`**: most of the time that the model needs goes into the screenshot. With `1024` it has about a fifth less to
  read, and got the [same practice tasks](testing.md#where-the-time-goes) right. In real apps with small text it may misread
  more, so try it on your own screen. `uv run tillu doctor` times one step.

*Open at login* in Tillu's menu brings it back after a restart. That adds one file, `local.tillu.login.plist` in
`~/Library/LaunchAgents`, and macOS may announce it as a background item called "open". Tillu starts Ollama by itself when
it isn't running.

## Routines

`~/.config/tillu/routines.toml`. Each step is a request, just as you would say it. You can change the file by hand (*Routines*
\> *Edit…* in Tillu's menu), and need not restart Tillu.

```toml
"deep work" = [
    "close Mail and WhatsApp",
    "open Obsidian",
    "set a timer for 25 minutes",
]
```

- A step can be anything you can ask for, up to 12 of them. Steps that need no screen model, such as opening apps and sites,
  the volume, dark mode, timers and new notes, take one to four seconds each. Others take as long as when you say them.
- A step can be the name of another routine.
- "Tillu, stop" ends all of it, and "Tillu, continue" goes on with the rest.
- The words are saved as they are, on your Mac only. Keep passwords out of them.
- A name must not mean something already, such as "stop", "mute" or the name of an app. Tillu then asks for another one.
- When you change a routine by voice, Tillu writes the file anew, without comments of your own.

## Telugu and Hindi

With `language = "te"` or `language = "hi"`, Tillu also understands short commands in Telugu or Hindi, mixed with English
as people say them. English requests go on working. There is nothing more to download, unless you had `accurate = false`:
then run `uv run tillu setup --no-app` once.

| | Telugu | Hindi |
|---|---|---|
| Open or close an app, open a site | "Tillu, Safari open cheyyi", "Chrome close cheyyi" | "Tillu, Safari kholo", "Chrome band karo" |
| Scroll, go back | "kindiki scroll cheyyi", "venakki vellu" | "neeche scroll karo", "wapas jao" |
| Tabs and windows | "kotta tab open cheyyi", "ee window close cheyyi" | "naya tab kholo", "yeh window band karo" |
| Videos | "video play cheyyi", "full screen lo play cheyyi" | "video chalao", "full screen mein chalao" |
| Volume, dark mode, screenshot | "volume penchu", "dark mode on cheyyi" | "volume badhao", "dark mode on karo" |
| Stop, go on | "aapu", "continue cheyyi" | "ruko", "jaari rakho" |

[languages.py](../src/tillu/languages.py) has the whole list, and you can add your own ways to say them there.

- **Say the rest in English**: searches, text to write, and anything that needs a look at the screen.
- **It doesn't guess.** A sentence that is not close to a command does nothing, and Tillu asks you to say it again. In
  [tests](testing.md#telugu-and-hindi) that happened to about one command in three.
- **It is stricter with English too**, because Telugu heard as English makes no sense: both speech models have to hear the
  same. That turned away about one English request in five. With `language = "en"` nothing changes.

For any other language, such as `"es"`, Tillu uses the multilingual Whisper `small` and passes on what you said as it is.
That is not tested. The name has to be written in Latin letters to be recognised, so it cannot work hands-free for
languages with their own script.

## Another model

```bash
uv run tillu setup --no-app --model hf.co/OWNER/REPO-GGUF:QUANT
```

Any name from Ollama works too. The model has to accept images and give positions on a 0–1000 grid, as Holo 3.1 and Qwen3.5
do. Models that count in pixels will miss. If the 9B feels slow, use the 4B:
`hf.co/mradermacher/Holo-3.1-4B-GGUF:Q4_K_M`.

## Update

*Check for updates…* in Tillu's menu shows what is new, asks, installs it and opens Tillu again. `uv run tillu update` does
the same from Terminal. Tillu never looks by itself: the app goes online only when you click this. It leaves files that you
edited alone, and tells you what to do about them. By hand:

```bash
cd ~/tillu && git pull && uv sync --no-dev && uv run --no-dev tillu setup --no-app
```

Then quit Tillu from the menu bar and open it again. The app itself is not rebuilt, so macOS keeps its permissions.

## When something is wrong

| Problem | Try |
|---|---|
| Anything | `uv run tillu doctor` checks the setup and times one step |
| It doesn't hear its name, or wakes by mistake | `uv run tillu hear` shows what it hears without acting. Then change `sensitivity` |
| It misunderstood or did the wrong thing | *Open logs* in its menu. Each request has a file with what it heard, thought and did |
| It says that macOS throws away its clicks | Turn Tillu off and on again on the page that it names. It opens again by itself |
| It sees nothing | Turn it off and on again under **Screen & System Audio Recording**, then reopen it |
| The page *Accessibility* is empty | From macOS 27.3 on, Tillu belongs under **System & App Protection Override**. Choose only Tillu there. On 27.0 to 27.2 the page is **Device Control and Data Access** |
| It closes no tab in Firefox | Firefox does not tell macOS which tabs are open. Go to the tab first and say "close this tab". It works in Safari, Chrome and Edge |
| It won't click something in the Dock | The model does not see the Dock, because an icon there looks the same whether the app is open or not. Say "dock" or "icon" in your request |
| It says it can't find an app | Say the name that the app has in the Applications folder |
| Control+Space does something else | Set another `hotkey`, or free the shortcut in System Settings > Keyboard |
| Bluetooth headphones sound like a phone call | Leave `microphone` empty, so that it uses the Mac's own |
| VS Code says *Screen Reader Optimized* | Tillu has it list its controls until a minute after a task. `"editor.accessibilitySupport": "off"` in VS Code's settings avoids that |
| Typed words get changed | macOS autocorrect also corrects what Tillu types. Turn it off in the app or in System Settings |

The logs are in `~/Library/Logs/Tillu`. They hold your requests and any text Tillu typed, but no audio and no screenshots.
Each time it opens, Tillu deletes those older than 14 days (`keep_logs`). Delete them sooner whenever you like.

## From Terminal

```bash
uv run tillu do "open the Downloads folder"
```

This uses Terminal's own permissions. Control+C stops it.

## Uninstall

1. Turn off *Open at login* in Tillu's menu if it is on, and quit Tillu there.
2. In System Settings > Privacy & Security, remove Tillu with the minus button from **Screen & System Audio Recording** and
   from the page that lets it click (see the table above for its name). Turn it off under **Microphone**.
3. See which screen model it used, and remove that from Ollama:

   ```bash
   grep '^model' ~/.config/tillu/config.toml
   ollama list
   ollama rm hf.co/mradermacher/Holo-3.1-4B-GGUF:Q4_K_M   # or the name you saw
   ```
4. Remove the speech models. Other programs keep theirs in the same `hub` folder, so delete only these two:

   ```bash
   rm -rf ~/.cache/huggingface/hub/models--Systran--faster-whisper-small.en
   rm -rf ~/.cache/huggingface/hub/models--csukuangfj--sherpa-onnx-nemo-parakeet-tdt-0.6b-ultra-int8
   ```
5. Remove the app, its settings, its logs, the login file and the code:

   ```bash
   rm -rf ~/Applications/Tillu.app ~/.config/tillu ~/Library/Logs/Tillu
   rm -f ~/Library/LaunchAgents/local.tillu.login.plist
   rm -rf ~/tillu
   ```

If you changed `whisper_model`, look for the folder with that name. A program that uses the same models has to download them
again. Ollama, uv and the Python it installed, Homebrew and the Command Line Tools stay, because other programs may need
them.
