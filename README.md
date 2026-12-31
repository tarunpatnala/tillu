# Tillu

**Say "Tillu, open Safari" and your Mac does it.** Tillu is a voice assistant that sees your screen, clicks and types for
you. It runs entirely on your own Mac with open models: no account, no API key, no cloud, no cost per request.

| Say this | What happens |
|---|---|
| "Tillu, open Safari and search YouTube for lofi beats" | Opens YouTube's results in Safari |
| "Tillu, play it in full screen" | Presses play and full screen in the video on the page |
| "Tillu, close Chrome" | Quits it politely, so it can still ask about unsaved work |
| "Tillu, close the YouTube tab" | Closes that tab and no other. When two fit, it asks which one |
| "Tillu, empty the bin" | Asks once, because it is for good, and empties it |
| "Tillu, create a sticky note saying buy milk" | Makes it in seconds. Also notes, reminders, calendar events and folders |
| "Tillu, change the title to Today in Obsidian" | Goes to Obsidian and renames the note |
| "Tillu, type see you at five" | Types it where the cursor is |
| "Tillu, add buy milk to this note" | Types it on a new line at the end |
| "Tillu, turn the volume down" | Does it at once. Also mute, next song, brightness, dark mode, screenshot, lock, timers |
| "Tillu, when I say morning, open Chrome, Obsidian and Gmail" | Saves a routine. "Tillu, morning" then opens all three |
| "Tillu, set a timer for 5 minutes", then "Tillu, make it 10" | Goes on from what you said before, so you need not repeat it |
| "Tillu, where do I change the battery settings?" | Points at the place and explains. Questions never click |
| "Tillu, stop" | Stops whatever it is doing |

## What you need

| | Minimum |
|---|---|
| Mac | Apple silicon, M1 or later |
| macOS | 14 Sonoma or later |
| Memory | 16 GB. With 24 GB or more it picks a larger model |
| Free disk space | 11 GB |

## Install

```bash
git clone https://github.com/tarunpatnala/tillu ~/tillu && cd ~/tillu && bash install.sh
```

The installer asks before it adds anything, downloads the models and builds the app. Then:

1. Allow the microphone when macOS asks.
2. In System Settings > Privacy & Security, turn on Tillu on two pages:
   - **Screen & System Audio Recording**
   - The page that lets it click and type. Its name depends on your macOS:
     **System & App Protection Override** from 27.3 on (only Tillu, not "Bypass System Protections"),
     **Device Control and Data Access** on 27.0 to 27.2, and **Accessibility** before that.
3. Tillu opens again by itself once both are on. If it does not, quit it from the menu bar and open it.

Keep the folder out of Desktop, Documents and Downloads, because macOS guards those. Stuck? See
[settings and troubleshooting](docs/settings.md). It also says how to [uninstall](docs/settings.md#uninstall) Tillu.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.svg">
  <img src="docs/images/how-it-works-light.svg" alt="You speak. A wake word detector and speech to text hear the request. Plain code or a vision model decides what to do. A safety check passes each action before the mouse, keyboard or an app carries it out.">
</picture>

All of it runs on your Mac. Simple commands skip the vision model, so they take a second or two. Anything that needs the
screen goes round a loop: take a screenshot, pick one action, check that it is safe, do it, and look again.

## Use

| | |
|---|---|
| Say **"Tillu"** and what you want | It starts when you stop talking |
| Hold **Control+Space** and speak | The same without the name, for noisy rooms |
| Tap **Control+Space** | Opens a box to type in |
| Say **"Tillu"** while it works | It stops and listens. Say what to change and it carries on from there |
| When it asks you something, just answer | It says its question aloud and listens, without its name. You can also type |
| **Escape**, or grab the mouse | Stops it. "Tillu, continue" resumes |

Tillu works in silence and talks only when it needs you: something is missing ("Set a timer": "For how long?"), several
things fit ("I see 3 called Reply. Which one?"), it may have misheard you, or it is stuck. "Never mind" ends it.

### Routines

A routine is several requests under one name. Make one in either of two ways:

- Say what it does: "Tillu, when I say **deep work**, close Mail and WhatsApp, open Obsidian and set a timer for 25 minutes".
- Do the steps first, one by one, and then say "Tillu, save this as **deep work**". If it isn't clear which ones you mean, it
  asks.

Run it with "Tillu, deep work". Tillu goes through the steps in order. If one fails, it still does the others that don't
depend on it, and tells you which one failed. Risky steps still wait for your click.

To change one, say "add Slack to my deep work routine", "remove the timer from my deep work routine", "rename …" or "delete …".
"What routines do I have?" lists them. They are also in Tillu's menu, where *Edit…* opens
[the file](docs/settings.md#routines) that holds them.

### Follow-ups

For five minutes, Tillu remembers your last request, so you can go on from it:

| After | Say | Tillu does |
|---|---|---|
| "Open Chrome" | "No, I meant Safari", "and Notes", "now close it" | Opens Safari, opens Notes, closes Chrome |
| "Set a timer for 5 minutes" | "Make it 10", "cancel it" | Sets it to 10 minutes, cancels it |
| "Remind me to call mom tomorrow at 6 pm" | "No, at 7", "and buy milk" | Makes one for 7, makes another one |
| "Search YouTube for lofi beats" | "No, jazz", "in Chrome", "the second one" | Searches again, there, opens the second result |
| Anything | "Again", "no", "what did you just do?" | Does it again, asks what you meant, tells you |

It shows the full request as it understood it, such as “set a timer for 10 minutes”. A request that is complete by itself is
never changed.

### Good to know

Name the app when it is not the one in front ("… in Obsidian"), and the site when you search ("search YouTube for …").

## Safety and privacy

- **Risky actions wait for your click:** sending (web chats and mail too), deleting, paying, installing, signing
  out, permission windows, and more. Your voice cannot approve them, because a video playing aloud could say "do it".
- **It never types in password fields** and never acts in password managers.
- **These checks are code, not instructions to the model,** so text on a web page cannot talk its way past them.
- **Nothing leaves your Mac.** Tillu refuses any model that is not running on it. Audio and screenshots are never saved.
- **The orange microphone dot of macOS stays on,** because it is listening for its name. Turn that off in Tillu's menu and it
  listens only while you hold the key.

## Models

| Job | Model | Size |
|---|---|---|
| See the screen and decide | [Holo 3.1](https://huggingface.co/Hcompany) 4B, or 9B with 24 GB of memory or more | 3.4 or 6.3 GB |
| Confirm the name | [Whisper](https://github.com/openai/whisper) small.en | 0.5 GB |
| Write down the request | [Parakeet](https://huggingface.co/moondream/parakeet-ultra) 0.6B | 0.7 GB |
| Hear the name | A detector trained for this project | 0.1 MB, on a 2.4 MB speech model |

A task that needs the screen uses about 1,700 tokens a step, all of them on your Mac. Changing a note's title took about
5,000. Simple commands use none. You can [use another vision model](docs/settings.md#another-model) from Ollama or Hugging
Face.

## Limits

- It is a small model. Short tasks in ordinary windows work well, and long ones can lose it.
- It can say "done" when it isn't, so look before you rely on it.
- It takes one screenshot per step, so it cannot follow things that move.
- Say requests in English. Only [short commands](docs/settings.md#telugu-and-hindi) also work in Telugu and Hindi, and not
  as reliably.
- Unusual names can come out wrong: list the ones you use in [`words`](docs/settings.md#settings), or tap Control+Space
  and type them.

[How it was tested](docs/testing.md), with the numbers.

## On your iPhone

There is a [Tillu for iPhone](iphone/README.md) too: timers, alarms, reminders, calendar, calls, messages, directions and searches in
other apps, all by voice and without a cloud. Apple does not let an iPhone app tap around in other apps, so it does less than
this one.

## Development

```bash
uv run pytest -q
uv run ruff check .
```

`src/tillu/agent.py` is the loop, `safety.py` the checks, `wake.py` and `voice.py` the hearing, and `mac/` everything that
touches macOS. [docs/testing.md](docs/testing.md) covers the tests that use a real model and a real Mac.

## About

The name comes from the Telugu film *DJ Tillu*.

Designed, directed and tested by [Tarun Patnala](https://tarunpatnala.github.io/). Claude wrote the code.

**Built on:** [Ollama](https://ollama.com), Holo 3.1 by H Company, Whisper by OpenAI through
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), Parakeet by NVIDIA as tuned by Moondream, through
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), Google's [speech embedding](https://arxiv.org/abs/2002.01322) as
converted by [openWakeWord](https://github.com/dscripka/openWakeWord), and
[PyObjC](https://github.com/ronaldoussoren/pyobjc). [Freefall](https://github.com/walidboulanouar/freefall) showed which
macOS details matter.

**License:** [MIT](LICENSE) for the code. The bundled detector has [its own terms](src/tillu/ears/README.md).
