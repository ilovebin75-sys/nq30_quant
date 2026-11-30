#!/bin/bash
export PATH="/Users/dbseo/.local/bin:/Library/Frameworks/Python.framework/Versions/3.15/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "/Users/dbseo/nq30_quant"
"/Library/Frameworks/Python.framework/Versions/3.15/bin/python3" morning_report.py --send >> "/Users/dbseo/nq30_quant/morning.log" 2>&1
