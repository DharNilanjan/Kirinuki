#!/bin/bash
# Needs: brew install python@3.11 ffmpeg
cd "$(dirname "$0")" || exit 1
[ -d venv ] || python3.11 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt && python core.py && python app.py
