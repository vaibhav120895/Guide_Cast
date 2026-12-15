#!/bin/bash
# Offline voice helper (macOS). Synthesises one line with the built-in `say`.
# ALL input arrives through environment variables, never on the command line:
#   GC_TEXT   the text to speak
#   GC_VOICE  a `say` voice name, e.g. Samantha
#   GC_WPM    words per minute (integer), e.g. 200
#   GC_OUT    output .wav path (16-bit PCM, 24 kHz)
# Nothing leaves the machine.
set -euo pipefail
: "${GC_TEXT:?GC_TEXT is required}"
: "${GC_VOICE:?GC_VOICE is required}"
: "${GC_WPM:?GC_WPM is required}"
: "${GC_OUT:?GC_OUT is required}"
case "$GC_WPM" in ''|*[!0-9]*) echo "GC_WPM must be an integer" >&2; exit 2 ;; esac
case "$GC_VOICE" in *[!A-Za-z0-9\ \(\)._-]*) echo "GC_VOICE has unexpected characters" >&2; exit 2 ;; esac
printf '%s' "$GC_TEXT" | /usr/bin/say -v "$GC_VOICE" -r "$GC_WPM" \
  -o "$GC_OUT" --file-format=WAVE --data-format=LEI16@24000 -f -
