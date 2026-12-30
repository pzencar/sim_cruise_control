@echo off
rem Builds dist\Sim Cruise Control.exe, or the release zip with --folder. Needs Python 3.10.
setlocal
cd /d "%~dp0"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install --quiet --only-binary :all: --require-hashes -r tools\requirements-build.txt || exit /b 1
.venv\Scripts\python tools\build.py %*
