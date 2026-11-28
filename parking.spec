# -*- mode: python ; coding: utf-8 -*-
# Construit deux programmes dans le même dossier dist\UKAGParking :
#   UKAGParking.exe       : l'application (sans console)
#   NormaliserCodes.exe   : mise à jour des codes-barres et photos (console)
from pathlib import Path

root = Path(SPECPATH)
datas = [
    (str(root / 'logo.png'), '.'),
    (str(root / 'resources' / 'icons'), 'resources/icons'),
    (str(root / 'resources' / 'profil.jpeg'), 'resources'),
    (str(root / 'resources' / 'ukag_bg.png'), 'resources'),
    (str(root / 'resources' / 'config' / 'config.json.template'), 'resources/config'),
]
hiddenimports = ['pymysql._auth', 'cryptography.hazmat.primitives.asymmetric.rsa']
excludes = ['IPython', 'pytest', 'tkinter.test']
icon = str(root / 'build' / 'ukag.ico')

app = Analysis(
    [str(root / 'run.py')], pathex=[str(root)], binaries=[], datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={'matplotlib': {'backends': ['TkAgg', 'Agg']}},
    runtime_hooks=[], excludes=excludes, noarchive=False,
)
codes = Analysis(
    [str(root / 'scripts' / 'normaliser_codes_barres.py')], pathex=[str(root)], binaries=[], datas=[],
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=excludes + ['matplotlib', 'cv2'], noarchive=False,
)

app_exe = EXE(
    PYZ(app.pure), app.scripts, [], exclude_binaries=True, name='UKAGParking',
    debug=False, strip=False, upx=False, console=False, icon=icon,
)
codes_exe = EXE(
    PYZ(codes.pure), codes.scripts, [], exclude_binaries=True, name='NormaliserCodes',
    debug=False, strip=False, upx=False, console=True, icon=icon,
)
coll = COLLECT(
    app_exe, app.binaries, app.datas,
    codes_exe, codes.binaries, codes.datas,
    strip=False, upx=False, name='UKAGParking',
)
