"""Runs the tests and builds the app. build.bat starts it, on your PC and on GitHub.

It makes dist/Sim-Cruise-Control.exe, which is also the file of a release, and dist/SHA256SUMS.txt.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sim_cruise_control import APP_NAME, __version__  # noqa: E402

EXE = "Sim-Cruise-Control"      # without spaces, because GitHub changes them in file names
BUILD = ROOT / "build"
DIST = ROOT / "dist"
LICENCES = BUILD / "licences.txt"
NOTES = ROOT / "docs" / "release-notes" / f"{__version__}.md"

LICENCES_START = f"""{APP_NAME} is free software under the MIT licence, see below. This file also
contains parts of other projects. Their licences follow after it:

- Python {sys.version.split()[0]}, with OpenSSL, bzip2, libffi, Tcl/Tk and Microsoft Distributable Code.
  Python also has parts of zlib, Expat, libmpdec and others, see
  https://docs.python.org/3.10/license.html
- Tk, the window toolkit.
- PyInstaller, which starts the app. Its licence, the GPL, has an exception that allows any use
  of these start files in other programs. A few of its files (the run-time hooks) are under the
  Apache License 2.0, https://www.apache.org/licenses/LICENSE-2.0
  PyInstaller itself: https://pyinstaller.org
"""

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("FileDescription", "Cruise control for driving games"),
      StringStruct("FileVersion", "{version}"),
      StringStruct("InternalName", "{name}"),
      StringStruct("LegalCopyright", "MIT License"),
      StringStruct("OriginalFilename", "{exe}.exe"),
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


def collect_licences():
    """The licence texts that must come with the app. The window shows them."""
    python = Path(sys.base_prefix)
    text = LICENCES_START
    for name, path in ((APP_NAME, ROOT / "LICENSE"), ("Python", python / "LICENSE.txt"),
                       ("Tk", python / "tcl" / "tk8.6" / "license.terms")):
        if not path.is_file():
            sys.exit(f"The licence of {name} is missing: {path}. Use Python from python.org.")
        text += f"\n\n{'=' * 70}\n{name}\n{'=' * 70}\n\n{path.read_text(encoding='utf-8')}"
    LICENCES.write_text(text, encoding="utf-8")


def build_app():
    numbers = tuple(int(part) for part in __version__.split(".")) + (0,)
    info = BUILD / "version_info.txt"
    info.write_text(VERSION_INFO.format(numbers=numbers, version=__version__, name=APP_NAME,
                                        exe=EXE), encoding="utf-8")
    run("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--onefile",
        "--windowed", "--noupx", "--name", EXE, "--version-file", str(info),
        "--add-data", f"{LICENCES}{os.pathsep}.",
        "--paths", "src", "--distpath", str(BUILD / "app"), "--workpath", str(BUILD),
        "--specpath", str(BUILD), "src/sim_cruise_control/__main__.py")


def copy_to_dist():
    """Your settings are next to the .exe in dist/. They are not touched."""
    target = DIST / f"{EXE}.exe"
    DIST.mkdir(exist_ok=True)
    try:
        shutil.copyfile(BUILD / "app" / target.name, target)
    except OSError as problem:
        sys.exit(f"Could not replace {target.relative_to(ROOT)}. Close the app first. {problem}")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (DIST / "SHA256SUMS.txt").write_bytes(f"{digest}  {target.name}\n".encode())
    print(f"{target.relative_to(ROOT)}: version {__version__}, {target.stat().st_size} bytes")
    print(f"SHA256 {digest}")


def main():
    if sys.argv[1:]:
        sys.exit(__doc__)
    # On GitHub: a tag like v1.2.3 must be the version of the app.
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        tag = os.environ.get("GITHUB_REF_NAME")
        if tag != f"v{__version__}":
            sys.exit(f"The tag is {tag}, but the version of the app is {__version__}.")
    if not NOTES.is_file():
        sys.exit(f"Write the release notes first: {NOTES.relative_to(ROOT)}")
    BUILD.mkdir(exist_ok=True)
    collect_licences()
    run("-m", "unittest", "discover", "-s", "tests")
    build_app()
    copy_to_dist()


if __name__ == "__main__":
    main()
