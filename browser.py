"""
Opens web pages in a browser that is already open, when it can.

- If the page is on the same site as the browser's current tab (say you are on
  YouTube and ask for a YouTube channel), it goes there in that same tab.
- Otherwise it opens a new tab in the already open browser window.
- If no browser window is open, it starts your chosen browser.

It does this the way you would: brings the browser window to the front,
clicks into the address bar (Ctrl+L) or opens a new tab (Ctrl+T), pastes the
address and presses Enter.
"""

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import time
import urllib.parse
import webbrowser

PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
PF = os.environ.get("ProgramFiles", r"C:\Program Files")
LAD = os.environ.get("LOCALAPPDATA", "")

BROWSERS = {
    "chrome": {"exe": "chrome.exe", "paths": [
        rf"{PF}\Google\Chrome\Application\chrome.exe",
        rf"{PF86}\Google\Chrome\Application\chrome.exe",
        rf"{LAD}\Google\Chrome\Application\chrome.exe"]},
    "edge": {"exe": "msedge.exe", "paths": [
        rf"{PF86}\Microsoft\Edge\Application\msedge.exe",
        rf"{PF}\Microsoft\Edge\Application\msedge.exe"]},
    "firefox": {"exe": "firefox.exe", "paths": [
        rf"{PF}\Mozilla Firefox\firefox.exe",
        rf"{PF86}\Mozilla Firefox\firefox.exe"]},
    "brave": {"exe": "brave.exe", "paths": [
        rf"{PF}\BraveSoftware\Brave-Browser\Application\brave.exe",
        rf"{LAD}\BraveSoftware\Brave-Browser\Application\brave.exe"]},
}

PREFERRED = "chrome"                  # set by assistant.py
CTX = {"browser": None, "tab": None}  # what the current command asked for
LAST = {"url": None, "browser": None} # what was opened last ("open it in chrome")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def exe_path(name):
    for p in BROWSERS.get(name, {}).get("paths", []):
        if os.path.exists(p):
            return p
    return None


def _process_name(hwnd) -> str:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # query limited info
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wt.DWORD(260)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def browser_windows():
    """Open browser windows, front-most first: [(hwnd, title, browser_name)]."""
    exe_to_name = {v["exe"]: k for k, v in BROWSERS.items()}
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # skip owned popups
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        name = exe_to_name.get(_process_name(hwnd))
        if name:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found.append((hwnd, buf.value, name))
        return True

    user32.EnumWindows(callback, 0)
    return found


def _focus(hwnd) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # restore if minimized
    # Windows only lets a program bring another window to the front right
    # after a key press, so tap Alt first.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    for _ in range(30):
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


def site_word(url: str) -> str:
    """'https://www.youtube.com/@x' -> 'youtube'"""
    host = urllib.parse.urlparse(url).netloc.lower()
    parts = [p for p in host.split(".") if p not in ("www", "m")]
    return parts[-2] if len(parts) >= 2 else host


def _type_address(url: str, new_tab: bool) -> None:
    import pyautogui
    import pyperclip
    try:
        old_clip = pyperclip.paste()
    except Exception:
        old_clip = None
    pyautogui.hotkey("ctrl", "t" if new_tab else "l")
    time.sleep(0.35)
    pyperclip.copy(url)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.1)
    pyautogui.press("enter")
    time.sleep(0.2)
    if old_clip is not None:
        pyperclip.copy(old_clip)  # put your clipboard back


def open_url(url: str) -> str:
    """Open url following CTX. Returns a short description of where it went."""
    want = CTX["browser"]
    tab = CTX["tab"]
    wins = browser_windows()
    if want:
        wins = [w for w in wins if w[2] == want]
    else:
        first_choice = LAST["browser"] or PREFERRED
        wins.sort(key=lambda w: w[2] != first_choice)  # keeps front-most order otherwise

    if wins:
        word = site_word(url)
        if tab != "new":
            on_site = [w for w in wins if word in w[1].lower()]
            if on_site:
                wins = on_site
        hwnd, title, name = wins[0]
        same = tab == "same" or (tab is None and word in title.lower())
        try:
            if _focus(hwnd):
                _type_address(url, new_tab=not same)
                LAST.update(url=url, browser=name)
                return f"in the same {name} tab" if same else f"in a new {name} tab"
        except Exception:
            pass  # fall through to launching the browser

    name = want or (wins[0][2] if wins else PREFERRED)
    path = exe_path(name)
    if path:
        subprocess.Popen([path, url])
        LAST.update(url=url, browser=name)
        return f"in {name}"
    webbrowser.open(url)
    LAST.update(url=url, browser=None)
    return "in your default browser"
