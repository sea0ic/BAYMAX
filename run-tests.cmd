@echo off
rem Run the offline test suite with the project's virtual environment, never the global Python.
rem Pass a module to run only that, e.g.  run-tests.cmd tests.test_routines
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Could not find the virtual environment at "%PY%".
  echo Create it first - see the "Set up" section of README.md.
  exit /b 1
)
if "%~1"=="" (
  "%PY%" -m unittest discover -s tests -t .
) else (
  "%PY%" -m unittest %*
)
