"""Writes the release tag into config.py before the exe is built."""
import pathlib
import re
import sys

version = sys.argv[1].lstrip("vV")
if not re.fullmatch(r"\d+(\.\d+)*", version):
    sys.exit(f"bad version: {version}")
path = pathlib.Path(__file__).resolve().parent.parent / "config.py"
path.write_text(
    re.sub(r'^VERSION = ".*?"', f'VERSION = "{version}"', path.read_text(encoding="utf-8"),
           flags=re.M),
    encoding="utf-8")
