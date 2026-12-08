:; d="$(cd "$(dirname "$0")" && pwd)"; for p in python3 python; do if command -v "$p" >/dev/null 2>&1; then exec "$p" "$d/auto.py" "$@"; fi; done; exit 0
@echo off
rem One launcher for every shell: sh/bash/zsh run the first line, cmd.exe and PowerShell run the rest.
rem Finds Python and hands the hook's stdin to auto.py. No Python: exits quietly, nothing is blocked.
python "%~dp0auto.py" %* 2>nul && exit /b 0
py -3 "%~dp0auto.py" %* 2>nul
exit /b 0
