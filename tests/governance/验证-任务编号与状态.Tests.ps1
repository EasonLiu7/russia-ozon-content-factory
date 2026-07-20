[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$validator = Join-Path $repositoryRoot 'scripts/验证-任务编号与状态.ps1'
$fixturesRoot = Join-Path $PSScriptRoot 'fixtures'
$powerShellHost = Get-Command pwsh -ErrorAction SilentlyContinue
if ($null -eq $powerShellHost) {
    $powerShellHost = Get-Command powershell -ErrorAction Stop
}
$cases = @(
    @{ Name = 'legacy-nested-task'; ExpectedExitCode = 1; ExpectedCode = 'TASK-NAME-001' },
    @{ Name = 'duplicate-id'; ExpectedExitCode = 1; ExpectedCode = 'TASK-ID-002' },
    @{ Name = 'invalid-parent'; ExpectedExitCode = 1; ExpectedCode = 'TASK-ID-003' },
    @{ Name = 'unknown-status'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-001' },
    @{ Name = 'invalid-transition'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-004' },
    @{ Name = 'valid-project'; ExpectedExitCode = 0; ExpectedCode = $null }
)

function Invoke-ValidatorCase {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$FixturePath,
        [Parameter(Mandatory = $true)][int]$ExpectedExitCode,
        [AllowNull()][string]$ExpectedCode
    )

    $output = & $powerShellHost.Source -NoProfile -ExecutionPolicy Bypass -File $validator -ProjectRoot $fixturePath 2>&1 | Out-String
    $exitCode = $LASTEXITCODE

    if ($exitCode -ne $ExpectedExitCode) {
        throw "Fixture '$Name' expected exit $ExpectedExitCode, got $exitCode. Output: $output"
    }

    if ($null -ne $ExpectedCode -and $output -notmatch [regex]::Escape($ExpectedCode)) {
        throw "Fixture '$Name' expected stable code '$ExpectedCode'. Output: $output"
    }
}

foreach ($case in $cases) {
    Invoke-ValidatorCase -Name $case.Name -FixturePath (Join-Path $fixturesRoot $case.Name) -ExpectedExitCode $case.ExpectedExitCode -ExpectedCode $case.ExpectedCode
}

$temporaryRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('governance-fixtures-' + [Guid]::NewGuid().ToString('N'))
$temporaryProject = Join-Path $temporaryRoot 'project'
$utf8 = New-Object System.Text.UTF8Encoding($false)

try {
    New-Item -ItemType Directory -Force -Path $temporaryRoot | Out-Null
    Copy-Item -Recurse -Force (Join-Path $fixturesRoot 'valid-project') $temporaryProject

    $dynamicCases = @(
        @{ Name = 'path-escape'; ExpectedExitCode = 1; ExpectedCode = 'TASK-PATH-001'; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('"plan_path": "docs/superpowers/plans/P0-S01-T04.md"', '"plan_path": "../escaped-plan.md"')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
            $escapedPlan = Join-Path (Split-Path $root -Parent) 'escaped-plan.md'
            [System.IO.File]::WriteAllText($escapedPlan, "---`nstage_id: P0-S01`nmain_task_id: P0-S01-T04`nstatus: 已验证待验收`nstatus_updated_at: 2026-07-20T06:00:00Z`n---", $encoding)
        } },
        @{ Name = 'non-iso-timestamp'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-004'; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('2026-07-20T05:00:00Z', '2026-7-20T05:00:00Z')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
        } },
        @{ Name = 'missing-frontmatter'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-002'; Mutate = {
            param($root, $encoding)
            [System.IO.File]::WriteAllText((Join-Path $root 'docs/superpowers/plans/P0-S01-T04.md'), '# 无 frontmatter', $encoding)
        } },
        @{ Name = 'dangling-current-main-task'; ExpectedExitCode = 1; ExpectedCode = 'TASK-ID-003'; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('"current_main_task_id": "P0-S01-T04"', '"current_main_task_id": "P0-S01-T99"')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
        } },
        @{ Name = 'cross-stage-current-main-task'; ExpectedExitCode = 1; ExpectedCode = 'TASK-ID-003'; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('"current_main_task_id": "P0-S01-T04"', '"current_main_task_id": "P0-S02-T04"')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
        } },
        @{ Name = 'blocked-restoration'; ExpectedExitCode = 0; ExpectedCode = $null; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('{ "from": "已批准待实施", "to": "实施中", "at": "2026-07-20T03:00:00Z" },', '{ "from": "已批准待实施", "to": "实施中", "at": "2026-07-20T03:00:00Z" }, { "from": "实施中", "to": "已阻塞", "previous_status": "实施中", "at": "2026-07-20T03:15:00Z" }, { "from": "已阻塞", "to": "实施中", "at": "2026-07-20T03:30:00Z" },')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
        } },
        @{ Name = 'terminal-rollback'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-004'; Mutate = {
            param($root, $encoding)
            $registryPath = Join-Path $root 'Codex必读/task-registry.yaml'
            $text = [System.IO.File]::ReadAllText($registryPath, $encoding).Replace('"status": "已验证待验收"', '"status": "实施中"').Replace('{ "from": "已实施待验证", "to": "已验证待验收", "at": "2026-07-20T05:00:00Z" }', '{ "from": "已实施待验证", "to": "已验证待验收", "at": "2026-07-20T05:00:00Z" }, { "from": "已验证待验收", "to": "已验收", "at": "2026-07-20T05:30:00Z" }, { "from": "已验收", "to": "实施中", "at": "2026-07-20T06:00:00Z" }')
            [System.IO.File]::WriteAllText($registryPath, $text, $encoding)
        } }
    )

    foreach ($case in $dynamicCases) {
        $caseProject = Join-Path $temporaryRoot $case.Name
        Copy-Item -Recurse -Force $temporaryProject $caseProject
        & $case.Mutate $caseProject $utf8
        Invoke-ValidatorCase -Name $case.Name -FixturePath $caseProject -ExpectedExitCode $case.ExpectedExitCode -ExpectedCode $case.ExpectedCode
    }
}
finally {
    if (Test-Path -LiteralPath $temporaryRoot) {
        Remove-Item -LiteralPath $temporaryRoot -Recurse -Force
    }
}

$installedValidator = 'C:\Users\1\.codex\skills\ai-project-standard\scripts\验证-任务编号与状态.ps1'
if (-not (Test-Path -LiteralPath $installedValidator -PathType Leaf)) {
    throw "Installed v1.2 validator is missing: $installedValidator"
}

$projectValidatorBytes = [System.IO.File]::ReadAllBytes($validator)
$installedValidatorBytes = [System.IO.File]::ReadAllBytes($installedValidator)
if ($projectValidatorBytes.Length -ne $installedValidatorBytes.Length -or
    [Convert]::ToBase64String($projectValidatorBytes) -cne [Convert]::ToBase64String($installedValidatorBytes)) {
    throw 'Project validator must be byte-identical to the installed v1.2 template validator.'
}

Invoke-ValidatorCase -Name 'current-project-root' -FixturePath $repositoryRoot -ExpectedExitCode 0 -ExpectedCode $null

Write-Output '13 governance fixtures and current project root passed'
