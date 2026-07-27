[CmdletBinding()]
param(
    [ValidateSet("Local", "Full")]
    [string]$Mode = "Local",
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendRoot = Join-Path $ProjectRoot "backend"
$FrontendRoot = Join-Path $ProjectRoot "frontend"
$MaxChunkBytes = 500 * 1024

function Invoke-Stage {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][scriptblock]$Action
    )
    Write-Output "T09_VERIFY_STAGE=$Name"
    if ($WhatIf) {
        return
    }
    & $Action
    if ($LASTEXITCODE -ne 0) {
        throw "T09 verification stage failed: $Name"
    }
}

function Assert-ChunkBudget {
    $assets = Get-ChildItem -LiteralPath (Join-Path $FrontendRoot "dist/assets") -File -Filter "*.js"
    $oversized = $assets | Where-Object Length -GT $MaxChunkBytes
    if ($oversized) {
        throw "JavaScript chunk exceeds 500 KiB: $($oversized.Name -join ', ')"
    }
}

Push-Location $BackendRoot
try {
    # Command contracts: uv lock --check; ruff check; mypy app
    Invoke-Stage "BACKEND_LOCK" { & uv lock --check }
    Invoke-Stage "BACKEND_RUFF" { & uv run ruff check app tests }
    Invoke-Stage "BACKEND_MYPY" { & uv run mypy app }
    Invoke-Stage "BACKEND_TESTS" {
        & uv run pytest `
            --cov=app/modules/accounts `
            --cov=app/modules/audit `
            --cov=app/modules/storage `
            --cov=app/modules/catalog `
            --cov=app/modules/imports `
            --cov=app/modules/production `
            --cov-branch `
            --cov-report=term-missing `
            --cov-fail-under=90
    }
}
finally {
    Pop-Location
}

Push-Location $FrontendRoot
try {
    # Command contracts: npm ci --no-audit; npm audit --offline --audit-level=high;
    # npm test; npm run lint; npm run build. Windows executes the .cmd shim.
    Invoke-Stage "FRONTEND_INSTALL" { & npm.cmd ci --no-audit }
    Invoke-Stage "FRONTEND_AUDIT" { & npm.cmd audit --offline --audit-level=high }
    Invoke-Stage "FRONTEND_TESTS" { & npm.cmd test -- --run }
    Invoke-Stage "FRONTEND_LINT" { & npm.cmd run lint }
    Invoke-Stage "FRONTEND_BUILD" { & npm.cmd run build }
    Invoke-Stage "FRONTEND_CHUNK_BUDGET" { Assert-ChunkBudget }
}
finally {
    Pop-Location
}

Push-Location $ProjectRoot
try {
    # Command contracts: docker compose; git diff --check
    Invoke-Stage "ALEMBIC_HEADS" { & uv --directory backend run alembic heads }
    Invoke-Stage "ALEMBIC_OFFLINE_SQL" {
        $previousErrorActionPreference = $ErrorActionPreference
        try {
            # Alembic writes informational migration messages to stderr.
            # Windows PowerShell 5.1 must defer native success/failure to LASTEXITCODE.
            $ErrorActionPreference = "Continue"
            & uv --directory backend run alembic upgrade head --sql *> $null
        }
        finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
    }
    Invoke-Stage "COMPOSE_CONFIG" {
        & docker compose --env-file (Join-Path $ProjectRoot ".env.example") config --quiet
    }
    Invoke-Stage "STAGING_COMPOSE_CONFIG" {
        $env:GIT_SHA = (& git rev-parse HEAD).Trim()
        & docker compose -f (Join-Path $ProjectRoot "compose.staging.yaml") config --quiet
    }
    Invoke-Stage "GOVERNANCE" {
        # Locate by stable content because the legacy Chinese filename may be
        # rendered through different code pages on different workstations.
        $validator = Get-ChildItem -LiteralPath (Join-Path $ProjectRoot "scripts") -Filter "*.ps1" |
            Where-Object {
                $_.FullName -ne $PSCommandPath -and
                (Select-String -LiteralPath $_.FullName -SimpleMatch "task-registry.yaml" -Quiet) -and
                (Select-String -LiteralPath $_.FullName -SimpleMatch "status_history" -Quiet)
            } |
            Select-Object -First 1
        if (-not $validator) {
            throw "Governance validator containing task-registry.yaml was not found"
        }
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File `
            $validator.FullName -ProjectRoot $ProjectRoot
    }
    Invoke-Stage "SECRET_SCAN" {
        $tracked = & git grep -n -I -E `
            "BEGIN (RSA|OPENSSH|EC) PRIVATE KEY|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}"
        if ($LASTEXITCODE -eq 0 -and $tracked) {
            throw "High-confidence secret pattern found in tracked files"
        }
        $global:LASTEXITCODE = 0
    }
    Invoke-Stage "DIFF_CHECK" { & git diff --check }
}
finally {
    Pop-Location
}

if ($Mode -eq "Local") {
    Write-Output "T09_VERIFY_SKIP_CLASSIFIED=Hostinger Linux/PostgreSQL/MinIO/Chromium scopes require Full mode; SKIP is never counted as PASS."
}
Write-Output "T09_VERIFY_PASS mode=$Mode dry-run=$WhatIf"
