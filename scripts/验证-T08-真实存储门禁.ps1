[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectName = "ozon-t08-storage-e2e"
$composeFile = Join-Path $PSScriptRoot "..\compose.storage-e2e.yaml"
$backendImage = "ozon-content-factory-backend:t08-storage-e2e"
$frontendImage = "ozon-content-factory-frontend:t08-storage-e2e"
$gateFailed = $false

function New-RuntimeSecret {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace("+", "A").Replace("/", "B")
}

function Assert-CommandAvailable([string]$Name) {
    if ($null -eq (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "T08 storage gate requires command: $Name"
    }
}

function Assert-PortFree([int]$Port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Start()
    }
    catch {
        throw "T08 storage gate requires an unused loopback port"
    }
    finally {
        $listener.Stop()
    }
}

Assert-CommandAvailable "docker"
foreach ($port in @(18080, 18081, 19000)) {
    Assert-PortFree $port
}

$env:STORAGE_E2E_MINIO_USER = "e2e" + (New-RuntimeSecret).Substring(0, 16)
$env:STORAGE_E2E_MINIO_PASSWORD = New-RuntimeSecret
$env:STORAGE_E2E_CONTROL_TOKEN = New-RuntimeSecret
$env:STORAGE_E2E_BACKEND_IMAGE = $backendImage
$env:STORAGE_E2E_FRONTEND_IMAGE = $frontendImage

try {
    & docker compose --project-name $projectName --file $composeFile config --quiet | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "storage compose contract failed" }

    & docker compose --project-name $projectName --file $composeFile up --detach --build --wait --quiet-pull | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "storage isolation stack failed to start" }

    & docker compose --project-name $projectName --file $composeFile run --rm backend `
        uv run pytest `
        /app/tests/storage_e2e/test_minio_bootstrap.py `
        /app/tests/test_storage_e2e_compose_contract.py `
        -q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "storage compose and bootstrap tests failed" }

    & docker run --rm --network host `
        --env STORAGE_E2E_CONTROL_TOKEN `
        --mount "type=tmpfs,destination=/app/test-results" `
        --workdir /app `
        $frontendImage `
        sh -lc 'test "$(node -p "require(\"@playwright/test/package.json\").version")" = "1.62.0" && npm exec -- playwright install --with-deps chromium >/dev/null 2>&1 && npm run test:e2e:storage' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "real Chromium storage behavior gate failed" }
}
catch {
    $gateFailed = $true
}
finally {
    & docker compose --project-name $projectName --file $composeFile down --volumes --remove-orphans | Out-Null
    & docker image rm --force $backendImage $frontendImage 2>$null | Out-Null
    Remove-Item Env:\STORAGE_E2E_MINIO_USER -ErrorAction SilentlyContinue
    Remove-Item Env:\STORAGE_E2E_MINIO_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:\STORAGE_E2E_CONTROL_TOKEN -ErrorAction SilentlyContinue
    Remove-Item Env:\STORAGE_E2E_BACKEND_IMAGE -ErrorAction SilentlyContinue
    Remove-Item Env:\STORAGE_E2E_FRONTEND_IMAGE -ErrorAction SilentlyContinue
}

$residualContainers = & docker ps --all --quiet --filter "label=com.docker.compose.project=$projectName"
$residualNetworks = & docker network ls --quiet --filter "label=com.docker.compose.project=$projectName"
$residualVolumes = & docker volume ls --quiet --filter "label=com.docker.compose.project=$projectName"
& docker image inspect $backendImage *> $null
$backendImageExists = $LASTEXITCODE -eq 0
& docker image inspect $frontendImage *> $null
$frontendImageExists = $LASTEXITCODE -eq 0

if (
    $gateFailed -or
    $residualContainers -or
    $residualNetworks -or
    $residualVolumes -or
    $backendImageExists -or
    $frontendImageExists
) {
    throw "T08 real storage gate or cleanup verification failed"
}

Write-Output "T08_STORAGE_E2E_PASS"
