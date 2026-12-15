#!/bin/bash
# List the offline voices available to `say` (macOS). Use as VOICE = "say:<Name>".
set -euo pipefail
/usr/bin/say -v '?'
