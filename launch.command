#!/bin/bash
cd "$(dirname "$0")" || exit 1
python3 -c 'import webbrowser,threading,os; threading.Timer(1, lambda:webbrowser.open("http://127.0.0.1:"+os.getenv("PORT","8250")+"/")).start(); import runpy; runpy.run_path("run_local.py",run_name="__main__")'
