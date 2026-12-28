<#
.SYNOPSIS
    Launches Layer 3 (vitrine-ucp :8082 + vitrine-bff :8080) and Layer 4 (Frontend Vite :5173) locally.
#>
param(
    [string]$ProjectId = "commerceagentathonproj"
)

$SrcRoot = Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "..")
$PythonExe = Join-Path $SrcRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $SrcRoot "frontend"

$env:GCP_PROJECT_ID = $ProjectId
$env:GOOGLE_CLOUD_PROJECT = $ProjectId
$env:GCP_REGION = "us-central1"
$env:GOOGLE_CLOUD_LOCATION = "global"
$env:FIRESTORE_DATABASE = "(default)"
$env:UCP_URL = "http://127.0.0.1:8082"
$env:MCP_CATALOG_URL = "http://127.0.0.1:8090/mcp"
$env:MCP_PROMISE_URL = "http://127.0.0.1:8091/mcp"
$env:MCP_COMMERCE_URL = "http://127.0.0.1:8092/mcp"
$env:PYTHONPATH = "$SrcRoot;$SrcRoot\agents\src"

Write-Host "Starting vitrine-ucp (:8082) and vitrine-bff (:8080) against '$ProjectId'..." -ForegroundColor Cyan

$ucp = Start-Process -FilePath $PythonExe -ArgumentList "-m", "uvicorn", "backend.app.ucp.main:app", "--host", "127.0.0.1", "--port", "8082" -WorkingDirectory $SrcRoot -PassThru
$bff = Start-Process -FilePath $PythonExe -ArgumentList "-m", "uvicorn", "backend.app.bff.main:app", "--host", "127.0.0.1", "--port", "8080" -WorkingDirectory $SrcRoot -PassThru

Write-Host "  - vitrine-ucp (PID $($ucp.Id)): http://127.0.0.1:8082/.well-known/ucp" -ForegroundColor Green
Write-Host "  - vitrine-bff (PID $($bff.Id)): http://127.0.0.1:8080/docs" -ForegroundColor Green
Write-Host "`nStarting Frontend Vite dev server at http://localhost:5173 (Ctrl+C to stop)..." -ForegroundColor Yellow

try {
    Push-Location $FrontendDir
    npm run dev
} finally {
    Pop-Location
    foreach ($p in @($ucp, $bff)) {
        if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
}
