# J.A.R.V.I.S. — personal AI assistant for Windows

A voice-controlled assistant inspired by Iron Man's Jarvis. Say **"Hey Jarvis"** and it opens apps, manages files, plays music, reads the news, looks at your screen or webcam and answers questions — powered by an AI model that runs **on your own PC**. The AI engine ([llama.cpp](https://github.com/ggml-org/llama.cpp)) is built in, so there is nothing else to install. Some extras use the internet: the neural voice (reply text goes to Microsoft's speech service), news, weather, web search, approximate location and the account login.

- **Website:** https://zytrixdeveloper.github.io/JarvisProject/
- **Download:** [latest Jarvis-Setup.exe](https://github.com/ZytrixDeveloper/JarvisProject/releases/latest)

## Features (v0.3)

| | |
|---|---|
| Voice | "Hey Jarvis" wake word (openWakeWord), offline speech-to-text (faster-whisper), British neural voice (edge-tts, offline Windows voice fallback), push-to-talk `Ctrl+Alt+J` |
| Brain | Qwen3.5 4B on a built-in engine, with strict tool choices. Uses NVIDIA, AMD or Intel graphics, or the processor |
| PC control | open/close apps (works with any Windows language), windows list, websites, Google, YouTube, volume, media keys, brightness, lock/sleep/shutdown, timers, typing and shortcuts, files (find/open/read/write/move/delete to Recycle Bin), PowerShell |
| Info | live news (Google News / BBC), web search (DuckDuckGo), weather (Open-Meteo / wttr.in), system status, clipboard |
| Vision | "what's on my screen?", "what am I holding?" (webcam) |
| Safety | asks before risky actions and before creating or starting any program file (voice "yes/no" or buttons), protected apps list (WhatsApp by default), blocks destructive commands and system folders |
| HUD | frameless Iron Man–style window: animated arc reactor, live CPU/RAM/GPU gauges, activity log, news panel, visual feed, settings, tray icon |
| Account | sign in through the website (email or Google); each PC gets its own session, stored encrypted with Windows DPAPI |
| Speed | streamed replies spoken sentence by sentence, cache-friendly prompt, model pre-loaded on wake word |
| Languages | answers in the language you speak with a native neural voice (25+ languages), knows your city/time zone |
| On-screen | floating draggable arc-reactor orb, glowing border on every monitor while working, game mode (invisible over fullscreen apps) |
| News Hub | holographic window: headlines by topic, search, and 12 live TV channels |
| 3D Lab | "design me a ..." -> detailed 3D model with build plan. 13 adjustable ready-made models that work without the AI, or anything else through the AI; edit parts, undo, explode, blueprint, export to GLB (Blender, Roblox), STL (3D print) or PNG |
| Code builder | "build me a website/game/script ..." -> complete project in Documents\Jarvis Projects |
| Updates | checks GitHub Releases every 6 h; one-click silent update; full uninstall from Settings |

## Project layout

```
app/                 desktop app (Python)
  jarvis.py          entry point  (python jarvis.py [--no-voice])
  jarvis_core/       brain, tools, voice, account, HUD bridge
  ui/                HUD (HTML/CSS/JS rendered by pywebview)
  assets/            icon + installer artwork generator
installer/jarvis.iss Inno Setup script -> dist/Jarvis-Setup.exe
website/             static site for GitHub Pages (landing, login, account, device link)
app/tools/           build.py, publish.py (one-click updates), get_ai.py (AI files), ui_preview.py
```

## Run from source

```powershell
cd app
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python jarvis.py
```

`python tools\get_ai.py` fetches the AI engine and models into `vendor/ai` once (about 4 GB).

## Tests

```powershell
cd app
.venv\Scripts\python -m unittest discover -s tests -t .
```

`python tools/ui_preview.py` opens the HUD, News Hub and 3D Lab in a normal browser with a fake backend.

## Build the installer

Needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) and `vendor/ai` (see above).

```powershell
cd app
.venv\Scripts\python tools\build.py             # dist\Jarvis-Setup.exe: small, gets the AI models at the first start
.venv\Scripts\python tools\build.py --complete  # dist\Jarvis-Setup-Complete.exe: everything inside, about 4 GB
```

## Publish an update

Double-click **`Publish Update.bat`**, write what's new and press the button. It runs the tests, builds the installer, starts the new Jarvis once, saves the code and publishes the release on GitHub. The website then offers the new version, and every installed Jarvis asks for the update (tick "Everyone must update" for important fixes). `Publish Update.bat --rehearse` does the same without publishing.

## Netlify website

`site/src` is the page, `site/build.py` turns it into `site/dist` together with two live demos made from the real `app/ui` pages (run it again after changing the HUD or the 3D Lab):

```powershell
app\.venv\Scripts\python site\build.py
```

Then deploy the folder `site/dist` to the Netlify project `meet-jarvis`. The older site in `website/` (account, login, device link) stays on GitHub Pages.
