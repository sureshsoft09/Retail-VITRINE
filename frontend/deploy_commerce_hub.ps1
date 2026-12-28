# Deploy VitrineUI SPA to Firebase Hosting: https://vitrine-commerce-hub.web.app (commerceagentathonproj)
$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot
try {
    $PROJECT_ID = "commerceagentathonproj"
    $SITE_ID = "vitrine-commerce-hub"
    $env:VITE_BFF_API_URL = "https://vitrine-bff-505809553283.us-central1.run.app"
    $env:VITE_UCP_API_URL = "https://vitrine-ucp-505809553283.us-central1.run.app"
    $env:VITE_DEFAULT_PINCODE = "98101"

    Write-Host "Building VitrineUI for Firebase Hosting ($SITE_ID.web.app)..." -ForegroundColor Cyan
    npm run build
    if ($LASTEXITCODE -ne 0 -or !(Test-Path "build")) {
        throw "Frontend build failed!"
    }

    Write-Host "Deploying to https://$SITE_ID.web.app (project: $PROJECT_ID)..." -ForegroundColor Yellow
    firebase deploy --only "hosting:$SITE_ID" --project $PROJECT_ID --non-interactive
    if ($LASTEXITCODE -ne 0) {
        throw "Firebase deploy failed with exit code $LASTEXITCODE"
    }

    Write-Host "SUCCESS: Live at https://$SITE_ID.web.app" -ForegroundColor Green
} finally {
    Pop-Location
}
