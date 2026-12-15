# Brand defaults

Palette roles used by `render.py`. Override any of them in the scene file:

```python
BRAND = {
    "colors": {"dark": "#00358e", "primary": "#0062ff", "click": "#ffc600"},
    "fonts": {"display": "Georgia Bold.ttf", "body": "/Library/Fonts/Roboto-Regular.ttf"},
}
```

| role        | default   | used for |
|-------------|-----------|----------|
| `dark`      | `#00358e` | title, recap and outro backgrounds; spotlight labels; badges; prompt card |
| `primary`   | `#0062ff` | spotlight ring, numbers, bullet markers, progress bar, section card, CTA button |
| `text`      | `#03183c` | text on light backgrounds and the dimming layer only, never a fill block |
| `soft`      | `#edf4ff` | value and note cards, the left-side background behind the footage |
| `white`     | `#ffffff` | right panel, text on dark |
| `click`     | `#ffc600` | click ripples |
| `highlight` | `#6eefff` | eyebrows and contact line on dark backgrounds |

Fonts (English): display = Georgia (bold for titles), body = Roboto with Arial as the fallback, then DejaVu/Pillow's default.

Fonts (Hindi, `LANG = "hi"`): display and body = Kohinoor Devanagari (`/System/Library/Fonts/Kohinoor.ttc`; faces: Regular for body, Semibold for bold body, Bold for display), then Devanagari MT, then Noto Sans Devanagari if installed. Kohinoor carries Latin glyphs, so product names inside Hindi text keep the same font. A `.ttc` face can be chosen with `#n` (`"Kohinoor.ttc#3"`). The fixed labels (`STEP n`, `YOUR PROMPT`, `Sped up N×`) switch to चरण n, आपका प्रॉम्प्ट, N× तेज़. `fonts` values are a file name searched in the usual font folders (`~/Library/Fonts`, `/Library/Fonts`, `/System/Library/Fonts/Supplemental`) or an absolute path.

Never draw or fake a logo; ask the user for an approved file and place it with the user's explicit sizing (a future `logo` option), or leave it out.
