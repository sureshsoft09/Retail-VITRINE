<#
.SYNOPSIS
    Launches Layer 1 (3 Live Firestore/BigQuery MCP Servers) and Layer 2 (ADK Web UI) locally.
.DESCRIPTION
    Starts:
      - mcp-catalog  on http://127.0.0.1:8090/mcp
      - mcp-promise  on http://127.0.0.1:8091/mcp
      - mcp-commerce on http://127.0.0.1:8092/mcp
      - adk web      on http://127.0.0.1:8000 (Agents Dir: Src\agents\src\vitrine_agents)
#>
param(
    [string]$ProjectId = "commerceagentathonproj",
    [switch]$McpOnly
)

$SrcRoot = Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "..")
$PythonExe = Join-Path $SrcRoot ".venv\Scripts\python.exe"
$AdkExe = Join-Path $SrcRoot ".venv\Scripts\adk.exe"

$env:GCP_PROJECT_ID = $ProjectId
$env:GOOGLE_CLOUD_PROJECT = $ProjectId
$env:GCP_REGION = "us-central1"
$env:GOOGLE_CLOUD_LOCATION = "global"
$env:FIRESTORE_DATABASE = "(default)"
$env:GOOGLE_GENAI_USE_VERTEXAI = "true"
$env:GOOGLE_API_USE_CLIENT_CERTIFICATE = "false"
$env:PYTHONPATH = "$SrcRoot;$SrcRoot\agents\src"

Write-Host "Starting 3 Live VITRINE MCP Servers against GCP project '$ProjectId'..." -ForegroundColor Cyan

$jobs = @()
$jobs += Start-Process -FilePath $PythonExe -ArgumentList (Join-Path $SrcRoot "mcp-servers\catalog\main.py") -WorkingDirectory $SrcRoot -PassThru
$jobs += Start-Process -FilePath $PythonExe -ArgumentList (Join-Path $SrcRoot "mcp-servers\promise\main.py") -WorkingDirectory $SrcRoot -PassThru
$jobs += Start-Process -FilePath $PythonExe -ArgumentList (Join-Path $SrcRoot "mcp-servers\commerce\main.py") -WorkingDirectory $SrcRoot -PassThru

Write-Host "  - mcp-catalog  (PID $($jobs[0].Id)): http://127.0.0.1:8090/mcp" -ForegroundColor Green
Write-Host "  - mcp-promise  (PID $($jobs[1].Id)): http://127.0.0.1:8091/mcp" -ForegroundColor Green
Write-Host "  - mcp-commerce (PID $($jobs[2].Id)): http://127.0.0.1:8092/mcp" -ForegroundColor Green

Start-Sleep -Seconds 4
& $PythonExe (Join-Path $SrcRoot "tests\smoke_mcp_live.py")

if (-not $McpOnly) {
    Write-Host "`nLaunching ADK Web UI at http://127.0.0.1:8000 (Ctrl+C to stop)..." -ForegroundColor Yellow
    try {
        & $AdkExe web (Join-Path $SrcRoot "agents\src\vitrine_agents") --host 127.0.0.1 --port 8000
    } finally {
        Write-Host "`nStopping local MCP servers..." -ForegroundColor Gray
        foreach ($p in $jobs) {
            if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
        }
    }
}
