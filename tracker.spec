# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = [('rules.default.yaml', '.'), ('tracker/web/templates', 'tracker/web/templates'), ('tracker/web/static', 'tracker/web/static')]
datas += collect_data_files('flask')
datas += collect_data_files('psutil')


a = Analysis(
    ['tracker/_run.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=['tracker', 'tracker.backends', 'flask', 'psutil', 'tracker._run', 'tracker.cli', 'tracker.core', 'tracker.web', 'tracker.rules', 'tracker.doctor', 'tracker.notifier', 'tracker.privacy', 'tracker.i18n'],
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
    name='tracker',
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
)
