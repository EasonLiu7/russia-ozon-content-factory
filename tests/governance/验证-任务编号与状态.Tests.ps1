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
        @{ Name = 'missing-plan-type'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-002'; Mutate = {
            param($root, $encoding)
            $planPath = Join-Path $root 'docs/superpowers/plans/P0-S01-T04.md'
            $text = [regex]::Replace(
                [System.IO.File]::ReadAllText($planPath, $encoding),
                '(?m)^type:\s*implementation-plan\r?\n',
                '',
                1
            )
            if ($text -match '(?m)^type:\s*implementation-plan\s*$') {
                throw "Fixture '$planPath' still contains implementation-plan type after mutation."
            }
            [System.IO.File]::WriteAllText($planPath, $text, $encoding)
        } },
        @{ Name = 'unknown-plan-type'; ExpectedExitCode = 1; ExpectedCode = 'TASK-STATE-002'; Mutate = {
            param($root, $encoding)
            $planPath = Join-Path $root 'docs/superpowers/plans/P0-S01-T04.md'
            $text = [System.IO.File]::ReadAllText($planPath, $encoding).Replace('type: implementation-plan', 'type: unknown-plan')
            [System.IO.File]::WriteAllText($planPath, $text, $encoding)
        } },
        @{ Name = 'duplicate-plain-bold-step'; ExpectedExitCode = 1; ExpectedCode = 'TASK-NAME-001'; Mutate = {
            param($root, $encoding)
            $planPath = Join-Path $root 'docs/superpowers/plans/P0-S01-T04.md'
            $text = [System.IO.File]::ReadAllText($planPath, $encoding) + "`n### P0-S01-T04-WP01：测试工作包`n`n**P0-S01-T04-WP01-ST01：首次声明**`n`n**P0-S01-T04-WP01-ST01：重复声明**`n"
            [System.IO.File]::WriteAllText($planPath, $text, $encoding)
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

    $realPlanCase = Join-Path $temporaryRoot 'real-t04-duplicate-plain-bold-step'
    New-Item -ItemType Directory -Force -Path $realPlanCase | Out-Null
    Copy-Item -Recurse -Force (Join-Path $repositoryRoot 'Codex必读') (Join-Path $realPlanCase 'Codex必读')
    New-Item -ItemType Directory -Force -Path (Join-Path $realPlanCase 'docs/superpowers') | Out-Null
    Copy-Item -Recurse -Force (Join-Path $repositoryRoot 'docs/superpowers/plans') (Join-Path $realPlanCase 'docs/superpowers/plans')
    Copy-Item -Recurse -Force (Join-Path $repositoryRoot 'docs/acceptance') (Join-Path $realPlanCase 'docs/acceptance')
    $realT04Path = Join-Path $realPlanCase 'docs/superpowers/plans/2026-07-19-P0-S01-T04-不可变对象存储与预签名上传实施计划.md'
    $realT04Text = [System.IO.File]::ReadAllText($realT04Path, $utf8)
    $plainBoldSteps = [regex]::Matches($realT04Text, '(?m)^[ \t]*\*\*(P0-S01-T04-WP\d{2}-ST\d{2})：.*?\*\*[ \t]*\r?$')
    if ($plainBoldSteps.Count -ne 39) {
        throw "Real T04 plan must contain exactly 39 plain-bold ST declarations, got $($plainBoldSteps.Count)."
    }
    $duplicateStepId = $plainBoldSteps[0].Groups[1].Value
    [System.IO.File]::WriteAllText($realT04Path, ($realT04Text + "`n**${duplicateStepId}：动态重复声明**`n"), $utf8)
    Invoke-ValidatorCase -Name 'real-t04-duplicate-plain-bold-step' -FixturePath $realPlanCase -ExpectedExitCode 1 -ExpectedCode 'TASK-NAME-001'
}
finally {
    if (Test-Path -LiteralPath $temporaryRoot) {
        Remove-Item -LiteralPath $temporaryRoot -Recurse -Force
    }
}

$projectFailures = @()
$registry = Get-Content -LiteralPath (Join-Path $repositoryRoot 'Codex必读/task-registry.yaml') -Raw -Encoding UTF8 | ConvertFrom-Json
$sourcePath = Join-Path $repositoryRoot 'Codex必读/06-当前阶段实施真源.md'
$sourceText = Get-Content -LiteralPath $sourcePath -Raw -Encoding UTF8
$sourceStatus = [regex]::Match($sourceText, '(?m)^status:\s*(.+?)\s*$').Groups[1].Value
$currentTask = @($registry.main_tasks | Where-Object { $_.id -eq $registry.current_main_task_id })[0]
if ($sourceStatus -ne $currentTask.status) {
    $projectFailures += "06 status '$sourceStatus' must equal registry current task status '$($currentTask.status)'."
}
foreach ($task in $registry.main_tasks) {
    $projectionPattern = '(?m)^TASK-STATUS-PROJECTION \| ' + [regex]::Escape($task.id) + ' \| ' + [regex]::Escape($task.status) + '\r?$'
    if ([regex]::Matches($sourceText, $projectionPattern).Count -ne 1) {
        $projectFailures += "06 must contain exactly one canonical projection line for $($task.id)."
    }
}

$expectedParentPlan = 'docs/superpowers/plans/2026-07-18-第一阶段子阶段01-资料接收入库与SKU选择.md'
foreach ($relativePlan in @(
    'docs/superpowers/plans/2026-07-18-P0-S01-T03-单账号认证权限与审计实施计划.md',
    'docs/superpowers/plans/2026-07-19-P0-S01-T04-不可变对象存储与预签名上传实施计划.md'
)) {
    $planText = Get-Content -LiteralPath (Join-Path $repositoryRoot $relativePlan) -Raw -Encoding UTF8
    if ($planText -notmatch ('(?m)^parent_plan:\s*' + [regex]::Escape($expectedParentPlan) + '\s*$')) {
        $projectFailures += "$relativePlan must use a ProjectRoot-relative parent_plan."
    }
    if ($planText -match '(?:本|当前|相应)\s*Task') {
        $projectFailures += "$relativePlan contains an ambiguous Task reference."
    }
}

$storageSpecPath = 'docs/superpowers/specs/2026-07-19-P0-S01-T04-不可变对象存储与预签名上传设计.md'
$storageSpec = Get-Content -LiteralPath (Join-Path $repositoryRoot $storageSpecPath) -Raw -Encoding UTF8
if ($storageSpec -match 'P0-S01-T04-WP06') {
    $projectFailures += 'T04 design spec must reference P0-S01-T06 instead of P0-S01-T04-WP06.'
}
foreach ($relativeSpec in @(
    'docs/superpowers/specs/2026-07-18-P0-S01-T03-单账号认证权限与审计设计.md',
    $storageSpecPath
)) {
    $specText = Get-Content -LiteralPath (Join-Path $repositoryRoot $relativeSpec) -Raw -Encoding UTF8
    if ($specText -match '(?:本|当前|相应)\s*Task') {
        $projectFailures += "$relativeSpec contains an ambiguous Task reference."
    }
}

$architecture = Get-Content -LiteralPath (Join-Path $repositoryRoot 'Codex必读/03-技术架构与目录说明.md') -Raw -Encoding UTF8
if ($architecture -match '(?<!历史旧编号 )Task\s+2') {
    $projectFailures += 'Codex必读/03 contains an active legacy Task 2 label.'
}

$governancePlan = Get-Content -LiteralPath (Join-Path $repositoryRoot 'docs/superpowers/plans/2026-07-20-P0-S01-T04-全局任务编号与状态一致性治理实施计划.md') -Raw -Encoding UTF8
foreach ($step in 1..6) {
    $stepId = 'P0-S01-T04-WP14-ST{0:D2}' -f $step
    if ($governancePlan -notmatch ('(?m)^- \[x\] \*\*' + [regex]::Escape($stepId) + '：')) {
        $projectFailures += "$stepId must be checked."
    }
}
if ($governancePlan -match '(?m)^- \[x\] \*\*P0-S01-T04-WP15-ST') {
    $projectFailures += 'WP15 must remain unchecked.'
}

if ($projectFailures.Count -gt 0) {
    throw ($projectFailures -join [Environment]::NewLine)
}

$candidateCodexHomes = @(
    $env:CODEX_HOME,
    $(if ($env:USERPROFILE) { Join-Path $env:USERPROFILE '.codex' }),
    'D:\Codex\home'
) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique
$installedValidator = $candidateCodexHomes |
    ForEach-Object { Join-Path $_ 'skills/ai-project-standard/scripts/验证-任务编号与状态.ps1' } |
    Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
    Select-Object -First 1
if ($null -eq $installedValidator) {
    throw "Installed v1.2 validator is missing under candidate Codex homes: $($candidateCodexHomes -join ', ')"
}

$projectValidatorBytes = [System.IO.File]::ReadAllBytes($validator)
$installedValidatorBytes = [System.IO.File]::ReadAllBytes($installedValidator)
if ($projectValidatorBytes.Length -ne $installedValidatorBytes.Length -or
    [Convert]::ToBase64String($projectValidatorBytes) -cne [Convert]::ToBase64String($installedValidatorBytes)) {
    throw 'Project validator must be byte-identical to the installed v1.2 template validator.'
}

Invoke-ValidatorCase -Name 'current-project-root' -FixturePath $repositoryRoot -ExpectedExitCode 0 -ExpectedCode $null

Write-Output '17 governance cases and current project root passed'
