# cd "$PSScriptRoot"
# .\.venv\Scripts\Activate.ps1
# python -m src.local_rag.api_server

Set-Location -Path $PSScriptRoot
& "$PSScriptRoot\.venv\Scripts\Activate.ps1"
python -m src.local_rag.api_server
