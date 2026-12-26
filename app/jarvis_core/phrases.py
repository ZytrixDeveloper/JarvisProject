"""Ready-made answers for everyday actions, in the languages they were written for.

A small AI model makes grammar mistakes outside English and likes to add empty phrases. For "opened", "now playing"
and the like nothing has to be made up, so these are always correct, and he answers sooner.
Everything else, and every other language, is answered by the AI.
"""
import random
import re

# What a tool reports -> the phrase for it. {0}, {1} = the parts in brackets.
_RESULTS = (
    ("open_app", r"(?:Opened|Started) (.+)\.$", "opened"),
    ("open_app", r"(.+) was already open", "front"),
    ("play_spotify", r"Now playing in Spotify: '(.+)' by (.+?)(?: \(from: .+\))?\.$", "playing"),
    ("play_spotify", r"Spotify is already playing '(.+)' by (.+)\.$", "already"),
    ("play_spotify", r"Spotify is loading '(.+)', it starts", "loading"),
    ("play_spotify", r"Spotify is playing an advertisement", "ad"),
    ("play_youtube", r"Playing '", "youtube"),
    ("media_control", r"Now playing: '(.+)' by (.+)\.$", "playing"),
    ("media_control", r"Paused\.", "paused"),
    ("media_control", r"Stopped\.", "paused"),
    ("media_control", r"Spotify is playing an advertisement", "noskip"),
    ("share_screen", r"I can now see", "sharing"),
    ("share_screen", r"Stopped looking", "unshared"),
    ("", r"Error: Windows or the antivirus program refused", "refused"),
)

_PHRASES = {
    "en": {
        "opened": ("{0} is open, {sir}.", "Opening {0}, {sir}.", "Right away. {0} is open."),
        "front": ("{0} was already open, {sir}. It's in front of you now.",),
        "playing": ("Now playing '{0}' by {1}.", "Here's '{0}' by {1}, {sir}."),
        "already": ("It's already playing, {sir}: '{0}' by {1}.",),
        "loading": ("Loading '{0}' in Spotify, {sir}. It starts in a moment.",),
        "ad": ("Spotify is playing an advert first, {sir}. Your music comes right after it.",),
        "youtube": ("It's playing on YouTube, {sir}.", "Playing it on YouTube now."),
        "paused": ("Paused, {sir}.", "The music is paused."),
        "noskip": ("That's an advert, {sir}, it can't be skipped. The music continues in a moment.",),
        "sharing": ("I can see your screen now, {sir}. Just ask.", "Your screen is on my display, {sir}."),
        "unshared": ("I've stopped looking at your screen, {sir}.",),
        "refused": ("Windows or your antivirus won't let me do that, {sir}. Please allow Jarvis in the antivirus, or do it by hand.",),
    },
    "sk": {
        "opened": ("Hneď to bude. Otváram {0}.", "Otváram {0}, {sir}."),
        "front": ("{0} už beží, {sir}. Dal som ho dopredu.",),
        "playing": ("Teraz hrá '{0}', {1}.", "Púšťam '{0}', {1}."),
        "already": ("Hudba už hrá, {sir}: '{0}', {1}.",),
        "loading": ("Spotify načítava '{0}', {sir}. O chvíľu to začne hrať.",),
        "ad": ("Spotify najprv prehráva reklamu, {sir}. Hudba začne hneď po nej.",),
        "youtube": ("Už to hrá na YouTube, {sir}.", "Púšťam to na YouTube."),
        "paused": ("Hudba je pozastavená, {sir}.", "Pozastavil som to."),
        "noskip": ("To je reklama, {sir}, tá sa preskočiť nedá. Hudba bude o chvíľu pokračovať.",),
        "sharing": ("Už vidím vašu obrazovku, {sir}. Pýtajte sa.", "Vašu obrazovku mám pred sebou, {sir}."),
        "unshared": ("Na vašu obrazovku sa už nepozerám, {sir}.",),
        "refused": ("Windows alebo antivírus mi to nedovolil, {sir}. Povoľte Jarvisa v antivíruse, alebo to urobte ručne.",),
    },
    "cs": {
        "opened": ("Hned to bude. Otevírám {0}.", "Otevírám {0}, {sir}."),
        "front": ("{0} už běží, {sir}. Dal jsem ho dopředu.",),
        "playing": ("Teď hraje '{0}', {1}.", "Pouštím '{0}', {1}."),
        "already": ("Hudba už hraje, {sir}: '{0}', {1}.",),
        "loading": ("Spotify načítá '{0}', {sir}. Za chvíli to začne hrát.",),
        "ad": ("Spotify nejdřív přehrává reklamu, {sir}. Hudba začne hned po ní.",),
        "youtube": ("Už to hraje na YouTube, {sir}.", "Pouštím to na YouTube."),
        "paused": ("Hudba je pozastavená, {sir}.", "Pozastavil jsem to."),
        "noskip": ("To je reklama, {sir}, tu přeskočit nejde. Hudba bude za chvíli pokračovat.",),
        "sharing": ("Už vidím vaši obrazovku, {sir}. Ptejte se.", "Vaši obrazovku mám před sebou, {sir}."),
        "unshared": ("Na vaši obrazovku se už nedívám, {sir}.",),
        "refused": ("Windows nebo antivirus mi to nedovolil, {sir}. Povolte Jarvise v antiviru, nebo to udělejte ručně.",),
    },
}
SIR = {"sk": "pane", "cs": "pane"}  # languages whose word for "sir" is certain


def address(lang: str, chosen: str) -> str:
    """How the user is addressed in a language. A name or nickname they chose stays the same everywhere."""
    return SIR.get(lang, chosen) if chosen.lower() == "sir" else chosen


def ready_answer(tool: str, result: str, lang: str, chosen: str) -> str:
    """The finished answer after one tool, or "" if the AI should answer."""
    phrases = _PHRASES.get(lang)
    for name, pattern, key in _RESULTS if phrases else ():
        hit = re.match(pattern, result) if name in ("", tool) else None
        if hit:
            text = random.choice(phrases[key])
            for i, part in enumerate(hit.groups()):
                text = text.replace(f"{{{i}}}", part)
            sir = address(lang, chosen).strip()
            return text.replace("{sir}", sir) if sir else re.sub(r", \{sir\}", "", text)
    return ""
