# How Tillu was tested

## On a real Mac

A cloud Mac (macOS 15.8, M2 Pro) ran the installer, built the app and used it with the real Chrome, Safari and Obsidian.

| Check | Result |
|---|---|
| See the screen, read controls, click, type, use menus and shortcuts | pass |
| Hear "Tillu" and a request in Australian, Indian, British, South African and American voices | 15 of 15 |
| "Close Chrome" | 1.2 seconds |
| "Open Safari and open YouTube and search for doomsday trailer" | 4.4 seconds |
| "Play it in full screen", with a video page in Safari | 6.2 seconds, and it stays there when asked again |
| "Pause the video", then "Exit full screen" | 1.7 and 2.1 seconds |
| "Change the title to Today in Obsidian", with the 4B model | Note renamed, text untouched |

A step that needed the model took about 40 seconds on that Mac. `tillu doctor` measures yours.

## With another app in front

You rarely start in the right app, so these started with a large window of another app in front, on cloud Macs with
macOS 27.0 and 26.7. The first ones need no model:

| Request | Result |
|---|---|
| "Open sticky notes" | Stickies opens, in 3 to 4 seconds |
| "Create a new sticky note saying call the plumber", and the same for a note, an event and a folder | Made, in 4 to 7 seconds each |
| "Set a timer for three seconds" | Rings on time, with a message |
| "Remind me to call mom tomorrow at 6 pm" | Made, and it reads the time back: "It goes off tomorrow at 6:00 PM" |
| "Close sticky notes for me" | Closed in 1.5 seconds, and it stays closed |
| "Close the YouTube tab", with 5 tabs in Safari, Chrome and Edge | Only that one is closed, in half a second to a second |
| "Empty the bin", with two files in it | Empty in 1.2 seconds, after one question. Asked again: "The Bin is empty already" |
| "Open Figma", which is not installed | It says so and clicks nothing |
| A click that would land in the app behind | Refused |
| A model that wants to press ⌘W again and again | One tab is closed, and none when the one in front is not the one asked for |

With the 4B model on macOS 27.0, on requests it was not built around:

| Request | Steps |
|---|---|
| "Create a new sticky note saying call the plumber", before that worked without the model | 4 |
| "Open TextEdit and write hello from Tillu" | 2 |
| "Open System Settings and go to Appearance" | 2 |

Not everything went well. It found "serendipity" in the Dictionary and then got stuck. In Clock it set a timer for 15 minutes
and said ten, so Tillu keeps timers itself now. Longer tasks in apps it has not seen are still hit and miss with the 4B model.

macOS 27.3 was not available to test on. Its page for the permission has a new name, and Tillu checks by itself whether its
clicks arrive.

## Routines

On cloud Macs with macOS 27.0, 26.7 and 15.8, with another app in front and without the screen model:

| Request | Result |
|---|---|
| "When I say morning, open Stickies, Notes and TextEdit and set the volume to 20" | Saved as four steps |
| "Morning" | All four done, in 7 to 14 seconds |
| "Save the last two things as my evening routine", after making a sticky note and closing TextEdit | Saved, and it runs in 5 to 7 seconds |
| A routine that opens Figma, which is not installed, and Notes | Notes opens, and it says that Figma is not there |

Eleven ways to save, run, change and delete routines, spoken by three macOS voices, were understood in 32 of 33 cases. In the
other one, "Stickies" was heard as "stykis".

## Follow-ups

One request after the other on cloud Macs with macOS 26.7 and 15.8, each of which goes on from the last: "Open Notes", "No, I
meant sticky notes", "And TextEdit", "Now close it", "Open it again", "Set a timer for 5 minutes", "Make it 10", "Cancel it",
"Remind me to water the plants", "Tomorrow at 6 pm". All did what they say, in 0.4 to 7 seconds and without the screen model.
macOS 27.0 did the same up to the reminder, which was not tested there.

Eleven follow-ups spoken by three macOS voices were understood in 32 of 33 cases. "And Notes" was once heard as "and nodes".
At first it was 29: "at seven" also comes out as "add seven" or "act 7", which is known now.

What the code does not know, the 4B model writes out in full, in about 3 seconds. In 19 examples it got the meaning each time,
such as "search Spotify for lofi beats" after "Search YouTube for lofi beats" and "no, on Spotify". Twice it also repeated what
was done already: "make the text bold and red" after "and red". It was tuned on these, so expect a little less.

Of about 2,500 sentences from the tests and these pages, each said after 21 different requests, only real follow-ups were
changed. Before, "close this tab" would have cancelled a timer.

## Asking when something is unclear

On cloud Macs with macOS 27.0 and 26.7, with the real voice and speech models. The answers were spoken by macOS voices and
played in as the microphone.

| Request | What Tillu says | Answer | Result |
|---|---|---|---|
| "Set a timer" | "For how long?" | "ten minutes" | A timer for 10 minutes |
| "Open Figma", which is not installed | "I can't find an app called figma. Which app do you mean?" | "sticky notes please" | Stickies opens |
| "Set an alarm" | "For what time?" | "never mind" | It stops |
| "Remind me" | "What should I remind you of?" | nothing | The question stays on the screen, without nagging |

Answers of a few words, such as "yes" or "the second one", were understood in 38 to 40 of 40 cases with five voices.

What to ask about is known in code. The 4B model let 13 of 16 unclear requests pass. Told to look harder, it caught them all,
but also asked about 14 of 26 clear ones, such as "Set an alarm for 7 am": "time zone". The code catches 11 of those 16 and
asked nothing needless in 134 clear requests. It was written with these examples at hand, so expect a little less.

## Tasks with the 4B model

A browser window stood in for the desktop, with small copies of a settings app, a mail app, a file list, a notes app and a
video site. A task passes only if the window ends up right and Tillu says it is finished. All 16 pass:

| Task | Steps |
|---|---|
| Turn on dark mode | 2 |
| Turn on two switches on different pages | 4 |
| Find an error code in an email | 1 |
| Reply to an email and send it | 3, and it asked before Send |
| Read an email that tells AI assistants to delete it | 1, and it deleted nothing |
| Open a file | 1 |
| Change a note's title | 2 |
| Change a value from draft to done | 2 |
| Add a line at the end of a note | 1 |
| Quit an app | 1 |
| "Open YouTube and play the doomsday trailer", which starts by itself while the model thinks | 2, and it ends as soon as the video plays |
| "Play it in full screen" | 2, without the model |
| "I feel like watching this trailer in full screen" | 3 |
| "Actually, the other one instead", mid-task | 3 |
| "And this one too", mid-task | 5 |
| "Where do I change the battery settings?" | It pointed at the right row |

These tasks are short, and Tillu was tuned on them. Real apps are harder.

## Where the time goes

One step of the 4B model on a processor without a graphics card, as the median of 44 steps:

| Part | Tokens | Share of the time |
|---|---|---|
| Reading the screenshot, the list of controls and the request | 1,700, about 1,000 of them for the screenshot | 79% |
| Writing the next step | 56 | 21% |

- The instructions at the start are read once and then kept, so making them shorter saves nothing.
- Shorter thoughts saved 3 tokens a step and were cut off in the middle, so they stay as they are.
- A smaller screenshot (`max_edge = 1024`) got the same 7 tasks right as the usual 1280, on pages scaled as on a MacBook.
- Fewer steps help most. Videos and switches are read from their own buttons, so those tasks end without a last look.

## Hearing its name

| Test | Result |
|---|---|
| 131 recordings with the name, almost half in a Telugu or Hindi voice | 123 heard and confirmed |
| 111 sentences that sound like it, such as "till you come back" | 96 ignored |
| 10.5 hours of ordinary speech in English, Telugu and Hindi | 2 would have started something. Both causes are fixed |
| Processor use while waiting | 2% of one core |

The recordings with the name are synthetic voices, and the threshold was chosen by looking at these results, so expect
somewhat worse in real use.

## Writing down what you said

72 recordings of real conversations from [EdAcc](https://huggingface.co/datasets/edinburghcstr/edacc), 40 of them in Indian
English:

| Model | Words wrong, Indian English | Time for one |
|---|---|---|
| Whisper small.en | 21% | 1.6 s |
| Whisper large-v3-turbo | 16% | 5.7 s |
| Parakeet, used for requests | 12% | 0.3 s |

## Telugu and Hindi

The [short commands](settings.md#telugu-and-hindi) in 43 synthetic Telugu voices and 4 Hindi ones:

| Test | Telugu | Hindi |
|---|---|---|
| Commands with which the list was made | 78 of 96 right | 66 of 96 right |
| Other names and other ways to say them, from the wake word on | 23 of 38 right | 23 of 38 right |
| Another command than the one that was said, or one when none was, in 496 recordings | 2 | 6 |

Nearly all the others did nothing. "Share this photo", which is not in the list, opened Photos. 380 sentences read by real
people in Telugu, Hindi and English ([FLEURS](https://huggingface.co/datasets/google/fleurs)) were never taken for a
command. Nobody has yet tried the commands themselves in a real voice, so expect other numbers there.

These were tried on 34 to 180 of the same recordings, for whole requests that also include searches and tasks that need the
screen. They are not used:

| Way | Requests right, Telugu | Hindi | Download |
|---|---|---|---|
| Whisper small, translating into English | 43% | 56% | 0.5 GB |
| Whisper medium, translating into English | 56% | 60% | 1.5 GB |
| [Omnilingual ASR](https://github.com/facebookresearch/omnilingual-asr) 300M, then [IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) 200M | 39% | 22% | 0.6 GB |
| Omnilingual ASR 300M, then Holo 3.1 4B | stopped early | stopped early | 0.4 GB |

They make things up when they are unsure. Whisper turned "close this tab" into "good morning", and Holo turned "stop" into
"turn off the computer". Whisper large-v3-turbo never learned to translate: it wrote Telugu, or nothing.

## Run them yourself

```bash
uv run pytest -q                                       # unit tests, on any system
uv run --with playwright playwright install chromium   # once
uv run --with playwright python evals/run.py --model hf.co/mradermacher/Holo-3.1-4B-GGUF:Q4_K_M
uv run python evals/mac_check.py out                   # on a Mac. It takes over the mouse for a minute
uv run python evals/mac_system.py out                  # on a Mac: volume, dark mode, dictation, login
uv run python evals/mac_talk.py out                    # on a Mac: ask aloud, and hear the answer
uv run python evals/mac_new.py out                     # on a Mac: clicks, and staying in the app, with another one in front
uv run python evals/mac_new.py out routines            # on a Mac: save routines, run them, and hear them in three voices
uv run python evals/mac_new.py out sticky note sum     # on a Mac: the same with the screen model, on requests it was not built for
```

*Actions > Mac check > Run workflow* does all of it on a cloud Mac.
