# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Linux standalone binary
# Build: pyinstaller neuroshell/packaging/pyinstaller/linux.spec

block_cipher = None

a = Analysis(
    ['../../../apps/cli/main.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=[
        'neuroshell.adapters.linux.adapter',
        'neuroshell.adapters.linux.shell_bridge',
        'neuroshell.adapters.linux.cron',
        'neuroshell.adapters.linux.systemd',
        'neuroshell.pipeline.parser',
        'neuroshell.pipeline.planner',
        'neuroshell.pipeline.pbac',
        'neuroshell.pipeline.neuropause',
        'neuroshell.pipeline.executor',
        'neuroshell.pipeline.pro',
        'neuroshell.control.pro_engine',
        'neuroshell.control.ilp_engine',
        'neuroshell.governance.ugl',
        'neuroshell.chain.canonical',
        'neuroshell.sdk.adapter',
        'neuroshell.capabilities.filesystem',
        'neuroshell.capabilities.process',
        'neuroshell.capabilities.shell',
        'neuroshell.capabilities.scheduler',
        'neuroshell.capabilities.notifications',
        'neuroshell.capabilities.microsoft',
        'neuroshell.plugins.registry',
        'neuroshell.plugins.filesystem.plugin',
        'neuroshell.plugins.process.plugin',
        'neuroshell.plugins.reminders.plugin',
        'psutil', 'anthropic', 'rich', 'typer', 'structlog',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy', 'pywin32', 'winreg'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas,
    name='neuro',
    debug=False,
    strip=True,
    upx=True,
    console=True,
    target_arch=None,
)
