# Shot list reference

A shot list is a JSON file (or YAML with `pip install pyyaml`). Only `url` and `shots` are required.

## Top level

| Field | Default | What it does |
|---|---|---|
| `url` | required | The site. Used when no shot has an `open` action. |
| `shots` | required | List of shots (see below). A plain string is a shot with only a voice line. |
| `title` | none | Big title above the screen (vertical and square). Words in `*stars*` get the accent color. |
| `format` | `"vertical"` | `"vertical"` 1080x1920 (TikTok, Shorts, Reels), `"square"` 1080x1080, `"landscape"` 1920x1080. |
| `voice` | `{"name": "am_michael", "speed": 1.0}` | Free Kokoro voice. `false` for no voice. List voices with `vidwright voices`. |
| `captions` | `{"color": "#3dffa2"}` | Word-by-word captions and accent color. `false` to turn off. |
| `sounds` | `true` | Mouse clicks, typing and a quiet room tone. |
| `music` | none | Path to a music file (relative to the shot list). It gets quieter while the voice talks. Use music you have the rights to. |
| `music_volume` | `0.12` | Music level before ducking. |
| `window` | fits the format | `{"width", "height", "scale": 1.5, "frame": true}`. `frame: false` records the page without the browser frame. |
| `simulate` | none | Fake device data so videos never show your real machine (see below). |

### Voices

`af_*` American female, `am_*` American male, `bf_*`/`bm_*` British. Good picks: `am_michael`, `am_puck`, `af_heart`, `af_bella`, `bm_george`. Other prefixes speak other languages: `e` Spanish, `f` French, `i` Italian, `p` Portuguese, `h` Hindi. Japanese and Chinese voices are not supported yet. `speed` 1.0 to 1.15 sounds natural for short videos.

### simulate

```json
"simulate": {
  "platform": "Windows",
  "timezone": "America/Chicago",
  "locale": "en-US",
  "cores": 16,
  "memory": 8,
  "battery": 64,
  "charging": false,
  "storage": 120,
  "gpu": "ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 Laptop GPU Direct3D11 vs_5_0 ps_5_0, D3D11)",
  "geolocation": { "latitude": 41.88, "longitude": -87.63 },
  "color_scheme": "dark"
}
```

`storage` is the free space in GB a site sees. `platform` is `Windows`, `macOS`, `Linux` or `Chrome OS`. Without it the browser reports your own operating system as a normal Chrome (never as a headless browser).

## Shots

| Field | Default | What it does |
|---|---|---|
| `say` | `""` | The voice line. It is also the caption. |
| `actions` | `[]` | What happens in the browser, in order. |
| `focus` | keep | Where the camera looks after the actions: a CSS selector, `"page"`, `"address"` or `{"x", "y", "size"}` in page pixels. |
| `say_after` | `false` | Start the line after the actions finish (good for reveals). |
| `hold` | `0.6` | Seconds to stay on the shot after the line ends. |
| `min_duration` | `1.2` | Shortest possible shot. |

A shot lasts as long as its actions or its line, whichever is longer.

## Actions

Each action is an object with exactly one action key, plus options.

| Action | Example | Notes |
|---|---|---|
| `open` | `{"open": "https://site.com", "wait_for": "#app"}` | Types the address in the frame first (`"type": false` to skip, `"ms"` per letter). |
| `click` | `{"click": "#buy"}` | Moves the cursor, zooms in, clicks. `"zoom": false` keeps the camera still. |
| `hover` | `{"hover": ".menu"}` | Moves the cursor over an element. |
| `type` | `{"type": "#search", "text": "running shoes", "ms": 70}` | Clicks the input and types. |
| `press` | `{"press": "Enter"}` | A key in the page. |
| `scroll` | `{"scroll": "#pricing", "offset": 100, "ms": 850}` | Smooth scroll to an element, or `{"scroll": 0}` for the top. Works inside scrollable panels too. |
| `select` | `{"select": ".quote"}` | Highlights text like a mouse drag. |
| `keys` | `{"keys": "Ctrl+Shift+N", "incognito": true}` | Shows the shortcut on screen. `incognito` opens a fresh private window (then use `open`). `"copy": true` fires a copy event. |
| `wait` | `{"wait": 1.5}` or `{"wait": ".loaded"}` | Seconds, or until an element appears. |
| `js` | `{"js": "document.body.classList.add('demo')"}` | Runs JavaScript in the page. Only for your own pages. |

## Tips

- Run `vidwright inspect URL` and copy selectors from its output. Prefer ids and `data-*` attributes over long chains.
- Re-rendering only re-speaks changed lines, so tweaking camera and timing is quick.
- Local projects work too: `http://localhost:3000` or `file:///path/to/index.html`.
