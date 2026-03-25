# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Windows standalone binary

block_cipher = None

a = Analysis(
    ['../../../apps/cli/main.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=[
        'neuroshell.adapters.windows.adapter',
        'neuroshell.adapters.windows.powershell_bridge',
        'neuroshell.adapters.windows.scheduler',
        'neuroshell.pipeline.parser',
        'neuroshell.pipeline.planner',
        'neuroshell.pipeline.pbac',
        'neuroshell.pipeline.neuropause',
        'neuroshell.pipeline.executor',
        'neuroshell.pipeline.pro',
        'neuroshell.capabilities.filesystem',
        'neuroshell.capabilities.process',
        'neuroshell.capabilities.shell',
        'neuroshell.capabilities.scheduler',
        'neuroshell.capabilities.notifications',
        'neuroshell.plugins.registry',
        'neuroshell.plugins.filesystem.plugin',
        'neuroshell.plugins.process.plugin',
        'neuroshell.plugins.reminders.plugin',
        'psutil', 'anthropic', 'rich', 'typer',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas,
    name='neuro',
    debug=False,
    strip=False,
    upx=True,
    console=True,
    icon=None,
)
