#!/bin/zsh
# Daily run (started by launchd): collect → AI → Polymarket → results. Log: data/run.log
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
mkdir -p data
.venv/bin/python -m radar daily >> data/run.log 2>&1
