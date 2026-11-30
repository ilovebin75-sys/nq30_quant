#!/bin/bash
export PATH="/Users/dbseo/.local/bin:/Library/Frameworks/Python.framework/Versions/3.15/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "/Users/dbseo/nq30_quant"
"/Library/Frameworks/Python.framework/Versions/3.15/bin/python3" live.py --auto >> "/Users/dbseo/nq30_quant/live.log" 2>&1
