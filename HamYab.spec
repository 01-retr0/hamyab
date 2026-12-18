# PyInstaller recipe. Build with:  pyinstaller HamYab.spec
a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("assets", "assets"), ("localization/fa.json", "localization")],
    excludes=["tkinter", "unittest", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="HamYab",
    icon="assets/icon.ico",
    console=False,   # no black terminal window
    upx=False,       # UPX makes antivirus false positives worse
)
