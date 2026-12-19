---
name: make-video
description: Make a launch or promo video of a website or web app with Vidwright. It records the site like a screen share with a smooth zooming camera, adds a free AI voice-over, word-by-word captions and click sounds, and exports a vertical TikTok/Shorts/Reels video (or square/landscape). Use when the user asks for a demo video, promo, launch video, product video, TikTok or Shorts about a website, app, landing page or GitHub project.
allowed-tools: Bash(vidwright *) Bash(python -m vidwright *) Read Write Edit
---

# Make a video of a website

You are the director. Vidwright is the camera crew: it drives a real browser, records it, speaks your script and edits everything together. Your job is to understand the product, write a short punchy script, pick what the camera shows, and check the result.

## 0. Setup (once)

Run `vidwright doctor`. If the command is missing, install it:

```bash
pipx install "git+https://github.com/Claniel/Vidwright"   # or: pip install "git+https://github.com/Claniel/Vidwright"
python -m playwright install chromium                     # the browser it records with
```

ffmpeg must be installed too (`brew install ffmpeg`, `sudo apt install ffmpeg`, `winget install ffmpeg`). The voice model (about 120 MB) downloads by itself on the first video.

## 1. Look at the site

```bash
vidwright inspect https://the-site.example --out vw-inspect
```

This prints headings, buttons, inputs and sections with CSS selectors you can use directly, and saves `vw-inspect/viewport.png` and `vw-inspect/full.png`. **Open both screenshots** before writing anything: you need to see what is worth showing. If the user's project is local, start its dev server first and use the local URL.

## 2. Write the shot list

Create `video/shots.json` (any folder works). Keep it to **5 to 9 shots, 20 to 40 seconds**. One idea per shot. The voice line of a shot plays while its actions happen, and the shot lasts until the line is finished.

```json
{
  "url": "https://the-site.example",
  "title": "Turn any site into a *launch video*",
  "format": "vertical",
  "voice": { "name": "am_michael", "speed": 1.05 },
  "shots": [
    { "say": "I just found the fastest way to make a demo video.",
      "actions": [{ "open": "https://the-site.example" }] },
    { "say": "You type what you need...",
      "actions": [{ "type": "#prompt", "text": "A video about my app" }] },
    { "say": "click generate, and it's done.",
      "actions": [{ "click": "#generate" }], "focus": "#result" },
    { "say": "It's free and open source. Link in bio.",
      "actions": [{ "scroll": 0 }], "focus": "page" }
  ]
}
```

Full reference of every field and action: [reference.md](reference.md).

**Script rules that make videos people watch:**

- The first line is the hook. Say the most surprising or useful thing in under 3 seconds. No "Hi guys", no intro.
- Talk like a person showing a friend: short sentences, "I", "you", concrete words ("my city", "in 2 seconds", "for free").
- Show, then say. Every line must match what is on screen at that moment.
- End with one clear call to action ("Link in bio", "Try it on your phone", "Star it on GitHub").
- Put the key words of the title in `*stars*` to color them.
- Do not invent features. Only say what you saw on the site.

**Camera rules:** every `open`, `click` and `type` zooms in automatically. Use `focus` to frame the result after the actions (a selector, `"page"` for the whole window, or `"address"` for the URL bar). Use `"say_after": true` for a reveal, so the line starts after the action finishes ("...and it's the same ID!").

**Privacy:** if the site shows device data (location, IP, battery, GPU), add a `simulate` block so the video shows made-up values instead of the user's machine. Never record pages with personal data, passwords or private dashboards unless the user explicitly asks.

## 3. Render and check

```bash
vidwright make video/shots.json -o video/demo.mp4
vidwright preview video/shots.json -o video/preview.png
```

**Always open `preview.png`** (one frame per shot) and check: is the important thing visible and not cut off, does the caption match the picture, is anything blank or still loading? Fix the shot list and render again. Common fixes:

- Element cut off or too small: change `focus` to a smaller or bigger element, or set `{"x", "y", "size"}`.
- Something still loading: add `{"wait": "#selector"}` or `"wait_for"` on `open`.
- Shot too fast: raise `min_duration` or add a short `wait`.
- Lines sound rushed: lower `voice.speed` to 1.0 or split the line in two shots.

Re-renders are fast: voice lines are cached, only changed lines are spoken again.

## 4. Hand it over

Tell the user where the video is, how long it is, and give them a ready caption with 3 hashtags for TikTok, Shorts or Reels. If the video shows simulated data, say so.
