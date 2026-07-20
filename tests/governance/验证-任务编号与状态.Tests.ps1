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

foreach ($case in $cases) {
    $fixturePath = Join-Path $fixturesRoot $case.Name
    $output = & $powerShellHost.Source -NoProfile -ExecutionPolicy Bypass -File $validator -ProjectRoot $fixturePath 2>&1 | Out-String
    $exitCode = $LASTEXITCODE

    if ($exitCode -ne $case.ExpectedExitCode) {
        throw "Fixture '$($case.Name)' expected exit $($case.ExpectedExitCode), got $exitCode. Output: $output"
    }

    if ($null -ne $case.ExpectedCode -and $output -notmatch [regex]::Escape($case.ExpectedCode)) {
        throw "Fixture '$($case.Name)' expected stable code '$($case.ExpectedCode)'. Output: $output"
    }
}

Write-Output '6 governance fixtures passed'
