<div align="center">

<img src=".claude-plugin/icon.png" width="96" alt="Vidwright icon">

# Vidwright

**Turn any website into a launch video. Turn any long video into shorts.**
Screen recording with a smooth zooming camera, a free AI voice-over, word-by-word captions and click sounds.
Runs on your own computer. No account, no upload, no watermark.

[![Tests](https://github.com/Claniel/Vidwright/actions/workflows/test.yml/badge.svg)](https://github.com/Claniel/Vidwright/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3dffa2)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)](#use-it-with-claude-code)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/Claniel)

<img src="docs/demo.gif" width="300" alt="A vertical video made by Vidwright: a browser types the address, the page loads, the camera zooms into details while captions appear word by word">

*Made by Vidwright from a short shot list. [Watch it with sound](https://claniel.github.io/Vidwright/).*

</div>

## Why

Every project needs a short video: for TikTok, YouTube Shorts, Reels, X or the top of a README. Making one by hand means a screen recorder, an editor, a voice, captions and an afternoon. Vidwright does all of it from a short text file, and with Claude Code you do not even write the file: you just ask.

- 🎥 **Records a real browser** like a screen share: address bar typing, mouse moves, clicks, scrolling, keyboard shortcuts, even a private window.
- 🔍 **Camera that follows the action.** It zooms into what you click and frames what you point at, like a human editor would.
- 🗣️ **Free AI voice-over** with 40+ voices in English, Spanish, French, Italian, Portuguese and Hindi (Kokoro, runs offline after a one time download).
- 💬 **Word-by-word captions** in the TikTok style, timed to the voice.
- 🖱️ **Click and typing sounds**, music with automatic ducking, loudness set for social apps.
- 📱 **Vertical, square or landscape** in one setting.
- ✂️ **Long video to shorts:** transcribes, you pick the moments, it crops to 9:16 around the speaker's face and adds captions.
- 🔒 **Private by default.** Everything runs locally. A `simulate` block swaps your real device data (location, GPU, battery) for made-up values, so a demo never leaks your machine.

## Use it with Claude Code

```
/plugin install vidwright --marketplace Claniel/Vidwright
```

Then just ask:

> Make a 30 second TikTok about https://my-project.dev

Claude inspects the site, writes the script and the shot list, renders the video, looks at a contact sheet of every shot, fixes what is off and hands you the file with a caption. For long videos:

> Cut the 4 best moments of podcast.mp4 into shorts

The plugin needs the `vidwright` command (below). Claude installs it for you if it is missing.

## Install the command

You need Python 3.10+ and ffmpeg.

```bash
pipx install "git+https://github.com/Claniel/Vidwright"   # or: pip install "git+https://github.com/Claniel/Vidwright"
python -m playwright install chromium
vidwright doctor
```

ffmpeg: `brew install ffmpeg` (macOS), `sudo apt install ffmpeg` (Ubuntu), `winget install ffmpeg` (Windows). Or use Docker: `docker build -t vidwright .` then `docker run --rm -v "$PWD:/work" vidwright make shots.json`.

## Make a video

Write `shots.json`:

```json
{
  "url": "https://claniel.github.io/Unmasked/",
  "title": "This website knows *way too much* about you",
  "voice": { "name": "am_michael", "speed": 1.05 },
  "shots": [
    { "say": "This website knows way too much about me.",
      "actions": [{ "open": "https://claniel.github.io/Unmasked/" }] },
    { "say": "No login, no permission, and it already knows my city.", "focus": "#highlights" },
    { "say": "My laptop, my graphics card, even my battery.",
      "actions": [{ "scroll": "#group-device" }], "focus": "[data-id=gpu]" },
    { "say": "Every website can do this. This one just shows you. Link in bio.",
      "actions": [{ "scroll": 0 }], "focus": "page" }
  ]
}
```

```bash
vidwright inspect https://claniel.github.io/Unmasked/   # headings, buttons and sections with ready CSS selectors
vidwright make shots.json                               # -> shots.mp4
vidwright preview shots.json                            # one frame per shot, to check the framing
```

Each shot has a voice line (`say`), browser `actions` (`open`, `click`, `type`, `scroll`, `hover`, `select`, `press`, `keys`, `wait`, `js`) and an optional camera `focus`. A shot lasts as long as its line or its actions, whichever is longer, so timing takes care of itself. The full example is in [examples/unmasked](examples/unmasked/shots.json) and every field is in the [shot list reference](skills/make-video/reference.md).

## Long video to shorts

```bash
vidwright transcribe talk.mp4                 # every word with its time -> talk.words.json
# pick moments into clips.json: [{"start": 125.4, "end": 162.0, "title": "The *one* habit that changed everything"}]
vidwright shorts talk.mp4 clips.json -o shorts/
```

Landscape footage is cropped to 9:16 around the speaker's face. The camera holds still and only moves when the speaker really moves, so it never feels jittery. Without a face, the full frame sits on a blurred background.

## How it works

- The page is recorded natively through the Chrome DevTools screencast, so any site works, including ones that refuse to be embedded. The browser frame, cursor, click ripples and shortcut keys are drawn on top afterwards, which keeps them sharp at any zoom.
- The voice is spoken first. Its length decides how long each shot is held during recording, so speech and picture always line up.
- [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0) speaks, [faster-whisper](https://github.com/SYSTRAN/faster-whisper) times every word, [YuNet](https://github.com/opencv/opencv_zoo) finds faces, [Playwright](https://playwright.dev) drives the browser and ffmpeg encodes. Models are downloaded once and checked by hash.
- The browser always presents itself as a normal Chrome, never as a headless one.

## Good to know

- Only record sites you own or have permission to show, and only clip videos you have the rights to.
- Use music you are allowed to use.
- If you post a video with an AI voice, some platforms ask you to label it as AI generated.

## Contributing

Bug reports and ideas are welcome in [Issues](https://github.com/Claniel/Vidwright/issues). See [CONTRIBUTING.md](CONTRIBUTING.md) for running the tests.

If Vidwright saved you an afternoon, a ⭐ helps other people find it. 💖 [Sponsoring](https://github.com/sponsors/Claniel) keeps it free.

## License

MIT. Fonts: Montserrat and Inter (SIL Open Font License). Models keep their own licenses (Kokoro Apache 2.0, Whisper MIT, YuNet MIT).
