# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(SPECPATH)
fw_datas = collect_data_files('faster_whisper')

a = Analysis(
    [os.path.join(ROOT, 'siddhi_voice_flow.pyw')],
    pathex=[ROOT],
    binaries=[],
    datas=[
        (os.path.join(ROOT, 'Siddhi_Voice_Flow.ico'), '.'),
        (os.path.join(ROOT, 'assets'), 'assets'),
    ] + fw_datas,
    hiddenimports=[
        'customtkinter',
        'onnxruntime',
        'pystray._win32',
        'paths',
        'config_manager',
        'vad_processor',
        'context_detector',
        'hotkey_manager',
        'stats_manager',
        'studio_dashboard',
        'transcriber',
    ],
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
    name='SiddhiVoiceFlow',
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
    icon=[os.path.join(ROOT, 'Siddhi_Voice_Flow.ico')],
)
