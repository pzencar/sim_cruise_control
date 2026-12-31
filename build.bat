@echo off
rem Runs the tests and builds dist\Sim-Cruise-Control.exe. Needs Python 3.10.
setlocal
cd /d "%~dp0"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install --quiet --only-binary :all: --require-hashes -r tools\requirements-build.txt || exit /b 1
.venv\Scripts\python tools\build.py %*
