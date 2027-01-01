#!/bin/sh
# Finder can open a terminal without the user's usual shell initialization.
set -eu
cd "$(dirname "$0")"
PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
export PATH
if ! command -v uv >/dev/null 2>&1; then
    printf '%s\n' "Install uv first, then open Start Studio again." \
      "https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
fi
exec uv run studio.py
