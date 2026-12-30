# Talk to Baymaxz, using the project's virtual environment, never the global Python.
# Extra arguments are passed through, e.g.  .\baymaxz.ps1 --show-source
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Could not find the virtual environment at $python."
    Write-Host "Create it first - see the 'Set up' section of README.md."
    exit 1
}
Set-Location $PSScriptRoot
# Run directly (no pipe) so typing to Baymaxz and reading his replies keep working.
& $python -m baymaxz @args
exit $LASTEXITCODE
