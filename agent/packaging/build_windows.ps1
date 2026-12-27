# Requires Python 3.11+ and PyInstaller. Install Inno Setup 6 first for the installer.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $MyInvocation.MyCommand.Path)
python -m pip install --disable-pip-version-check --quiet "pyinstaller==6.22.2"
python build_agent.py --target windows
