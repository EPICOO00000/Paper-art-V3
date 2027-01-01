#!/usr/bin/env bash
# Snail Studio launcher for macOS: double-click opens Terminal and runs this.
set -e
cd "$(dirname "$0")/snail-studio"
echo "Starting Snail Studio server (keep this window open; Ctrl+C to stop)..."
exec python3 server.py
