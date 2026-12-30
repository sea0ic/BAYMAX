@echo off
rem Talk to Baymaxz, using the project's virtual environment, never the global Python.
rem Extra arguments are passed through, e.g.  baymaxz.cmd --show-source
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Could not find the virtual environment at "%PY%".
  echo Create it first - see the "Set up" section of README.md.
  exit /b 1
)
"%PY%" -m baymaxz %*
