# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules, collect_all

hiddenimports = []
hiddenimports += collect_submodules('core')
hiddenimports += collect_submodules('gui')

# coincurve (hızlı secp256k1): varsa gömülür; yoksa uygulama saf Python'a düşer (yine çalışır).
cc_binaries, cc_datas = [], []
try:
    cc_datas, cc_binaries, cc_hidden = collect_all('coincurve')[:3]
    hiddenimports += cc_hidden + ['cffi', '_cffi_backend']
except Exception:
    pass


a = Analysis(
    ['app.py'],
    pathex=['.'],
    binaries=cc_binaries,
    datas=[('assets/icon.ico', 'assets'), ('assets/ctb-raw-bytes.ttf', 'assets'),
           ('assets/ctb-raw-bytes-LICENSE.txt', 'assets')] + cc_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='CryptoToolbox',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets\\icon.ico'],
)
