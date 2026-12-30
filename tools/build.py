"""Runs the tests and builds the app. build.bat starts it, on your PC and on GitHub.

Without options: one file for your own use, dist/Sim Cruise Control.exe
With --folder:   the release, release/<version>/ with the zip of the app folder and SHA256SUMS.txt
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sim_cruise_control import APP_NAME, __version__  # noqa: E402

BUILD = ROOT / "build"
OUTPUT = BUILD / "app"
MADE = OUTPUT / APP_NAME        # always new, so it never has anybody's settings
EXTRA_FILES = ("README.md", "LICENSE", "games.example.json", "docs/overlay.png")

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("FileDescription", "Cruise control for driving games"),
      StringStruct("FileVersion", "{version}"),
      StringStruct("InternalName", "{name}"),
      StringStruct("LegalCopyright", "MIT License"),
      StringStruct("OriginalFilename", "{name}.exe"),
      StringStruct("ProductName", "{name}"),
      StringStruct("ProductVersion", "{version}")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ]
)
"""


def run(*arguments):
    environment = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONHASHSEED": "1",
                   "PYTHONDONTWRITEBYTECODE": "1",
                   "PYINSTALLER_CONFIG_DIR": str(BUILD / "cache")}
    subprocess.run([sys.executable, *arguments], cwd=ROOT, env=environment, check=True)


def build_app(kind):
    BUILD.mkdir(exist_ok=True)
    numbers = tuple(int(part) for part in __version__.split(".")) + (0,)
    info = BUILD / "version_info.txt"
    info.write_text(VERSION_INFO.format(numbers=numbers, version=__version__, name=APP_NAME),
                    encoding="utf-8")
    run("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", kind,
        "--windowed", "--noupx", "--name", APP_NAME, "--version-file", str(info),
        "--paths", "src", "--distpath", str(OUTPUT), "--workpath", str(BUILD),
        "--specpath", str(BUILD), "src/sim_cruise_control/__main__.py")


def make_release():
    for name in EXTRA_FILES:
        (MADE / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / name, MADE / name)
    folder = ROOT / "release" / __version__
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Sim-Cruise-Control-{__version__}.zip"
    files = sorted(path for path in MADE.rglob("*") if path.is_file())
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(path, path.relative_to(OUTPUT))
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (folder / "SHA256SUMS.txt").write_bytes(f"{digest}  {target.name}\n".encode())
    print(f"{target.relative_to(ROOT)}: {len(files)} files, {target.stat().st_size} bytes")
    print(f"SHA256 {digest}")


def copy_to_dist():
    """Your settings are next to the .exe in dist/. They are not touched."""
    target = ROOT / "dist" / f"{APP_NAME}.exe"
    target.parent.mkdir(exist_ok=True)
    try:
        shutil.copyfile(OUTPUT / target.name, target)
    except OSError as problem:
        sys.exit(f"Could not replace {target.relative_to(ROOT)}. Close the app first. {problem}")
    print(f"{target.relative_to(ROOT)}: version {__version__}, {target.stat().st_size} bytes")


def main():
    if sys.argv[1:] not in ([], ["--folder"]):
        sys.exit(__doc__)
    folder = bool(sys.argv[1:])
    # On GitHub: a tag like v1.2.3 must be the version of the app.
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        tag = os.environ.get("GITHUB_REF_NAME")
        if tag != f"v{__version__}":
            sys.exit(f"The tag is {tag}, but the version of the app is {__version__}.")
    run("-m", "unittest", "discover", "-s", "tests")
    if folder:
        build_app("--onedir")
        make_release()
    else:
        build_app("--onefile")
        copy_to_dist()


if __name__ == "__main__":
    main()
