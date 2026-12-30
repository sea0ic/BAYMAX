# Run the offline test suite with the project's virtual environment, never the global Python.
# Pass a module to run only that, e.g.  .\run-tests.ps1 tests.test_routines
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Could not find the virtual environment at $python."
    Write-Host "Create it first - see the 'Set up' section of README.md."
    exit 1
}
Set-Location $PSScriptRoot
# unittest writes its dots and the final OK to stderr; converting each line to plain text
# prints it normally instead of as PowerShell red "errors". $LASTEXITCODE still holds python's result.
function Show-Line {
    process {
        if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }
    }
}
if ($args.Count -eq 0) {
    & $python -m unittest discover -s tests -t . 2>&1 | Show-Line
} else {
    & $python -m unittest @args 2>&1 | Show-Line
}
exit $LASTEXITCODE
