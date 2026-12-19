---
name: make-shorts
description: Cut a long video (podcast, stream, talk, tutorial, interview) into vertical TikTok/Shorts/Reels clips with Vidwright. It transcribes with Whisper, you pick the best moments, then it crops to 9:16 following the speaker's face, burns in word-by-word captions and a title, and levels the audio. Use when the user wants shorts, clips, highlights or reels from a longer video file.
allowed-tools: Bash(vidwright *) Bash(python -m vidwright *) Read Write Edit
---

# Long video to shorts

You pick the moments, Vidwright does the cutting. Free and local, no upload.

## 0. Setup

Run `vidwright doctor`. If it is missing, see the setup step of the make-video skill (`pipx install "git+https://github.com/Claniel/Vidwright"`, plus ffmpeg).

Only use videos the user owns or has the rights to clip.

## 1. Transcribe

```bash
vidwright transcribe talk.mp4            # writes talk.words.json
```

Use `--model small` (default) for good accuracy, `--model base` if the machine is slow, `--language en` to skip detection. The first run downloads the model.

## 2. Pick the moments

Read `talk.words.json`. Each segment has `start`, `end`, `text` and words with times. Choose **3 to 6 clips, 15 to 60 seconds each**:

- Start on a strong first sentence: a surprising claim, a question, a number, a funny moment. Never start mid-sentence.
- End right after a punchline or a complete thought. Cut the "um" and the outro.
- Each clip must make sense on its own, without the rest of the video.
- Write a short title for each (max about 8 words) that makes people stay. Put key words in `*stars*` for color.

Write `clips.json`:

```json
[
  { "start": 125.4, "end": 162.0, "title": "The *one* habit that changed everything" },
  { "start": 611.2, "end": 640.8, "title": "Why most startups *die* in year two" }
]
```

Use the exact segment or word times from the transcript.

## 3. Cut

```bash
vidwright shorts talk.mp4 clips.json -o shorts/
```

Landscape videos are cropped to 9:16 around the speaker's face (the camera holds still and only moves when the speaker moves). If there is no face, the full frame is shown over a blurred background. Already vertical videos are kept as they are.

## 4. Check and hand over

Look at a frame of each short (`ffmpeg -ss 5 -i shorts/short-01.mp4 -frames:v 1 check.png`) to confirm the face is in frame and captions read well. Then tell the user where the files are and suggest a caption with 3 hashtags for each.
