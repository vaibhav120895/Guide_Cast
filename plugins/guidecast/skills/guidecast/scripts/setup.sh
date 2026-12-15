#!/bin/bash
# GuideCast setup (macOS only).
#
#   setup.sh --pylib DIR [--voice DIR] [--python PYTHON]
#
# Installs the hash-locked main packages (Pillow, imageio-ffmpeg) into DIR and,
# with --voice, the hash-locked edge-tts packages into a *different* folder.
# Nothing is installed system-wide and no admin rights are needed.
# Stops on the first checksum mismatch.
set -euo pipefail

# --- platform guard ----------------------------------------------------------
# The offline voices use the macOS `say` command, Hindi text is shaped with the
# Kohinoor Devanagari system font, and the voice sandbox is written for macOS.
# On any other OS the failure would otherwise surface late and cryptically.
if [ "${GUIDECAST_SKIP_OS_CHECK:-}" != "1" ] && [ "$(uname -s)" != "Darwin" ]; then
  echo "setup.sh: GuideCast runs on macOS only (this is $(uname -s))." >&2
  echo "  The offline voices need the macOS 'say' command and the Hindi text" >&2
  echo "  shaping needs the Kohinoor Devanagari font; neither exists here." >&2
  echo "  Run this skill in Claude Code on a Mac." >&2
  exit 3
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
SKILL="$(dirname "$HERE")"
PYLIB=""; VOICE=""; PY=""

while [ $# -gt 0 ]; do
  case "$1" in
    --pylib)  PYLIB="$2"; shift 2 ;;
    --voice)  VOICE="$2"; shift 2 ;;
    --python) PY="$2";    shift 2 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "setup.sh: unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$PYLIB" ] || { echo "setup.sh: --pylib DIR is required" >&2; exit 2; }

# --- pick a Python >= 3.11 -------------------------------------------------
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then PY="$c"; break; fi
    fi
  done
fi
[ -n "$PY" ] || { echo "setup.sh: no Python >= 3.11 found on PATH" >&2; exit 1; }
PY="$(command -v "$PY")"
echo "Python: $PY ($("$PY" -c 'import sys; print(".".join(map(str, sys.version_info[:3])))'))"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || { echo "setup.sh: Python 3.11 or newer is required" >&2; exit 1; }

# --- refuse identical folders --------------------------------------------
abspath() { "$PY" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$1"; }
PYLIB_ABS="$(abspath "$PYLIB")"
if [ -n "$VOICE" ]; then
  VOICE_ABS="$(abspath "$VOICE")"
  if [ "$PYLIB_ABS" = "$VOICE_ABS" ]; then
    echo "setup.sh: --pylib and --voice must be different folders (the main scripts must never import the voice packages)" >&2
    exit 2
  fi
fi

# --- install helper: pip if present, else uv -------------------------------
install_locked() {  # install_locked <requirements.txt> <target>
  local req="$1" target="$2"
  mkdir -p "$target"
  echo "Installing $(basename "$req") -> $target"
  if "$PY" -m pip --version >/dev/null 2>&1; then
    "$PY" -m pip install --quiet --disable-pip-version-check \
      --require-hashes --only-binary :all: --no-deps --target "$target" -r "$req"
  elif command -v uv >/dev/null 2>&1; then
    uv pip install --quiet --python "$PY" \
      --require-hashes --only-binary :all: --no-deps --target "$target" -r "$req"
  else
    echo "setup.sh: neither pip nor uv is available" >&2; exit 1
  fi
}

install_locked "$SKILL/requirements.txt" "$PYLIB_ABS"
[ -n "$VOICE" ] && install_locked "$SKILL/requirements-voice.txt" "$VOICE_ABS"

# --- report ffmpeg and fonts ----------------------------------------------
echo
PYTHONPATH="$PYLIB_ABS" "$PY" "$HERE/common.py"
echo
if "$PY" - <<'EOF'
import glob, os
pats = ["/Library/Fonts/Roboto*.ttf", os.path.expanduser("~/Library/Fonts/Roboto*.ttf"),
        "/System/Library/Fonts/Supplemental/Roboto*.ttf", "/usr/share/fonts/**/Roboto*.ttf"]
hits = [p for pat in pats for p in glob.glob(pat, recursive=True)]
print("Roboto font:", "installed (%d files)" % len(hits) if hits else "not installed -> Arial fallback will be used")
EOF
then :; fi
echo
echo "Done. Run scripts with: PYTHONPATH=\"$PYLIB_ABS\" $PY <script> ..."
[ -n "$VOICE" ] && echo "Voice packages: $VOICE_ABS (pass as --voice-lib to tts.py)"
exit 0
