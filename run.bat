@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto dependencies
echo Creating WireTrack environment...
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if errorlevel 1 goto failed
:dependencies
set "REQ=requirements.txt"
if /i "%~1"=="--test" set "REQ=requirements-test.txt"
"%PY%" -c "from importlib.metadata import version; from pathlib import Path; import tkinter; files={'requirements.txt','%REQ%'}; assert all(version(pkg)==pin for f in files for line in Path(f).read_text().splitlines() if '==' in line for pkg,pin in [line.split('==')])" >nul 2>&1
if errorlevel 1 (
    "%PY%" -m pip install --disable-pip-version-check -r "%REQ%"
    if errorlevel 1 goto failed
)
if /i "%~1"=="--test" (
    "%PY%" -m unittest -v
) else (
    "%PY%" wiretrack.py
)
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo WireTrack failed. Check Python 3.11+, Tk and the messages above.
popd
if /i not "%~1"=="--test" pause
exit /b 1
