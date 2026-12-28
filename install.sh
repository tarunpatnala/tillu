#!/bin/bash
# Sets Tillu up on an Apple silicon Mac. Asks before it installs anything outside this folder.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
ask() { read -r -p "$1 [y/N] " reply; [[ "$reply" == [yY]* ]]; }

[[ "$(uname -s)" == Darwin ]] || { echo "Tillu runs on macOS."; exit 1; }
[[ "$(uname -m)" == arm64 ]] || { echo "This needs an Apple silicon Mac (M1 or later)."; exit 1; }
(( $(sw_vers -productVersion | cut -d. -f1) >= 14 )) || { echo "This needs macOS 14 or later."; exit 1; }
case "$PWD" in
  "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*)
    echo "macOS guards this folder, and Tillu.app runs from it. Move it first, then run install.sh again:"
    echo "  mv \"$PWD\" ~/tillu && cd ~/tillu && bash install.sh"
    exit 1;;
esac
xcode-select -p >/dev/null 2>&1 || { echo "Run  xcode-select --install  first, then this script again."; exit 1; }

if ! command -v uv >/dev/null; then
  say "uv is missing (it runs the Python part)"
  if command -v brew >/dev/null && ask "Install it with Homebrew?"; then brew install uv
  else echo "Install it from https://docs.astral.sh/uv/ and run this again."; exit 1; fi
fi
if ! command -v ollama >/dev/null; then
  say "Ollama is missing (it runs the screen model)"
  if command -v brew >/dev/null && ask "Install it with Homebrew?"; then brew install --cask ollama-app
  else echo "Install it from https://ollama.com/download, open it once, and run this again."; exit 1; fi
fi

say "Python packages"
uv sync --no-dev --managed-python

if ! curl -fsS --noproxy '*' -m 3 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  say "Starting Ollama. If macOS asks whether you want to open it, choose Open"
  open -a Ollama || (nohup ollama serve >/dev/null 2>&1 &)
  for _ in $(seq 30); do
    curl -fsS --noproxy '*' -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1 && break
    sleep 1
  done
fi

say "Models and app"
uv run --no-dev tillu setup "$@"

say "Check"
uv run --no-dev tillu doctor || true

say "Opening Tillu"
[[ -d "$HOME/Applications/Tillu.app" ]] && open "$HOME/Applications/Tillu.app"
cat <<'T'
macOS now asks for the microphone: allow it, so that Tillu hears its name. Then turn on Tillu under
System Settings > Privacy & Security in:
  1. Screen & System Audio Recording
  2. The page that lets it click and type:
     - macOS 27.3 or later: System & App Protection Override. Choose only Tillu, not "Bypass System Protections".
     - macOS 27.0 to 27.2: Device Control and Data Access
     - before that: Accessibility
Tillu opens again by itself once both are on.
T
