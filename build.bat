@echo off
rem Builds dist\Sim Cruise Control.exe and the release folder. Needs Python 3.10 or newer.
setlocal
cd /d "%~dp0"
set "PYINSTALLER_CONFIG_DIR=%~dp0build\cache"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install --quiet "pip>=21.3" || exit /b 1
.venv\Scripts\python -m pip install --quiet -e ".[build]" || exit /b 1
.venv\Scripts\python -m unittest discover -s tests || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Sim Cruise Control" --paths src --distpath dist --workpath build --specpath build src\sim_cruise_control\__main__.py || exit /b 1

set "VERSION="
for /f %%v in ('.venv\Scripts\python -c "import sim_cruise_control; print(sim_cruise_control.__version__)"') do set "VERSION=%%v"
if not defined VERSION exit /b 1
set "ZIP=Sim-Cruise-Control-%VERSION%.zip"
set "OUT=release\%VERSION%"
if not exist "%OUT%" mkdir "%OUT%"
powershell -NoProfile -Command "$ErrorActionPreference = 'Stop'; Compress-Archive -Force -LiteralPath 'dist\Sim Cruise Control.exe', 'README.md', 'LICENSE', 'games.example.json', 'docs' -DestinationPath '%OUT%\%ZIP%'; $h = (Get-FileHash '%OUT%\%ZIP%' -Algorithm SHA256).Hash.ToLower(); Set-Content -Encoding ascii '%OUT%\SHA256SUMS.txt' ($h + '  %ZIP%')" || exit /b 1
echo Done: "%~dp0%OUT%\%ZIP%"
