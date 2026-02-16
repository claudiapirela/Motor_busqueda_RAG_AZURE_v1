# src/tests/run_tests.ps1
# Ejecuta: pipeline -> build_index -> tests (ACL/RAG) y guarda logs con timestamp.
# Importante:
# - Este script se auto-ubica en la raíz del proyecto (donde existe la carpeta "src")
# - Corrige problemas típicos de "No module named src" por directorio incorrecto
# - Permite modo "limpio" (sin LLM) o modo demo (con respuesta natural)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# --- 0) Consola en UTF-8 para no romper acentos en logs ---
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'

# --- 1) Encuentra la raíz del repo (donde exista la carpeta "src") ---
function Find-ProjectRoot([string]$startDir) {
    $p = (Resolve-Path $startDir).Path
    while ($true) {
        if (Test-Path (Join-Path $p "src")) { return $p }
        $parent = Split-Path $p -Parent
        if ($parent -eq $p) { throw "No se encontró la carpeta 'src' hacia arriba desde: $startDir" }
        $p = $parent
    }
}

$projectRoot = Find-ProjectRoot $PSScriptRoot
Set-Location $projectRoot

Write-Host "Project root: $projectRoot" -ForegroundColor Green

# --- 2) Carpeta de logs (queda junto al script) ---
$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"

# --- 3) Flags de ejecución (AJUSTA AQUÍ) ---
$Reindex = $true      # true = corre pipeline + build_index antes de tests
$UseLLM  = $true      # true = ver respuesta natural; false = tests "limpios" (sin LLM)

$llmFlag = ""
if (-not $UseLLM) { $llmFlag = " --no-llm" }

# --- 4) Runner con log por test ---
function Run-Test([string]$name, [string]$cmd) {
    $logPath = Join-Path $logDir "${ts}_${name}.log"

    Write-Host "`n==================== $name ====================" -ForegroundColor Cyan
    Write-Host $cmd -ForegroundColor Yellow

    # Forzamos codepage UTF-8 al ejecutar vía cmd para evitar 'CÃ³mo' en consola/log
    $full = "chcp 65001 >NUL & $cmd"

    cmd /c $full 2>&1 | Tee-Object -FilePath $logPath
    Write-Host "Log: $logPath" -ForegroundColor Green
}

# --- 5) Re-index si corresponde ---
if ($Reindex) {
    Run-Test "00_pipeline"     "python -m src.pipeline"
    Run-Test "01_build_index"  "python -m src.local_faiss.build_index"
}

# --- 6) Tests RAG (con o sin LLM) ---
# Portal del empleado
Run-Test "A1_portal_ok"     "python -m src.local_rag.rag_query -q ""Cómo adjuntar un justificante"" --groups G_GENERAL --area ""Portal del empleado""$llmFlag --debug"
Run-Test "A2_portal_denied" "python -m src.local_rag.rag_query -q ""Cómo adjuntar un justificante"" --groups G_SST     --area ""Portal del empleado""$llmFlag --debug"

# Administración CieP3
Run-Test "B1_admin_ok"      "python -m src.local_rag.rag_query -q ""Cómo añadir un firmante""        --groups G_SST     --area ""Administración CieP3""$llmFlag --debug"
Run-Test "B2_admin_denied"  "python -m src.local_rag.rag_query -q ""Cómo añadir un firmante""        --groups G_GENERAL --area ""Administración CieP3""$llmFlag --debug"

Write-Host "`nDONE" -ForegroundColor Green

