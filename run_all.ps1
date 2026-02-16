Set-Location -Path $PSScriptRoot

$backend = Join-Path $PSScriptRoot "run_backend.ps1"
$frontend = Join-Path $PSScriptRoot "run_frontend.ps1"

Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$backend`""
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$frontend`""
