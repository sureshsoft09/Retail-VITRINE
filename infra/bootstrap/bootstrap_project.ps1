<#
.SYNOPSIS
    Portable One-Command GCP Project Bootstrapper for VITRINE.
.DESCRIPTION
    Provisions all GCP APIs, Service Account & IAM roles, Cloud Storage buckets,
    Firestore Native database, BigQuery dataset & 9 tables, and seeds all
    multi-category products, merchant configs, carrier SLAs, and gate profiles
    into any target GCP project.
.EXAMPLE
    .\bootstrap_project.ps1 -ProjectId "my-new-vitrine-project" -Region "us-central1"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = "us-central1",
    [string]$ServiceAccountName = "vitrine-agent-sa",
    [switch]$ResetData,
    [switch]$SkipDeploy
)

$ErrorActionPreference = "Continue"
$SaEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SrcRoot = Resolve-Path (Join-Path $ScriptDir "..\..")

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " VITRINE Portable GCP Bootstrapper" -ForegroundColor Cyan
Write-Host " Target Project : $ProjectId" -ForegroundColor Cyan
Write-Host " Target Region  : $Region" -ForegroundColor Cyan
Write-Host " Service Account: $SaEmail" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# 1. Set active GCP project
gcloud config set project $ProjectId

# 2. Enable Required GCP APIs
Write-Host "`n[1/6] Enabling GCP APIs..." -ForegroundColor Yellow
gcloud services enable `
    run.googleapis.com `
    aiplatform.googleapis.com `
    bigquery.googleapis.com `
    bigquerystorage.googleapis.com `
    bigqueryconnection.googleapis.com `
    storage.googleapis.com `
    firestore.googleapis.com `
    cloudbuild.googleapis.com `
    artifactregistry.googleapis.com `
    iam.googleapis.com `
    firebase.googleapis.com

# 3. Create Service Account & Bind Least-Privilege Roles
Write-Host "`n[2/6] Configuring Service Account & IAM..." -ForegroundColor Yellow
$saExists = gcloud iam service-accounts list --filter="email:$SaEmail" --format="value(email)"
if (-not $saExists) {
    gcloud iam service-accounts create $ServiceAccountName --display-name="VITRINE Agent & Service Account"
}
$Roles = @(
    "roles/aiplatform.user",
    "roles/bigquery.admin",
    "roles/datastore.user",
    "roles/storage.admin",
    "roles/run.invoker",
    "roles/iam.serviceAccountTokenCreator"
)
foreach ($Role in $Roles) {
    gcloud projects add-iam-policy-binding $ProjectId `
        --member="serviceAccount:$SaEmail" `
        --role="$Role" `
        --quiet | Out-Null
}

# 4. Provision Cloud Storage Buckets & Upload Product Images
Write-Host "`n[3/6] Provisioning Cloud Storage Buckets..." -ForegroundColor Yellow
$Buckets = @(
    "$ProjectId-retail-products",
    "$ProjectId-retail-temp",
    "$ProjectId-retail-outputs",
    "$ProjectId-staging-agents"
)
foreach ($B in $Buckets) {
    $exists = gcloud storage buckets list --project=$ProjectId --filter="name:$B" --format="value(name)" 2>$null
    if (-not $exists) {
        gcloud storage buckets create "gs://$B" --project=$ProjectId --location=$Region --uniform-bucket-level-access
    }
}
$AssetImages = Join-Path $SrcRoot "backend\app\vto\assets\images"
if (Test-Path $AssetImages) {
    Write-Host "Uploading product images to gs://$ProjectId-retail-products/products/ ..." -ForegroundColor Gray
    gcloud storage cp "$AssetImages\*.jpg" "gs://$ProjectId-retail-products/products/" --project=$ProjectId 2>$null
}

# 5. Provision Firestore Native Database
Write-Host "`n[4/6] Ensuring Firestore Native Database..." -ForegroundColor Yellow
$fsExists = gcloud firestore databases list --project=$ProjectId --format="value(name)" 2>$null
if (-not $fsExists) {
    gcloud firestore databases create --project=$ProjectId --location=$Region --type=firestore-native
}

# 6. Apply BigQuery Schema & Seed Firestore + BigQuery Data
Write-Host "`n[5/6] Applying BigQuery Schema & Seeding Multi-Category Data..." -ForegroundColor Yellow
$PythonExe = Join-Path $SrcRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }
$SeedArgs = @((Join-Path $ScriptDir "seed_gcp.py"), "--project", $ProjectId, "--region", $Region)
if ($ResetData) { $SeedArgs += "--reset" }
& $PythonExe @SeedArgs

# 7. Optional Service Deployment Summary
if (-not $SkipDeploy) {
    Write-Host "`n[6/6] Ready for Cloud Run & Firebase Deployment!" -ForegroundColor Green
    Write-Host "  1. Set `$PROJECT_ID = '$ProjectId' in backend\deploy\deploy_bff.ps1 & deploy_ucp.ps1" -ForegroundColor Gray
    Write-Host "  2. Run: cd '$SrcRoot'; .\backend\deploy\deploy_ucp.ps1" -ForegroundColor Gray
    Write-Host "  3. Run: cd '$SrcRoot'; .\backend\deploy\deploy_bff.ps1" -ForegroundColor Gray
    Write-Host "  4. Run: cd '$SrcRoot\frontend'; .\deploy_merchant.ps1" -ForegroundColor Gray
}

Write-Host "`nVITRINE Bootstrap completed for project '$ProjectId'!" -ForegroundColor Green
