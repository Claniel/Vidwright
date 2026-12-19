# Contributing

Thanks for helping! Small, focused pull requests are easiest to review.

## Setup

```bash
git clone https://github.com/Claniel/Vidwright && cd Vidwright
pip install -e ".[dev]"
python -m playwright install chromium
```

You also need ffmpeg on your PATH.

## Tests

```bash
pytest                                  # unit tests, fast, no browser
pytest tests/e2e                        # records a small local page and renders real videos
VIDWRIGHT_E2E_VOICE=1 pytest tests/e2e  # also tests the voice (downloads the voice model once)
```

Please add a test with every fix or feature. If you change how videos look, attach a frame or a short clip to the pull request.

## Ideas that would help

- More layouts (picture in picture with your own webcam, side by side).
- Better automatic camera moves.
- Japanese and Chinese voices.
- Packaging for PyPI and Homebrew.
