"""Short commands in Telugu and Hindi, mixed with English as people say them.

The speech models have never learned these languages. Parakeet writes them down by sound, and the English words in them
as English: "Tillu Safari open chei". So what it wrote is compared by sound with the commands below, and the closest one
goes on in English. Nothing is guessed. What is not alike enough is not understood.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache

from .apps import ALSO
from .spelling import _drop, _letters, _swap, distance
from .spelling import _sound as _spelled
from .web import SITES

# The English on the left has to be something that is done at once and can be undone. {} is an app, or a site to open.
COMMANDS = {
    "te": {
        "open {}": ["{} open cheyyi", "{} teruvu", "{} app open cheyyi", "{} pettu"],
        "close {}": ["{} close cheyyi", "{} museyyi", "{} app close cheyyi"],
        "stop": ["aapu", "aagu", "aapey", "aapeyyi", "stop cheyyi", "vaddu", "vaddu aagu"],
        "continue": ["continue cheyyi", "konasaginchu"],
        "go back": ["venakki vellu", "back vellu"],
        "scroll down": ["kindiki scroll cheyyi", "kindiki vellu", "koncham kindiki vellu", "scroll down cheyyi"],
        "scroll up": ["paiki scroll cheyyi", "paiki vellu", "koncham paiki vellu", "scroll up cheyyi"],
        "open a new tab": ["kotta tab open cheyyi", "kotta tab teruvu", "new tab open cheyyi"],
        "close this tab": ["ee tab museyyi", "ee tab close cheyyi", "tab close cheyyi"],
        "close this window": ["ee window museyyi", "ee window close cheyyi", "window close cheyyi"],
        "refresh": ["page refresh cheyyi", "pageni refresh cheyyi", "refresh cheyyi"],
        "play the video": ["video play cheyyi", "ee video play cheyyi"],
        "pause the video": ["video aapu", "video pause cheyyi", "video stop cheyyi"],
        "play it in full screen": ["deenni full screen lo play cheyyi", "full screen lo play cheyyi"],
        "full screen": ["full screen cheyyi", "full screen lo pettu"],
        "exit full screen": ["full screen nunchi bayataku raa"],
        "turn the volume up": ["volume penchu", "sound penchu"],
        "turn the volume down": ["volume tagginchu", "sound tagginchu"],
        "turn on dark mode": ["dark mode on cheyyi", "dark mode pettu", "dark mode ki marchu"],
        "turn off dark mode": ["dark mode off cheyyi", "light mode on cheyyi", "light mode pettu", "light mode ki marchu"],
        "take a screenshot": ["screenshot teeyi", "screenshot teesuko"],
    },
    "hi": {
        "open {}": ["{} kholo", "{} open karo", "{} app kholo", "{} khol do", "{} lagao"],
        "close {}": ["{} band karo", "{} close karo", "{} app band karo", "{} band kar do"],
        "stop": ["ruko", "ruk jao", "stop karo", "rehne do", "nahin rehne do", "bas karo"],
        "continue": ["jaari rakho", "continue karo"],
        "go back": ["wapas jao", "peeche jao", "back jao"],
        "scroll down": ["neeche scroll karo", "neeche jao", "thoda aur neeche jao", "scroll down karo"],
        "scroll up": ["upar scroll karo", "upar jao", "thoda aur upar jao", "scroll up karo"],
        "open a new tab": ["naya tab kholo", "naya tab open karo", "new tab kholo"],
        "close this tab": ["yeh tab band karo", "is tab ko band karo", "tab close karo"],
        "close this window": ["yeh window band karo", "is window ko band karo", "window close karo"],
        "refresh": ["page refresh karo", "is page ko refresh karo", "refresh karo"],
        "play the video": ["video chalao", "video play karo", "yeh video chalao"],
        "pause the video": ["video roko", "video band karo", "video pause karo"],
        "play it in full screen": ["ise full screen mein chalao", "full screen mein chalao"],
        "full screen": ["full screen karo", "full screen kar do"],
        "exit full screen": ["full screen se bahar aao", "full screen band karo"],
        "turn the volume up": ["volume badhao", "awaaz badhao", "awaaz tez karo"],
        "turn the volume down": ["volume kam karo", "awaaz kam karo", "awaaz dheemi karo"],
        "turn on dark mode": ["dark mode on karo", "dark mode chalu karo", "dark mode lagao"],
        "turn off dark mode": ["dark mode off karo", "dark mode band karo", "light mode on karo", "light mode mein badlo"],
        "take a screenshot": ["screenshot lo", "screenshot le lo"],
    },
}
_BEGINNINGS = set("""actually add again also and answer bring brighten can change check choose clear click close
continue copy could create cut decrease delete dim do drag draw drop edit empty enter exit explain fill find fix get
give go help hide highlight how i in increase insert keep launch leave let list lock look louder lower make mark
maximise maximize minimise minimize mirror move mute never new next no now on open paste pause pick play please point
press previous print put quieter quit raise read redo reduce refresh reload remind remove rename reopen replace reply
resize restore resume save scroll search select send set share show shut skip sort start stop submit summarise
summarize switch take tell that the then these this translate turn type undo unmute unpause use view visit wait watch
what when where which who why write yes you zoom""".split())
ALIKE = 0.7  # from 0 to 1. Lower takes more ordinary talk for commands
SURER = 0.1  # that much more alike to close an app, which is the only one of these you would mind
LONGEST = 50  # letters. No command is as long as that


@lru_cache(4096)
def _sound(text: str) -> str:
    """How it sounds, without spaces, which come and go: "skrolčeji" and "scroll cheyyi" are much alike."""
    for accented, letters in (("č", "ch"), ("ċ", "ch"), ("š", "sh")):
        text = text.lower().replace(accented, letters)
    return _spelled("".join(_letters(text)))


def _alike(said: str, want: str) -> float:
    return 1 - distance(said, want, _swap, _drop) / len(want)


def _within(name: str, said: str) -> bool:
    """Was this name said? A wrong app is worse than none, so a short name has to be nearly right."""
    name = _sound(name)
    return distance(name, said, _swap, _drop, inside=True) <= (0.25 * len(name) if len(name) > 5 else 0.5)


def _after_name(text: str) -> list[str]:
    """What may follow "Tillu" or "Hey Tillu", which come out as "Till you", "Hej telu" and the like."""
    words, names = text.split(), [_sound("tillu"), _sound("hey tillu")]
    return [" ".join(words[k:]) for k in range(1, min(4, len(words)))
            if any(distance(_sound(" ".join(words[:k])), name, _swap, _drop) <= 2 for name in names)]


def in_english(text: str, language: str, apps: Iterable[str] = (), named: bool = True) -> str | None:
    """The command in English, or None when this is not one of them. With `named` it has to follow the wake word."""
    apps = {n.lower(): n for n in apps} | {short: short for short, full in ALSO.items() if full in apps}
    found = [(0.0, "")]
    for rest in _after_name(text) + [text] * (not named):
        said = _sound(rest)
        if len(said) > LONGEST:
            continue
        have = {kind: [names[n] for n in names if _within(n, said)] for kind, names in (
            ("open {}", {n: n for n in SITES} | apps), ("close {}", apps))}
        for english, ways in COMMANDS[language].items():
            found += [(_alike(said, _sound(way.format(name))) - SURER * (english == "close {}"), english.format(name))
                      for name in have.get(english, [""]) for way in ways]
    how, english = max(found)
    return english if how >= ALIKE else None


def is_english(text: str, again: str, language: str) -> bool:
    """English requests begin with a verb or a small word. In Telugu and Hindi the verb comes last.

    `again` is what the other model wrote. Its beginning can still have a piece of the name in it.
    """
    first = re.split(r"[ ,.:'’]", text.lower(), maxsplit=1)[0]
    if first not in _BEGINNINGS and first.removesuffix("d") not in _BEGINNINGS:  # "changed the title" is how it may be heard
        return False
    lasts = [_sound(t.split()[-1]) for t in (text, again)]
    return not any(_alike(last, _sound(way.split()[-1])) >= ALIKE
                   for last in lasts for ways in COMMANDS[language].values() for way in ways)
