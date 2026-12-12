# Voice Assistant for Windows

> **Status: work in progress.** The basics work, but there is still work left
> to make it more practical and reliable. You're welcome to try it out:
> please report anything that breaks.

A personal voice assistant for Windows, written in Python. You speak a command
and it opens apps and websites, searches the web and YouTube, answers
questions, gives word meanings, and takes notes.

## It does not make up answers

Answers come only from real sources:

| Question | Source |
|---|---|
| "who is…", "what is…" | Wikipedia (it says "According to Wikipedia…") |
| "meaning of…", "define…" | [Free Dictionary API](https://dictionaryapi.dev) |
| Time and date | Your computer's clock |
| "calculate 12 times 8" | Plain arithmetic |
| YouTube channels and videos | YouTube's own search results |

If none of these has the answer, it says so and opens a Google search so you
can check for yourself.

## Wake word: "hey assistant"

It ignores everything until you say **"hey assistant"** (also "hi assistant",
"ok assistant", or just "assistant" at the start).

- Say it all at once: **"hey assistant, open youtube"**.
- Or say **"hey assistant"**, wait for it to answer **"Yes?"**, then give your command.
- When it asks you a follow-up question (like "What would you like to order?"),
  just answer. You don't need the wake word again.
- To quit: **"hey assistant, goodbye"**.

To turn the wake word off, set `WAKE_WORD = False` in `assistant.py`, or run
`python assistant.py --no-wake`. Text mode (`--text`) never needs it.

## What you can say

| Say | What happens |
|---|---|
| "open notepad / calculator / settings / chrome" | Opens the app. Other installed apps are found through the Start Menu |
| "open youtube / gmail / downloads / desktop" | Opens the website or folder |
| "open youtube in chrome", "open it in chrome" | Uses the browser you name (chrome, edge, firefox, brave) |
| "… in a new tab", "… in the same tab" | Chooses the tab |
| "open Raj Shamani channel" | Opens that YouTube channel |
| "show me Raj Shamani videos" | YouTube search results |
| "play lofi music" | Plays the top YouTube video |
| "search for …", "search … on youtube" | Google or YouTube search |
| "I want to order food", "I'm hungry" | Opens food delivery sites |
| "I want to buy headphones" | Searches a shopping site |
| "who is …", "what is …", "tell me about …" | Reads a short Wikipedia summary |
| "meaning of …", "define …" | Reads the dictionary meaning |
| "what time is it", "what's the date" | Reads the clock |
| "calculate 12 times 8" | Does the maths |
| "take a note …", "read my notes" | Saves notes to `Documents\assistant_notes.txt` |
| "help", "goodbye" | Lists commands, or quits |

You can speak naturally: filler like "ok can you please … for me" is ignored.
If a request is incomplete ("I want to order", "open", "play"), it asks a
follow-up question and waits for the answer. Say "cancel" to drop it.

### Using the browser tab you already have open

If your browser's current tab is on the same site (for example you are on
YouTube and ask for a YouTube channel), it goes there in that same tab.
Otherwise it opens a new tab in the open window. It does this the way you
would: it brings the browser to the front, presses Ctrl+L, pastes the address
and presses Enter. **Don't type or click for about a second after a
command.** Your clipboard is borrowed briefly and then put back.

## Working without internet

Speech recognition normally uses Google's free online service, which is the most
accurate. To also work without internet, download an offline English model once:

```powershell
python download_model.py
```

This downloads about 39 MB from the [Vosk](https://alphacephei.com/vosk/models)
project into a `model` folder. For fewer mistakes, use the larger 125 MB model
with `python download_model.py --large`.

With a model in place, the assistant uses Google when you're online and switches
to the offline model automatically when the internet is down. After a failed
online attempt it stays offline for a minute, so you don't wait for timeouts.
The offline model makes more mistakes than Google, especially with names.

Without internet, these still work: opening apps and folders, time, date,
calculations and notes. Wikipedia answers, word meanings, web and YouTube
searches still need internet.

## Setup

Needs Windows, Python 3.10 or newer, a microphone and an internet connection.

```powershell
python -m pip install -r requirements.txt
```

Run it with:

```powershell
python assistant.py
```

You can also double-click `Start Assistant.bat`. To type commands instead of
speaking, add `--text`:

```powershell
python assistant.py --text
```

### Settings

At the top of `assistant.py`:

- `BROWSER`: the browser to start when none is open (`chrome`, `edge`, `firefox`, `brave`).
- `WAKE_WORD`: `True` to wait for "hey assistant" before each command, `False` to respond to everything.
- `SPEECH`: `auto` (Google online, offline model without internet), `online` (Google only) or `offline` (offline model only).
- `PAUSE_SECONDS`: how long you can pause mid-sentence before it stops listening (default 2).
- `FOOD_SITES` and `SHOP_SEARCH`: food delivery and shopping sites. They default to
  DoorDash, Uber Eats and amazon.com. There is an example for India
  (Swiggy, Zomato, amazon.in) in the comments.

## Known limits and work left

- **Speech recognition** can mishear words. Online it uses Google's free web
  service. The optional offline model works without internet, but it is less
  accurate.
- **The wake word goes through normal speech recognition.** When online,
  everything the microphone hears, before the wake word too, goes to Google's
  speech service. Set `SPEECH = "offline"` to keep all audio on your computer.
  A dedicated wake-word engine would be faster.
- **Fixed commands.** It only understands the phrases above. Requests with
  reasoning ("should I buy this?") go to a web search instead.
- **Browser tab control** works by sending keys to the browser window. If you
  click or type at the same moment, the keys can go to the wrong place.
- **Wikipedia answers** come from the top result, which is sometimes the wrong
  article (for example, "what is the order of planets").
- **Closing apps, volume, system settings, email and messages** are not supported yet.
- **Windows only.**
- **No automated tests yet.**

## Files

- `assistant.py`: listening, speaking, and all the commands.
- `browser.py`: finds open browser windows and opens pages in the right tab.
- `download_model.py`: downloads the optional offline speech model.
- `requirements.txt`: Python packages.
- `Start Assistant.bat`: double-click launcher.
