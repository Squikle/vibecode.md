@echo off
rem vibecode from this clone (Python 3.10 or later). README, Start here.
rem The switch: else Windows starts a python, git or opencode that lies in the folder one stands in, and that may be a stranger's project.
setlocal
set NoDefaultCurrentDirectoryInExePath=1
python -I -X utf8 "%~dp0start.py" %*
