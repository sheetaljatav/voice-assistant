"""
Voice assistant for Windows.

Answers come only from real sources (Wikipedia, a dictionary API, your PC's
clock, plain arithmetic). If no source has an answer, it says so and opens a
web search instead of making something up.

Run:   python assistant.py          (voice mode, uses the microphone)
       python assistant.py --text   (type commands instead of speaking)
"""

import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import browser

USER_AGENT = "PersonalVoiceAssistant/1.0"
NOTES_FILE = Path.home() / "Documents" / "assistant_notes.txt"

# ---- settings you can change ----
BROWSER = "chrome"    # chrome, edge, firefox or brave: used when no browser is open yet
WAKE_WORD = True      # True: only respond after "hey assistant". False: respond to everything
SPEECH = "auto"       # auto: Google online, offline model when there's no internet
                      # online: Google only    offline: offline model only (needs a model folder)
PAUSE_SECONDS = 2.0   # how long you can pause mid-sentence before it stops listening
FOOD_SITES = ["https://www.doordash.com", "https://www.ubereats.com"]
SHOP_SEARCH = "https://www.amazon.com/s?k="   # shopping search, item name is added at the end
# (India example: FOOD_SITES = ["https://www.swiggy.com", "https://www.zomato.com"],
#                 SHOP_SEARCH = "https://www.amazon.in/s?k=")

# ---------------------------------------------------------------- speaking

try:
    import pyttsx3
    _engine = pyttsx3.init()
    _engine.setProperty("rate", 175)
except Exception:  # TTS unavailable: fall back to printing only
    _engine = None


def say(text: str) -> None:
    print(f"Assistant: {text}")
    if _engine:
        _engine.say(text)
        _engine.runAndWait()


# --------------------------------------------------------------- listening

# Offline speech uses a Vosk model folder next to this file: "model", or any
# folder whose name starts with "vosk-model". Run download_model.py to get one.
HERE = Path(__file__).resolve().parent
_vosk_model = None          # loaded on first use
OFFLINE_FOR_SECONDS = 60    # after a failed online attempt, stay offline this long
_online_failed_at = 0.0


def offline_model_dir():
    for d in [HERE / "model", *sorted(HERE.glob("vosk-model*"))]:
        if d.is_dir() and ((d / "am").exists() or (d / "conf").exists()):
            return d
    return None


def offline_model():
    """The loaded Vosk model, or None if no model folder is present."""
    global _vosk_model
    if _vosk_model is None:
        d = offline_model_dir()
        if d is None:
            return None
        import vosk
        vosk.SetLogLevel(-1)
        print(f"   (loading offline speech model from {d.name}...)")
        _vosk_model = vosk.Model(str(d))
    return _vosk_model


def recognize_offline(audio) -> str:
    import vosk
    rec = vosk.KaldiRecognizer(offline_model(), 16000)
    rec.AcceptWaveform(audio.get_raw_data(convert_rate=16000, convert_width=2))
    return json.loads(rec.FinalResult()).get("text", "")


def recognize(recognizer, audio) -> str:
    """Turn recorded audio into text: Google online, or the offline model."""
    import speech_recognition as sr
    global _online_failed_at
    have_offline = offline_model_dir() is not None
    if SPEECH == "offline" and not have_offline:
        say("Offline speech is turned on, but there is no model folder. "
            "Run download_model.py first.")
        return ""
    recently_failed = time.time() - _online_failed_at < OFFLINE_FOR_SECONDS
    if SPEECH == "online" or (SPEECH == "auto" and not (have_offline and recently_failed)):
        try:
            return recognizer.recognize_google(audio)
        except sr.UnknownValueError:
            return ""
        except (sr.RequestError, OSError):  # OSError covers network timeouts
            _online_failed_at = time.time()
            if SPEECH == "online" or not have_offline:
                say("Speech service is not reachable. Check your internet connection."
                    + ("" if SPEECH == "online" else
                       " To work without internet, run download_model.py once."))
                return ""
            print("   (no internet, using offline speech recognition)")
    return recognize_offline(audio)


def listen_voice(recognizer, mic, label="Listening...") -> str:
    import speech_recognition as sr
    print(f"\n{label}")
    with mic as source:
        try:
            # waits up to 15s for you to start, allows up to 30s of talking
            audio = recognizer.listen(source, timeout=15, phrase_time_limit=30)
        except sr.WaitTimeoutError:
            return ""
    text = recognize(recognizer, audio)
    if text:
        print(f"You: {text}")
    return text.lower()


# ------------------------------------------------------------ web sources

def http_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wikipedia_summary(topic: str):
    """Return (title, first sentences) from Wikipedia, or None."""
    # 1) the article with exactly this name (Wikipedia follows redirects, e.g. tv -> television)
    try:
        data = http_json("https://en.wikipedia.org/api/rest_v1/page/summary/"
                         + urllib.parse.quote(topic.strip().capitalize().replace(" ", "_")))
        extract = data.get("extract", "").strip()
        if extract and data.get("type") == "standard":
            sentences = re.split(r"(?<=[.!?])\s+", extract)
            return data.get("title", topic), " ".join(sentences[:2])
    except Exception:
        pass
    # 2) otherwise the top search result
    try:
        q = urllib.parse.quote(topic)
        search = http_json(
            "https://en.wikipedia.org/w/api.php?action=query&list=search"
            f"&srsearch={q}&srlimit=1&format=json"
        )
        hits = search["query"]["search"]
        if not hits:
            return None
        title = hits[0]["title"]
        data = http_json(
            "https://en.wikipedia.org/api/rest_v1/page/summary/"
            + urllib.parse.quote(title.replace(" ", "_"))
        )
        extract = data.get("extract", "").strip()
        if not extract or data.get("type") == "disambiguation":
            return None
        sentences = re.split(r"(?<=[.!?])\s+", extract)
        return title, " ".join(sentences[:2])
    except Exception:
        return None


def dictionary_meaning(word: str):
    """Return a list of 'part of speech: definition' strings, or None."""
    try:
        data = http_json(
            "https://api.dictionaryapi.dev/api/v2/entries/en/"
            + urllib.parse.quote(word)
        )
        out = []
        for meaning in data[0]["meanings"][:2]:
            pos = meaning["partOfSpeech"]
            definition = meaning["definitions"][0]["definition"].rstrip(".")
            out.append(f"{pos}: {definition}")
        return out or None
    except Exception:
        return None


def google(query: str) -> None:
    browser.open_url("https://www.google.com/search?q=" + urllib.parse.quote(query))


# ------------------------------------------------------------ opening apps

APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "paint": "mspaint",
    "file explorer": "explorer",
    "explorer": "explorer",
    "files": "explorer",
    "command prompt": "cmd",
    "cmd": "cmd",
    "powershell": "powershell",
    "task manager": "taskmgr",
    "settings": "ms-settings:",
    "camera": "microsoft.windows.camera:",
    "control panel": "control",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "chrome": "chrome",
    "edge": "msedge",
    "vs code": "code",
    "visual studio code": "code",
}

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "wikipedia": "https://www.wikipedia.org",
    "chatgpt": "https://chat.openai.com",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "linkedin": "https://www.linkedin.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "amazon": "https://www.amazon.com",
    "flipkart": "https://www.flipkart.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "zomato": "https://www.zomato.com",
    "swiggy": "https://www.swiggy.com",
    "doordash": "https://www.doordash.com",
    "door dash": "https://www.doordash.com",
    "uber eats": "https://www.ubereats.com",
    "ubereats": "https://www.ubereats.com",
}

FOLDERS = {
    "downloads": Path.home() / "Downloads",
    "documents": Path.home() / "Documents",
    "desktop": Path.home() / "Desktop",
    "pictures": Path.home() / "Pictures",
    "music": Path.home() / "Music",
    "videos": Path.home() / "Videos",
}


def find_start_menu_shortcut(name: str):
    """Look for an installed app's shortcut in the Start Menu."""
    roots = [
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
        Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
    ]
    name = name.lower()
    best = None
    for root in roots:
        if not root.exists():
            continue
        for lnk in root.rglob("*.lnk"):
            stem = lnk.stem.lower()
            if stem == name:
                return lnk
            if name in stem and "uninstall" not in stem and best is None:
                best = lnk
    return best


def clean_target(target: str) -> str:
    """'your youtube app for me' -> 'youtube'"""
    t = target.strip()
    while True:
        new = re.sub(r"^(your|my|the|a|an|me|up)\s+", "", t)
        new = re.sub(r"\s+(for me|please|now|right now|quickly|app|application|"
                     r"website|web site|site|page|for)$", "", new).strip()
        if new == t:
            return t
        t = new


def find_known(target: str):
    """Find a known site/folder/app name anywhere inside the phrase."""
    for table in (SITES, FOLDERS, APPS):
        for key in sorted(table, key=len, reverse=True):
            if re.search(rf"\b{re.escape(key)}\b", target):
                return key
    return None


def open_thing(target: str) -> None:
    target = clean_target(target)
    if not target:
        ask("What should I open?", lambda ans: open_thing(ans))
        return
    if target in ("it", "that", "this", "it again", "that again", "that page", "this page"):
        if browser.LAST["url"]:
            where = browser.open_url(browser.LAST["url"])
            say(f"Opening it {where}.")
        else:
            say("I haven't opened any page yet, so I don't know what to open.")
        return
    if target not in SITES and target not in FOLDERS and target not in APPS:
        known = find_known(target)
        if known:
            target = known
    if target in SITES:
        where = browser.open_url(SITES[target])
        say(f"Opening {target} {where}.")
        return
    if target in FOLDERS:
        os.startfile(FOLDERS[target])
        say(f"Opening your {target} folder.")
        return
    if target in APPS:
        try:
            os.startfile(APPS[target]) if APPS[target].endswith(":") else \
                subprocess.Popen(f'start "" {APPS[target]}', shell=True)
            say(f"Opening {target}.")
            return
        except Exception:
            pass
    shortcut = find_start_menu_shortcut(target)
    if shortcut:
        os.startfile(shortcut)
        say(f"Opening {shortcut.stem}.")
        return
    if re.fullmatch(r"[\w-]+\.(com|org|net|in|io|dev|edu|gov)", target):
        browser.open_url("https://" + target)
        say(f"Opening {target}.")
        return
    say(f"I couldn't find an app called {target} on this computer. "
        "I'll search for it on the web instead.")
    google(target)


# -------------------------------------------------------------- arithmetic

WORD_OPS = [
    ("multiplied by", "*"), ("times", "*"), ("into", "*"), ("x", "*"),
    ("divided by", "/"), ("over", "/"),
    ("plus", "+"), ("minus", "-"),
    ("to the power of", "**"), ("power", "**"),
]


def try_math(text: str):
    expr = text
    for word, op in WORD_OPS:
        expr = re.sub(rf"\b{word}\b", f" {op} ", expr)
    expr = expr.replace("^", "**")
    expr = re.sub(r"[^0-9+\-*/(). ]", "", expr).strip()
    if not re.search(r"\d\s*[+\-*/]+\s*[\d(]", expr):
        return None
    if not re.fullmatch(r"[0-9+\-*/(). ]+", expr):
        return None
    try:
        result = eval(expr, {"__builtins__": {}}, {})  # only digits/operators reach here
    except Exception:
        return None
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    elif isinstance(result, float):
        result = round(result, 6)
    return expr, result


# ---------------------------------------------------------------- commands

HELP = ("You can say: open notepad, open youtube, search for something, "
        "play something on youtube, what is or who is something, "
        "meaning of a word, what time is it, today's date, "
        "calculate 12 times 8, take a note, read my notes, or goodbye.")


def answer_question(topic: str) -> None:
    result = wikipedia_summary(topic)
    if result:
        title, summary = result
        say(f"According to Wikipedia, {summary}")
    else:
        say(f"I couldn't find a reliable answer for {topic}. "
            "I'm opening a web search so you can check.")
        google(topic)


# ------------------------------------------------------------------ YouTube
# Results come from YouTube's own search page, so channel and video links are
# real, not guessed.

def youtube_page(query: str, filter_param: str = "") -> str:
    url = ("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
           + filter_param)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                               "Accept-Language": "en-US,en"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read().decode("utf-8", "ignore")


def _yt_name(name: str) -> str:
    name = clean_target(name)
    return re.sub(r"\b(on |of )?youtube\b", "", name).strip()


def youtube_search(query: str) -> None:
    query = _yt_name(query)
    if not query:
        ask("What should I search on YouTube?", youtube_search)
        return
    where = browser.open_url("https://www.youtube.com/results?search_query="
                             + urllib.parse.quote(query))
    say(f"Showing YouTube videos for {query}, {where}.")


def youtube_channel(name: str) -> None:
    name = _yt_name(name)
    if not name:
        ask("Which channel should I open?", youtube_channel)
        return
    try:
        page = youtube_page(name, "&sp=EgIQAg%253D%253D")  # YouTube's "channels only" filter
        m = re.search(r'"channelRenderer":\{"channelId":"(UC[\w-]{22})","title":'
                      r'\{"simpleText":"([^"]+)"', page)
    except Exception:
        m = None
    if not m:
        say(f"I couldn't find a channel called {name}. Showing search results instead.")
        youtube_search(name)
        return
    channel_id, title = m.group(1), m.group(2)
    handle_m = re.search(r'"canonicalBaseUrl":"(/@[^"]+)"', page[m.start():m.start() + 6000])
    url = "https://www.youtube.com" + (handle_m.group(1) if handle_m else f"/channel/{channel_id}")
    where = browser.open_url(url)
    say(f"Opening the YouTube channel {title}, {where}.")


def youtube_play(query: str) -> None:
    query = _yt_name(query)
    if not query:
        ask("What should I play?", youtube_play)
        return
    try:
        page = youtube_page(query)
        m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":'
                      r'\[\{"text":"([^"]+)"', page)
    except Exception:
        m = None
    if not m:
        say(f"I couldn't get a video for {query}. Showing search results instead.")
        youtube_search(query)
        return
    title = json.loads('"' + m.group(2) + '"')  # turns & etc. into real characters
    where = browser.open_url(f"https://www.youtube.com/watch?v={m.group(1)}")
    say(f"Playing {title}, {where}.")


PENDING = None  # set when the assistant asked a question and waits for the answer


def ask(question: str, on_answer) -> None:
    """Ask a follow-up question; the next thing you say is passed to on_answer."""
    global PENDING
    say(question)
    PENDING = on_answer


FILLER_START = (r"^(ok|okay|hey|hi|hello|so|um|uh|well|please|assistant|jarvis|"
                r"can you|could you|would you|will you|i want you to|i want to|"
                r"i wanna|i would like to|i'd like to|i need to|i need you to|"
                r"help me|let's|let me|just)\b[,\s]*")
FILLER_END = r"[,\s]+(for me|please|now|right now|quickly)$"


def normalize(cmd: str) -> str:
    cmd = cmd.lower().strip().rstrip("?.!")
    while True:
        new = re.sub(FILLER_START, "", cmd).strip()
        new = re.sub(FILLER_END, "", new).strip()
        if new == cmd:
            return cmd
        cmd = new


FOOD_WORDS = (r"\b(food|pizza|burger|biryani|sushi|dinner|lunch|breakfast|meal|"
              r"chicken|noodles|sandwich|coffee|dessert|cake|tacos|something to eat|"
              r"restaurant|takeout|takeaway|fries|ice cream)\b")


def order(item: str) -> None:
    item = clean_target(re.sub(r"^(a|an|some|me)\s+", "", item.strip()))
    site = find_known(item)
    if site in SITES:
        browser.open_url(SITES[site])
        say(f"Opening {site} so you can place your order.")
        return
    if not item:
        ask("What would you like to order? Say food, or the name of the item.",
            lambda ans: order(ans))
        return
    if re.search(FOOD_WORDS, item):
        for url in FOOD_SITES:
            browser.open_url(url)
        names = " and ".join(urllib.parse.urlparse(u).netloc.replace("www.", "")
                             for u in FOOD_SITES)
        say(f"Opening {names} so you can order {item}.")
        return
    browser.open_url(SHOP_SEARCH + urllib.parse.quote(item))
    say(f"Searching the shop for {item}.")


def handle(cmd: str) -> bool:
    """Run one command. Return False to quit."""
    global PENDING
    cmd = normalize(cmd)
    if not cmd:
        return True

    if re.search(r"\b(goodbye|bye|exit|quit|stop listening)\b", cmd):
        say("Goodbye!")
        return False

    if PENDING:  # this is the answer to a question the assistant just asked
        follow_up, PENDING = PENDING, None
        if re.fullmatch(r"(cancel|never mind|nevermind|nothing|no)", cmd):
            say("Okay, cancelled.")
            return True
        follow_up(cmd)
        return True

    # "... in chrome", "... in a new tab", "... in the same tab"
    browser.CTX.update(browser=None, tab=None)
    m = re.search(r"\s*\b(?:in|on|using|with|through)\s+(?:the\s+)?(google chrome|chrome|"
                  r"microsoft edge|edge|firefox|brave)(?:\s+browser)?\b", cmd)
    if m:
        name = m.group(1).split()[-1]
        browser.CTX["browser"] = name
        cmd = normalize(cmd[:m.start()] + cmd[m.end():])
    m = re.search(r"\s*\b(?:in|on)\s+(?:a\s+)?new tab\b", cmd)
    if m:
        browser.CTX["tab"] = "new"
        cmd = normalize(cmd[:m.start()] + cmd[m.end():])
    m = re.search(r"\s*\b(?:in|on)\s+(?:the\s+)?(?:same|this|that|current)\s+tab\b", cmd)
    if m:
        browser.CTX["tab"] = "same"
        cmd = normalize(cmd[:m.start()] + cmd[m.end():])
    if browser.CTX["browser"] and re.fullmatch(r"(open|launch|start)?\s*(it|that|this)?", cmd):
        cmd = "open it"  # "in chrome" on its own means: open the last page there

    if cmd in ("help", "what can you do"):
        say(HELP)
        return True

    if re.search(r"\b(what time|the time|current time|time now|time is it)\b", cmd):
        say("It is " + datetime.datetime.now().strftime("%I:%M %p").lstrip("0"))
        return True

    if re.search(r"\b(the date|today's date|date today|what day is it|which day is it)\b", cmd):
        say("Today is " + datetime.datetime.now().strftime("%A, %d %B %Y"))
        return True

    # ---- YouTube: channels, videos, play
    not_question = r"(?!what\b|who\b|how\b|why\b|when\b|where\b|which\b|is\b|are\b)"
    m = (re.match(not_question + r"(?:open|show|go to|find|search)?\s*(?:me\s+)?(?:the\s+)?(?:youtube\s+)?"
                  r"channel\s+(?:of\s+)?(.+?)(?:\s+on youtube)?$", cmd)
         or re.match(not_question + r"(?:open|show|go to|find|search)?\s*(?:me\s+)?(?:the\s+)?(.+?)(?:'s|s')?"
                     r"\s+(?:youtube\s+)?channel(?:\s+on youtube)?$", cmd))
    if m:
        youtube_channel(m.group(1))
        return True

    m = re.match(not_question + r"(?:open|show|find|search|search for)?\s*(?:me\s+)?(?:the\s+|a\s+)?(.+?)(?:'s|s')?"
                 r"\s+(?:youtube\s+)?videos?(?:\s+on youtube)?$", cmd)
    if m:
        youtube_search(m.group(1))
        return True

    m = re.match(r"(?:search|find|look up)\s+(?:for\s+)?(.+?)\s+on youtube$", cmd)
    if m:
        youtube_search(m.group(1))
        return True

    m = re.match(r"play\s*(.*?)(?:\s+on youtube)?$", cmd)
    if m:
        youtube_play(m.group(1))
        return True

    m = re.match(r"(open|launch|start|go to)\b\s*(.*)", cmd)
    if m:
        open_thing(m.group(2))
        return True

    if re.match(r"(order|buy|get me)\b", cmd) or re.search(r"\b(hungry|food delivery)\b", cmd):
        m = re.match(r"(?:order|buy|get me)\b\s*(.*)", cmd)
        order(m.group(1) if m else "food")
        return True

    m = re.match(r"(search youtube for|search on youtube for|search on youtube|youtube)\s+(.+)", cmd)
    if m:
        youtube_search(m.group(2))
        return True

    if re.fullmatch(r"(search|search for|google|look up|search the web)", cmd):
        ask("What should I search for?", lambda ans: (google(ans), say(f"Searching the web for {ans}.")))
        return True

    m = re.match(r"(search for|search|google|look up)\s+(.+)", cmd)
    if m:
        google(m.group(2))
        say(f"Searching the web for {m.group(2)}.")
        return True

    m = (re.match(r"(?:what is the |what's the )?meaning of\s+(?:the word\s+)?(\w+)", cmd)
         or re.match(r"(?:define|definition of)\s+(\w+)", cmd)
         or re.match(r"what does\s+(\w+)\s+mean", cmd))
    if m:
        word = m.group(1)
        meanings = dictionary_meaning(word)
        if meanings:
            say(f"{word}. " + ". ".join(meanings))
        else:
            say(f"I couldn't find {word} in the dictionary. Opening a web search.")
            google(f"meaning of {word}")
        return True

    m = re.match(r"(?:take a note|make a note|note|write down|remember)\b\s*(?:that\b)?\s*(.*)", cmd)
    if m:
        note = m.group(1).strip()
        if not note:
            say("What should the note say? Say it as: take a note, followed by the text.")
            return True
        NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M}  {note}\n")
        say("Noted.")
        return True

    if re.search(r"(read|show) (my )?notes", cmd):
        if NOTES_FILE.exists() and NOTES_FILE.read_text(encoding="utf-8").strip():
            lines = NOTES_FILE.read_text(encoding="utf-8").strip().splitlines()[-5:]
            say("Your last notes: " + ". ".join(l.split("  ", 1)[-1] for l in lines))
        else:
            say("You have no notes yet.")
        return True

    math = try_math(re.sub(r"^(calculate|what is|what's|how much is)\s+", "", cmd))
    if math:
        expr, result = math
        spoken = " ".join(expr.replace("**", " to the power of ").replace("*", " times ")
                          .replace("/", " divided by ").replace("+", " plus ")
                          .replace("-", " minus ").split())
        say(f"{spoken} equals {result}")
        return True

    m = re.match(r"(?:who is|who was|what is|what are|what was|what's|tell me about|"
                 r"who are|where is|explain)\s+(?:a |an |the )?(.+)", cmd)
    if m:
        answer_question(m.group(1))
        return True

    say(f"I'm not sure how to do that. I'll search the web for: {cmd}")
    google(cmd)
    return True


# -------------------------------------------------------------------- main

def main() -> None:
    browser.PREFERRED = BROWSER
    text_mode = "--text" in sys.argv
    recognizer = mic = None
    if not text_mode:
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            # seconds of silence before it decides you've finished speaking
            recognizer.pause_threshold = PAUSE_SECONDS
            recognizer.non_speaking_duration = 0.5
            recognizer.operation_timeout = 10  # give up on a slow speech service after 10s
            mic = sr.Microphone()
            with mic as source:
                print("Calibrating for background noise, stay quiet a second...")
                recognizer.adjust_for_ambient_noise(source, duration=1)
        except Exception as e:
            print(f"Microphone not available ({e}). Switching to text mode.")
            text_mode = True

    if not text_mode:
        model_dir = offline_model_dir()
        if SPEECH == "online":
            print("Speech recognition: online (Google).")
        elif model_dir:
            offline_model()  # load now so switching offline later is instant
            print("Speech recognition: " + ("offline only." if SPEECH == "offline" else
                  "online (Google), switches to offline when there's no internet."))
        else:
            print("Speech recognition: online (Google). For offline use, run download_model.py.")
    use_wake = WAKE_WORD and not text_mode and "--no-wake" not in sys.argv
    if use_wake:
        say("Hello! I'm ready. Say hey assistant, then your command.")
    else:
        say("Hello! I'm ready. Say help to hear what I can do.")
    while True:
        if text_mode:
            try:
                cmd = input("\nYou: ")
            except (EOFError, KeyboardInterrupt):
                break
        elif use_wake and not PENDING:
            cmd = wait_for_wake_word(recognizer, mic)
        else:
            cmd = listen_voice(recognizer, mic)
        if cmd and not handle(cmd):
            break


# "hey assistant", "hi assistant", "ok assistant" or just "assistant" at the start.
# Speech recognition sometimes hears "assistance" or "assistants", so those count too.
WAKE_RE = re.compile(r"(?:\b(?:hey|hi|hello|ok|okay)[\s,]+|^)(?:the\s+)?"
                     r"(?:assistant|assistants|assistance)\b[\s,.!?]*")


def find_wake_word(heard: str):
    """Return the command after the wake word ('' if none), or None if no wake word."""
    m = WAKE_RE.search(heard.lower())
    if not m:
        return None
    return heard[m.end():].strip(" ,.!?")


def wait_for_wake_word(recognizer, mic) -> str:
    """Ignore everything until the wake word, then return the command."""
    while True:
        heard = listen_voice(recognizer, mic, label='Waiting for "hey assistant"...')
        if not heard:
            continue
        cmd = find_wake_word(heard)
        if cmd is None:
            print("   (no wake word, ignored)")
            continue
        if cmd:  # "hey assistant open youtube" in one go
            return cmd
        say("Yes?")
        cmd = listen_voice(recognizer, mic)
        if cmd:
            return cmd
        say("I didn't hear a command. Say hey assistant when you need me.")


if __name__ == "__main__":
    main()
