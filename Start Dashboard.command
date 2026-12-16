#!/bin/zsh
# Double-click: starts the Catalyst Radar dashboard in your browser. Keep this window open while you use it.
cd "$(dirname "$0")"
.venv/bin/python -m radar dashboard
