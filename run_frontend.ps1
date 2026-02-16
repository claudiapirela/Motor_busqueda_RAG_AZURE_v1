# cd "$PSScriptRoot\web_frontend_v1"
# .\.venv\Scripts\Activate.ps1
# python -m http.server 8080 --bind 127.0.0.1

Set-Location -Path (Join-Path $PSScriptRoot "web_frontend_v1")
& "$PSScriptRoot\.venv\Scripts\Activate.ps1"
python -m http.server 8080 --bind 127.0.0.1
