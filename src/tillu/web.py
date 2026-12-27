"""Sites, and searches on them, that need no look at the screen: "open YouTube and search for cats"."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from . import video

# name said: (front page, results page)
SITES = {
    "youtube": ("https://www.youtube.com", "https://www.youtube.com/results?search_query={}"),
    "google": ("https://www.google.com", "https://www.google.com/search?q={}"),
    "google maps": ("https://www.google.com/maps", "https://www.google.com/maps/search/{}"),
    "google images": ("https://www.google.com/imghp", "https://www.google.com/search?udm=2&q={}"),
    "wikipedia": ("https://en.wikipedia.org", "https://en.wikipedia.org/w/index.php?search={}"),
    "github": ("https://github.com", "https://github.com/search?q={}"),
    "reddit": ("https://www.reddit.com", "https://www.reddit.com/search/?q={}"),
    "stack overflow": ("https://stackoverflow.com", "https://stackoverflow.com/search?q={}"),
    "netflix": ("https://www.netflix.com", "https://www.netflix.com/search?q={}"),
    "amazon": ("https://www.amazon.com", "https://www.amazon.com/s?k={}"),
    "duckduckgo": ("https://duckduckgo.com", "https://duckduckgo.com/?q={}"),
    "hugging face": ("https://huggingface.co", "https://huggingface.co/search/full-text?q={}"),
    "gmail": ("https://mail.google.com", "https://mail.google.com/mail/u/0/#search/{}"),
    "chatgpt": ("https://chatgpt.com", ""),
    "facebook": ("https://www.facebook.com", ""),
    "instagram": ("https://www.instagram.com", ""),
    "linkedin": ("https://www.linkedin.com", ""),
}
BROWSERS = ("safari", "google chrome", "chrome", "firefox", "microsoft edge", "edge", "arc", "brave browser", "brave",
            "opera", "vivaldi")


def _any(names) -> str:
    return "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))


_AND = r"[ ,]*(?:and then|and|then)?[ ,]*"
_THEN = re.compile(rf"(?:(?:open|launch|start|use) (?P<b1>{_any(BROWSERS)}){_AND})?(?:open|launch|go to|visit) "
                   rf"(?P<s1>{_any(SITES)})(?: website| site)?(?:,| and then| and| then)+ (?P<rest>.+)")


@dataclass
class Visit:
    site: str
    url: str
    browser: str = ""  # "" for the usual one
    query: str = ""
    rest: str = ""  # what is left for the model to do there
    plays: bool = False  # and that is to play a video, nothing else

    @property
    def name(self) -> str:
        return {"youtube": "YouTube", "github": "GitHub", "chatgpt": "ChatGPT", "linkedin": "LinkedIn"}.get(
            self.site, self.site.title())

    @property
    def doing(self) -> str:
        return f"Searching {self.name} for “{self.query}”" if self.query else f"Opening {self.name}"

    @property
    def said(self) -> str:
        return f"Searched {self.name} for “{self.query}”." if self.query else f"Opened {self.name}."


# "in full screen" where it ends a request, or stands before the site or the browser that ends it.
_FULL = re.compile(rf",?(?: and| then)*(?: (?:make|put|show|get) it| go)?(?: (?:in|on|to|into)(?: the| a)?)? full[ -]?screen"
                   rf"(?: mode)?(?=(?: (?:in|on|at|using|with) (?:the )?(?:{_any([*SITES, *BROWSERS])}))*$)")
# Not a title to search for. "The" and "a" may start one: "The Office", "A Quiet Place".
_UNNAMED = re.compile(r"(?:the (?:first|last|next|top)|any|my|something)\b|(?:it|this|that|one)$")
_REQUEST = re.compile(
    rf"(?:(?:open|launch|start|go to|use|in|on)(?: up)? (?P<b1>{_any(BROWSERS)})(?: browser| app)?{_AND})?"
    rf"(?:(?:open|launch|go to|visit|load|on|in)(?: up)? (?:the )?(?P<s1>{_any(SITES)})(?: website| site| app)?(?:\.com)?"
    rf"(?: (?:in|on|using|with) (?P<b2>{_any(BROWSERS)}))?{_AND})?"
    rf"(?:(?P<verb>search|look up|look|find|play|watch|google|youtube)(?: up)?"
    rf"(?: (?:(?:on|in) )?(?P<s2>{_any(SITES)})(?= for |$))?"
    rf"(?: for)? ?(?P<q>.+?)(?: (?:on|in|at|using) (?:the )?(?P<s3>{_any(SITES)}))?"
    rf"(?: (?:in|on|using|with) (?P<b3>{_any(BROWSERS)}))?)?"
    r"(?P<rest>(?: and then | and | then |, ?(?:and |then )?)(?:play|open|click|watch|start|show|read|choose|pick)"
    r" (?:the|a|an|any|it|that|on)\b.*)?")


def visit(request: str) -> Visit | None:
    """Where a request leads when it names a site or a browser to search with. None when the screen is needed for it."""
    t, full = re.sub(r"\byou tube\b", "youtube", request), ""
    plain, found = _FULL.subn("", t)
    m = _REQUEST.fullmatch(plain) if found and video.wanted(t).get(video.FULL) else None
    if m and m["verb"] in {"play", "watch"} and not m["rest"]:
        full = ", in full screen"  # a wish for the player, not a part of the title
    else:
        m = _REQUEST.fullmatch(t)
    if m is None:  # "open youtube and turn on dark mode": open it, then the model continues
        m = _THEN.fullmatch(t)
        return m and Visit(m["s1"], SITES[m["s1"]][0], m["b1"] or "", rest=m["rest"])
    verb, query = m["verb"], (m["q"] or "").strip(" ,.")
    site = m["s1"] or m["s2"] or m["s3"] or (verb if verb in SITES else None)
    browser = m["b1"] or m["b2"] or m["b3"] or ""
    if site and verb in {"play", "watch", "find"} and _UNNAMED.match(query):
        plays = verb in {"play", "watch"} and not m["rest"]
        return Visit(site, SITES[site][0], browser, rest=f"{verb} {query}{m['rest'] or ''}{full}", plays=plays)
    if site is None:
        # "open safari and search for cats" is a web search. "search for cats" alone may mean the app in front.
        if not (browser and query and verb in {"search", "look up", "find"}):
            return None
        site = "google"
    front, results = SITES[site]
    if not query:
        return None if m["rest"] and not m["s1"] else Visit(site, front, browser, rest=_said(m["rest"]))
    if not results:
        return Visit(site, front, browser, rest=request)
    rest = _said(m["rest"])
    if plays := verb in {"play", "watch"} and not rest:
        rest = f"{verb} the video that fits “{query}” best{full}"
    return Visit(site, results.format(quote_plus(query)), browser, query, rest, plays)


def _said(rest: str | None) -> str:
    return re.sub(rf"^{_AND}", "", rest or "").strip()
