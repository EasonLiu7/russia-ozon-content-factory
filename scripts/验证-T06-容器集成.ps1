[CmdletBinding()]
param(
    [string]$VpsHost = "root@2.25.72.73",
    [string]$SshPrivateKey = "C:\Users\Administrator\.ssh\ozon_vps_2_25_72_73_ed25519",
    [switch]$KeepFailedResources,
    [switch]$ValidateSafetyOnly,
    [switch]$ValidateNativeTimeoutOnly,
    [switch]$ValidateTerminationFallbackOnly,
    [switch]$ValidateTerminatorTimeoutOnly,
    [switch]$ValidateSnapshotFailureOnly,
    [switch]$ValidateMemberFailureOnly,
    [switch]$ValidateRemoteEncodingOnly,
    [string]$SafetyProbeRemoteDirectory = "",
    [string]$SafetyProbeProject = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$runId = [Guid]::NewGuid().ToString("N").Substring(0, 12)
$expectedPrefix = "ozon-t06-verify-"
$composeProject = if ($SafetyProbeProject) { $SafetyProbeProject } else { "$expectedPrefix$runId" }
$remoteDirectory = if ($SafetyProbeRemoteDirectory) {
    $SafetyProbeRemoteDirectory
} else {
    "/tmp/$expectedPrefix$runId"
}
$databaseName = "ozon_t06_verify_$runId"
$databaseUser = "ozon_verify_$runId"
$minioBucket = "ozon-t06-verify-$runId"
$backendImage = "$composeProject-backend:test"
$temporaryRoot = Join-Path ([IO.Path]::GetTempPath()) "$expectedPrefix$runId"
$archivePath = Join-Path $temporaryRoot "source.tar"
$environmentPath = Join-Path $temporaryRoot "wp08.env"
$composePath = Join-Path $temporaryRoot "wp08-compose.yaml"
$succeeded = $false
$remoteCreated = $false
$primaryError = $null
$cleanupFailed = $false

function Assert-IsolatedTarget {
    param(
        [Parameter(Mandatory = $true)][string]$Directory,
        [Parameter(Mandatory = $true)][string]$Project,
        [Parameter(Mandatory = $true)][string]$RunIdentifier
    )

    $expectedDirectory = "/tmp/ozon-t06-verify-$RunIdentifier"
    $expectedProject = "ozon-t06-verify-$RunIdentifier"
    $broadPaths = @("/", "/root", "/opt", "/srv", "/tmp")
    if (
        $broadPaths -contains $Directory -or
        $Directory -ne $expectedDirectory -or
        $Project -ne $expectedProject -or
        -not $Directory.StartsWith("/tmp/ozon-t06-verify-", [StringComparison]::Ordinal) -or
        -not $Project.StartsWith("ozon-t06-verify-", [StringComparison]::Ordinal)
    ) {
        throw "ISOLATION_GUARD_REJECTED: target must be the exact randomized WP08 test path and project"
    }
}

function Invoke-LoggedNative {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [int[]]$AcceptedExitCodes = @(0),
        [ValidateRange(1, 3600)][int]$WallClockTimeoutSeconds = 300,
        [string]$TerminationExecutable = "taskkill.exe",
        [string[]]$TerminationArguments = @(),
        [ValidateRange(100, 5000)][int]$TerminationTimeoutMilliseconds = 3000,
        [switch]$SimulateSnapshotFailure,
        [switch]$SimulateFirstMemberFailure
    )

    Write-Host "COMMAND_LABEL=$Label"
    $process = $null
    $processTreeMembers = @()
    try {
        $argumentLine = ($Arguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = $Executable
        $startInfo.Arguments = $argumentLine
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "NATIVE_PROCESS_START_FAILED:$Label"
        }
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($WallClockTimeoutSeconds * 1000)) {
            $terminationErrors = New-Object Collections.ArrayList
            $rootMember = New-HeldProcessMember `
                -Process $process `
                -Depth 0 `
                -OwnsProcess $false
            $processTreeMembers = @($rootMember)
            try {
                if ($SimulateSnapshotFailure) {
                    throw "SIMULATED_PROCESS_SNAPSHOT_FAILURE"
                }
                $snapshotResult = Get-NativeProcessTreeMembers -RootMember $rootMember
                $processTreeMembers = @($snapshotResult.Members)
                foreach ($snapshotError in $snapshotResult.Errors) {
                    [void]$terminationErrors.Add($snapshotError)
                }
            } catch {
                [void]$terminationErrors.Add("SNAPSHOT:$($_.Exception.Message)")
            }

            $rootAlive = $false
            try {
                $process.Refresh()
                $rootAlive = -not $process.HasExited
            } catch {
                [void]$terminationErrors.Add("ROOT_REFRESH:$($_.Exception.Message)")
            }
            $taskkillResult = [PSCustomObject]@{ Succeeded = $true; Error = $null }
            if ($rootAlive) {
                $terminationParameters = @{
                    ProcessId = $process.Id
                    Executable = $TerminationExecutable
                    TimeoutMilliseconds = $TerminationTimeoutMilliseconds
                }
                if ($TerminationArguments.Count -gt 0) {
                    $terminationParameters.Arguments = $TerminationArguments
                }
                $taskkillResult = Invoke-BoundedTaskkill @terminationParameters
                if ($null -ne $taskkillResult.Error) {
                    [void]$terminationErrors.Add($taskkillResult.Error)
                }
            }
            Stop-AndVerifyNativeProcessTree `
                -Members $processTreeMembers `
                -Label $Label `
                -ForceKill (-not $taskkillResult.Succeeded) `
                -Errors $terminationErrors `
                -SimulateFirstMemberFailure:$SimulateFirstMemberFailure
            if ($terminationErrors.Count -gt 0) {
                throw "NATIVE_PROCESS_TERMINATION_FAILED:$Label"
            }
            Write-Host "COMMAND_EXIT_CODE=TIMEOUT"
            throw "NATIVE_PROCESS_TIMEOUT:$Label"
        }
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        $standardOutput = $outputTask.Result
        $standardError = $errorTask.Result
        if ($standardOutput) {
            [Console]::Out.Write($standardOutput)
        }
        if ($standardError) {
            [Console]::Error.Write($standardError)
        }
        Write-Host "COMMAND_EXIT_CODE=$exitCode"
        if ($AcceptedExitCodes -notcontains $exitCode) {
            throw "$Label failed with exit code $exitCode"
        }
    } finally {
        foreach ($member in $processTreeMembers) {
            if ($member.OwnsProcess) {
                $member.Process.Dispose()
            }
        }
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
}

function Initialize-NativeProcessSnapshotSupport {
    if ("OzonNativeProcessSnapshot" -as [type]) {
        return
    }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class OzonNativeProcessSnapshot
{
    public const uint TH32CS_SNAPPROCESS = 0x00000002;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct PROCESSENTRY32
    {
        public uint dwSize;
        public uint cntUsage;
        public uint th32ProcessID;
        public UIntPtr th32DefaultHeapID;
        public uint th32ModuleID;
        public uint cntThreads;
        public uint th32ParentProcessID;
        public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public string szExeFile;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint processId);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool Process32First(IntPtr snapshot, ref PROCESSENTRY32 entry);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool Process32Next(IntPtr snapshot, ref PROCESSENTRY32 entry);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool CloseHandle(IntPtr handle);
}
'@
}

function New-HeldProcessMember {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][int]$Depth,
        [Parameter(Mandatory = $true)][bool]$OwnsProcess
    )

    [void]$Process.Handle
    return [PSCustomObject]@{
        Process = $Process
        ProcessId = $Process.Id
        StartTime = $Process.StartTime
        Depth = $Depth
        OwnsProcess = $OwnsProcess
    }
}

function Get-NativeProcessTreeMembers {
    param([Parameter(Mandatory = $true)][PSCustomObject]$RootMember)

    Initialize-NativeProcessSnapshotSupport
    $rootProcessId = [int]$RootMember.ProcessId
    $snapshot = [OzonNativeProcessSnapshot]::CreateToolhelp32Snapshot(
        [OzonNativeProcessSnapshot]::TH32CS_SNAPPROCESS,
        0
    )
    if ($snapshot -eq [IntPtr](-1)) {
        throw "NATIVE_PROCESS_SNAPSHOT_FAILED:$rootProcessId"
    }
    $parents = @{}
    try {
        $entry = New-Object OzonNativeProcessSnapshot+PROCESSENTRY32
        $entry.dwSize = [Runtime.InteropServices.Marshal]::SizeOf($entry)
        if ([OzonNativeProcessSnapshot]::Process32First($snapshot, [ref]$entry)) {
            do {
                $parents[[int]$entry.th32ProcessID] = [int]$entry.th32ParentProcessID
                $entry.dwSize = [Runtime.InteropServices.Marshal]::SizeOf($entry)
            } while ([OzonNativeProcessSnapshot]::Process32Next($snapshot, [ref]$entry))
        } else {
            throw "NATIVE_PROCESS_SNAPSHOT_ENUMERATION_FAILED:$([Runtime.InteropServices.Marshal]::GetLastWin32Error()):$($entry.dwSize)"
        }
    } finally {
        [void][OzonNativeProcessSnapshot]::CloseHandle($snapshot)
    }

    $tree = @([PSCustomObject]@{ ProcessId = $rootProcessId; Depth = 0 })
    foreach ($candidateId in $parents.Keys) {
        if ($candidateId -eq $rootProcessId) {
            continue
        }
        $currentId = [int]$candidateId
        $depth = 0
        $visited = @{}
        while ($parents.ContainsKey($currentId) -and -not $visited.ContainsKey($currentId)) {
            $visited[$currentId] = $true
            $parentId = [int]$parents[$currentId]
            $depth += 1
            if ($parentId -eq $rootProcessId) {
                $tree += [PSCustomObject]@{ ProcessId = [int]$candidateId; Depth = $depth }
                break
            }
            $currentId = $parentId
        }
    }
    $members = New-Object Collections.ArrayList
    $errors = New-Object Collections.ArrayList
    foreach ($descriptor in @($tree | Sort-Object Depth -Descending)) {
        if ($descriptor.ProcessId -eq $rootProcessId) {
            [void]$members.Add($RootMember)
            continue
        }
        $descendant = $null
        try {
            $descendant = [Diagnostics.Process]::GetProcessById([int]$descriptor.ProcessId)
            $member = New-HeldProcessMember `
                -Process $descendant `
                -Depth ([int]$descriptor.Depth) `
                -OwnsProcess $true
            [void]$members.Add($member)
            $descendant = $null
        } catch [ArgumentException] {
            # The descendant exited between the native snapshot and handle capture.
        } catch {
            [void]$errors.Add("HANDLE_CAPTURE:$($descriptor.ProcessId):$($_.Exception.Message)")
        } finally {
            if ($null -ne $descendant) {
                $descendant.Dispose()
            }
        }
    }
    return [PSCustomObject]@{
        Members = @($members)
        Errors = @($errors)
    }
}

function Stop-AndVerifyNativeProcessTree {
    param(
        [Parameter(Mandatory = $true)][object[]]$Members,
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][bool]$ForceKill,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][Collections.ArrayList]$Errors,
        [switch]$SimulateFirstMemberFailure
    )

    $simulated = $false
    foreach ($member in @($Members | Sort-Object Depth -Descending)) {
        $target = $member.Process
        try {
            $target.Refresh()
            if ($ForceKill -or -not $target.WaitForExit(250)) {
                if (-not $target.HasExited) {
                    $target.Kill()
                }
            }
            $exited = $target.WaitForExit(2000)
            if (-not $exited -or -not $target.HasExited) {
                [void]$Errors.Add("MEMBER_STILL_RUNNING:$($member.ProcessId)")
            }
            if ($SimulateFirstMemberFailure -and -not $simulated -and $member.Depth -gt 0) {
                [void]$Errors.Add("SIMULATED_MEMBER_FAILURE:$($member.ProcessId)")
                $simulated = $true
            }
        } catch {
            [void]$Errors.Add("MEMBER:$($member.ProcessId):$($_.Exception.Message)")
        }
    }
}

function Invoke-BoundedTaskkill {
    param(
        [Parameter(Mandatory = $true)][int]$ProcessId,
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [ValidateRange(100, 5000)][int]$TimeoutMilliseconds
    )

    $terminator = $null
    $terminatorStarted = $false
    try {
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = $Executable
        $actualArguments = if ($Arguments.Count -gt 0) {
            $Arguments
        } else {
            @("/PID", [string]$ProcessId, "/T", "/F")
        }
        $startInfo.Arguments = ($actualArguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $terminator = New-Object Diagnostics.Process
        $terminator.StartInfo = $startInfo
        if (-not $terminator.Start()) {
            return [PSCustomObject]@{ Succeeded = $false; Error = $null }
        }
        $terminatorStarted = $true
        $outputTask = $terminator.StandardOutput.ReadToEndAsync()
        $errorTask = $terminator.StandardError.ReadToEndAsync()
        if (-not $terminator.WaitForExit($TimeoutMilliseconds)) {
            try {
                $terminator.Kill()
            } catch {
                # The bounded verification below is authoritative.
            }
            $terminatorExited = $terminator.WaitForExit(1000)
            if (-not $terminatorExited -or -not $terminator.HasExited) {
                return [PSCustomObject]@{
                    Succeeded = $false
                    Error = "NATIVE_PROCESS_TERMINATOR_FAILED:$ProcessId"
                }
            }
            return [PSCustomObject]@{ Succeeded = $false; Error = $null }
        }
        $terminator.WaitForExit()
        [void]$outputTask.Result
        [void]$errorTask.Result
        return [PSCustomObject]@{
            Succeeded = $terminator.ExitCode -eq 0
            Error = $null
        }
    } catch {
        return [PSCustomObject]@{
            Succeeded = $false
            Error = if ($terminatorStarted) {
                "NATIVE_PROCESS_TERMINATOR_FAILED:$ProcessId"
            } else {
                $null
            }
        }
    } finally {
        if ($null -ne $terminator) {
            $terminator.Dispose()
        }
    }
}

function Wait-ProcessAbsent {
    param(
        [Parameter(Mandatory = $true)][int]$TargetProcessId,
        [ValidateRange(100, 5000)][int]$TimeoutMilliseconds
    )

    $stopwatch = [Diagnostics.Stopwatch]::StartNew()
    while ($stopwatch.ElapsedMilliseconds -lt $TimeoutMilliseconds) {
        $target = $null
        try {
            $target = [Diagnostics.Process]::GetProcessById($TargetProcessId)
            if ($target.HasExited) {
                return $true
            }
        } catch [ArgumentException] {
            return $true
        } finally {
            if ($null -ne $target) {
                $target.Dispose()
            }
        }
        Start-Sleep -Milliseconds 50
    }
    return $false
}

function ConvertTo-WindowsProcessArgument {
    param([Parameter(Mandatory = $true)][AllowEmptyString()][string]$Value)

    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') {
        return $Value
    }
    $builder = New-Object Text.StringBuilder
    [void]$builder.Append('"')
    $backslashCount = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq '\') {
            $backslashCount += 1
            continue
        }
        if ($character -eq '"') {
            [void]$builder.Append('\' * (($backslashCount * 2) + 1))
            [void]$builder.Append('"')
        } else {
            [void]$builder.Append('\' * $backslashCount)
            [void]$builder.Append($character)
        }
        $backslashCount = 0
    }
    [void]$builder.Append('\' * ($backslashCount * 2))
    [void]$builder.Append('"')
    return $builder.ToString()
}

function New-BoundedRemoteCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [ValidateRange(1, 1800)][int]$RemoteTimeoutSeconds
    )

    $payload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Command))
    return (
        "printf %s $payload | base64 -d | " +
        "timeout --signal=TERM --kill-after=30s ${RemoteTimeoutSeconds}s sh"
    )
}

function Invoke-Remote {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$Command,
        [ValidateRange(1, 1800)][int]$RemoteTimeoutSeconds = 300,
        [int[]]$AcceptedExitCodes = @(0)
    )

    $boundedCommand = New-BoundedRemoteCommand `
        -Command $Command `
        -RemoteTimeoutSeconds $RemoteTimeoutSeconds
    Invoke-LoggedNative -Label $Label -Executable "ssh.exe" -Arguments @(
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", $SshPrivateKey,
        $VpsHost,
        $boundedCommand
    ) `
        -AcceptedExitCodes $AcceptedExitCodes `
        -WallClockTimeoutSeconds ($RemoteTimeoutSeconds + 45)
}

function Invoke-Compose {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$Arguments,
        [ValidateRange(1, 1800)][int]$RemoteTimeoutSeconds = 300,
        [int[]]$AcceptedExitCodes = @(0)
    )

    $prefix = "cd '$remoteDirectory' && docker compose --env-file .wp08.env " +
        "-p '$composeProject' -f .wp08-compose.yaml"
    Invoke-Remote `
        -Label $Label `
        -Command "$prefix $Arguments" `
        -RemoteTimeoutSeconds $RemoteTimeoutSeconds `
        -AcceptedExitCodes $AcceptedExitCodes
}

function New-RandomHex {
    param([Parameter(Mandatory = $true)][int]$ByteCount)

    $bytes = New-Object byte[] $ByteCount
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    } finally {
        $generator.Dispose()
    }
    return ([BitConverter]::ToString($bytes)).Replace("-", "").ToLowerInvariant()
}

try {
    Assert-IsolatedTarget `
        -Directory $remoteDirectory `
        -Project $composeProject `
        -RunIdentifier $runId

    if ($ValidateSafetyOnly) {
        Write-Host "SAFETY_VALIDATION_PASSED"
        Write-Host "REMOTE_DIRECTORY=$remoteDirectory"
        Write-Host "COMPOSE_PROJECT=$composeProject"
        $succeeded = $true
        return
    }

    if ($ValidateNativeTimeoutOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $probeScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-timeout-parent-$probeId.ps1"
        $childPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-timeout-child-$probeId.pid"
        $childPid = $null
        try {
            [IO.File]::WriteAllText(
                $probeScript,
                @'
param([string]$ChildPidPath)
$child = Start-Job -ScriptBlock {
    param([string]$PidPath)
    [IO.File]::WriteAllText($PidPath, [string]$PID)
    Start-Sleep -Seconds 30
} -ArgumentList $ChildPidPath
$deadline = [DateTime]::UtcNow.AddSeconds(2)
while (-not (Test-Path -LiteralPath $ChildPidPath) -and [DateTime]::UtcNow -lt $deadline) {
    Start-Sleep -Milliseconds 25
}
Write-Output "probe-secret-must-not-leak"
Start-Sleep -Seconds 30
'@,
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-timeout-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $probeScript,
                    $childPidPath
                ) `
                -WallClockTimeoutSeconds 1
        } catch {
            if ($_.Exception.Message -ne "NATIVE_PROCESS_TIMEOUT:native-timeout-probe") {
                throw
            }
            if (-not (Test-Path -LiteralPath $childPidPath -PathType Leaf)) {
                throw "PROCESS_TREE_PID_MISSING"
            }
            $childPid = [int]([IO.File]::ReadAllText($childPidPath).Trim())
            if (-not (Wait-ProcessAbsent -TargetProcessId $childPid -TimeoutMilliseconds 2000)) {
                throw "PROCESS_TREE_TERMINATION_FAILED"
            }
            Write-Host "PROCESS_TREE_TERMINATION_VERIFIED"
            Write-Host "NATIVE_PROCESS_TIMEOUT:native-timeout-probe"
            Write-Host "NATIVE_TIMEOUT_PROBE_PASSED"
            $succeeded = $true
            return
        } finally {
            if ($null -ne $childPid -and -not (Wait-ProcessAbsent -TargetProcessId $childPid -TimeoutMilliseconds 100)) {
                Stop-Process -Id $childPid -Force -ErrorAction SilentlyContinue
            }
            Remove-Item -LiteralPath $probeScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $childPidPath -Force -ErrorAction SilentlyContinue
        }
        throw "native timeout probe unexpectedly completed"
    }

    if ($ValidateTerminationFallbackOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $probeScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-timeout-fallback-$probeId.ps1"
        $parentPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-timeout-fallback-parent-$probeId.pid"
        $childPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-timeout-fallback-child-$probeId.pid"
        $parentPid = $null
        $childPid = $null
        try {
            [IO.File]::WriteAllText(
                $probeScript,
                @'
param([string]$ParentPidPath, [string]$ChildPidPath)
[IO.File]::WriteAllText($ParentPidPath, [string]$PID)
$childStartInfo = New-Object Diagnostics.ProcessStartInfo
$childStartInfo.FileName = "powershell.exe"
$childStartInfo.Arguments = '-NoProfile -Command "Start-Sleep -Seconds 30"'
$childStartInfo.UseShellExecute = $false
$childStartInfo.CreateNoWindow = $true
$child = [Diagnostics.Process]::Start($childStartInfo)
[IO.File]::WriteAllText($ChildPidPath, [string]$child.Id)
Write-Output "probe-secret-must-not-leak"
Start-Sleep -Seconds 30
'@,
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-fallback-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $probeScript,
                    $parentPidPath,
                    $childPidPath
                ) `
                -WallClockTimeoutSeconds 2 `
                -TerminationExecutable "missing-taskkill-$probeId.exe"
        } catch {
            if ($_.Exception.Message -ne "NATIVE_PROCESS_TIMEOUT:native-fallback-probe") {
                throw
            }
            if (
                -not (Test-Path -LiteralPath $parentPidPath -PathType Leaf) -or
                -not (Test-Path -LiteralPath $childPidPath -PathType Leaf)
            ) {
                throw "FALLBACK_PROCESS_TREE_PID_MISSING"
            }
            $parentPid = [int]([IO.File]::ReadAllText($parentPidPath).Trim())
            $childPid = [int]([IO.File]::ReadAllText($childPidPath).Trim())
            $parentAbsent = Wait-ProcessAbsent -TargetProcessId $parentPid -TimeoutMilliseconds 2000
            $childAbsent = Wait-ProcessAbsent -TargetProcessId $childPid -TimeoutMilliseconds 2000
            if (
                -not $parentAbsent -or
                -not $childAbsent
            ) {
                throw "FALLBACK_PROCESS_TREE_TERMINATION_FAILED"
            }
            Write-Host "TASKKILL_FAILURE_SIMULATED"
            Write-Host "FALLBACK_PARENT_PID=$parentPid"
            Write-Host "FALLBACK_CHILD_PID=$childPid"
            Write-Host "FALLBACK_PROCESS_TREE_VERIFIED"
            $succeeded = $true
            return
        } finally {
            foreach ($probePid in @($childPid, $parentPid)) {
                if ($null -ne $probePid -and -not (Wait-ProcessAbsent -TargetProcessId $probePid -TimeoutMilliseconds 100)) {
                    Stop-Process -Id $probePid -Force -ErrorAction SilentlyContinue
                }
            }
            Remove-Item -LiteralPath $probeScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $parentPidPath -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $childPidPath -Force -ErrorAction SilentlyContinue
        }
        throw "native fallback probe unexpectedly completed"
    }

    if ($ValidateTerminatorTimeoutOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $targetScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-terminator-target-$probeId.ps1"
        $terminatorScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-terminator-hang-$probeId.ps1"
        $terminatorPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-terminator-$probeId.pid"
        $terminatorPid = $null
        try {
            [IO.File]::WriteAllText(
                $targetScript,
                'Write-Output "probe-secret-must-not-leak"; Start-Sleep -Seconds 30',
                [Text.UTF8Encoding]::new($false)
            )
            [IO.File]::WriteAllText(
                $terminatorScript,
                @'
param([string]$TerminatorPidPath)
[IO.File]::WriteAllText($TerminatorPidPath, [string]$PID)
Start-Sleep -Seconds 30
'@,
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-terminator-timeout-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $targetScript
                ) `
                -WallClockTimeoutSeconds 1 `
                -TerminationExecutable "powershell.exe" `
                -TerminationArguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $terminatorScript,
                    $terminatorPidPath
                ) `
                -TerminationTimeoutMilliseconds 500
        } catch {
            if ($_.Exception.Message -ne "NATIVE_PROCESS_TIMEOUT:native-terminator-timeout-probe") {
                throw
            }
            if (-not (Test-Path -LiteralPath $terminatorPidPath -PathType Leaf)) {
                throw "TERMINATOR_PID_MISSING"
            }
            $terminatorPid = [int]([IO.File]::ReadAllText($terminatorPidPath).Trim())
            if (-not (Wait-ProcessAbsent -TargetProcessId $terminatorPid -TimeoutMilliseconds 2000)) {
                throw "NATIVE_PROCESS_TERMINATOR_FAILED:native-terminator-timeout-probe"
            }
            Write-Host "TASKKILL_TERMINATOR_TIMEOUT_SIMULATED"
            Write-Host "TERMINATOR_PID=$terminatorPid"
            Write-Host "TASKKILL_TERMINATOR_EXIT_VERIFIED"
            $succeeded = $true
            return
        } finally {
            if ($null -ne $terminatorPid -and -not (Wait-ProcessAbsent -TargetProcessId $terminatorPid -TimeoutMilliseconds 100)) {
                Stop-Process -Id $terminatorPid -Force -ErrorAction SilentlyContinue
            }
            Remove-Item -LiteralPath $targetScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $terminatorScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $terminatorPidPath -Force -ErrorAction SilentlyContinue
        }
        throw "native terminator timeout probe unexpectedly completed"
    }

    if ($ValidateSnapshotFailureOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $probeScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-snapshot-failure-$probeId.ps1"
        $rootPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-snapshot-failure-$probeId.pid"
        $rootPid = $null
        try {
            [IO.File]::WriteAllText(
                $probeScript,
                @'
param([string]$RootPidPath)
[IO.File]::WriteAllText($RootPidPath, [string]$PID)
Write-Output "probe-secret-must-not-leak"
Start-Sleep -Seconds 30
'@,
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-snapshot-failure-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $probeScript,
                    $rootPidPath
                ) `
                -WallClockTimeoutSeconds 1 `
                -TerminationExecutable "missing-taskkill-$probeId.exe" `
                -SimulateSnapshotFailure
        } catch {
            if ($_.Exception.Message -ne "NATIVE_PROCESS_TERMINATION_FAILED:native-snapshot-failure-probe") {
                throw
            }
            if (-not (Test-Path -LiteralPath $rootPidPath -PathType Leaf)) {
                throw "SNAPSHOT_FAILURE_ROOT_PID_MISSING"
            }
            $rootPid = [int]([IO.File]::ReadAllText($rootPidPath).Trim())
            if (-not (Wait-ProcessAbsent -TargetProcessId $rootPid -TimeoutMilliseconds 2000)) {
                throw "SNAPSHOT_FAILURE_ROOT_STILL_RUNNING"
            }
            Write-Host "SNAPSHOT_FAILURE_RECORDED"
            Write-Host "SNAPSHOT_FAILURE_ROOT_PID=$rootPid"
            Write-Host "SNAPSHOT_FAILURE_ROOT_TERMINATED"
            $succeeded = $true
            return
        } finally {
            if ($null -ne $rootPid -and -not (Wait-ProcessAbsent -TargetProcessId $rootPid -TimeoutMilliseconds 100)) {
                Stop-Process -Id $rootPid -Force -ErrorAction SilentlyContinue
            }
            Remove-Item -LiteralPath $probeScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $rootPidPath -Force -ErrorAction SilentlyContinue
        }
        throw "native snapshot failure probe unexpectedly completed"
    }

    if ($ValidateMemberFailureOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $probeScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-member-failure-$probeId.ps1"
        $parentPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-member-parent-$probeId.pid"
        $childPidPath = Join-Path ([IO.Path]::GetTempPath()) "ozon-member-child-$probeId.pid"
        $parentPid = $null
        $childPid = $null
        try {
            [IO.File]::WriteAllText(
                $probeScript,
                @'
param([string]$ParentPidPath, [string]$ChildPidPath)
[IO.File]::WriteAllText($ParentPidPath, [string]$PID)
$childStartInfo = New-Object Diagnostics.ProcessStartInfo
$childStartInfo.FileName = "powershell.exe"
$childStartInfo.Arguments = '-NoProfile -Command "Start-Sleep -Seconds 30"'
$childStartInfo.UseShellExecute = $false
$childStartInfo.CreateNoWindow = $true
$child = [Diagnostics.Process]::Start($childStartInfo)
[IO.File]::WriteAllText($ChildPidPath, [string]$child.Id)
Write-Output "probe-secret-must-not-leak"
Start-Sleep -Seconds 30
'@,
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-member-failure-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $probeScript,
                    $parentPidPath,
                    $childPidPath
                ) `
                -WallClockTimeoutSeconds 2 `
                -TerminationExecutable "missing-taskkill-$probeId.exe" `
                -SimulateFirstMemberFailure
        } catch {
            if ($_.Exception.Message -ne "NATIVE_PROCESS_TERMINATION_FAILED:native-member-failure-probe") {
                throw
            }
            if (
                -not (Test-Path -LiteralPath $parentPidPath -PathType Leaf) -or
                -not (Test-Path -LiteralPath $childPidPath -PathType Leaf)
            ) {
                throw "MEMBER_FAILURE_PROCESS_TREE_PID_MISSING"
            }
            $parentPid = [int]([IO.File]::ReadAllText($parentPidPath).Trim())
            $childPid = [int]([IO.File]::ReadAllText($childPidPath).Trim())
            if (
                -not (Wait-ProcessAbsent -TargetProcessId $parentPid -TimeoutMilliseconds 2000) -or
                -not (Wait-ProcessAbsent -TargetProcessId $childPid -TimeoutMilliseconds 2000)
            ) {
                throw "MEMBER_FAILURE_PROCESS_TREE_STILL_RUNNING"
            }
            Write-Host "MEMBER_FAILURE_RECORDED"
            Write-Host "MEMBER_FAILURE_PARENT_PID=$parentPid"
            Write-Host "MEMBER_FAILURE_CHILD_PID=$childPid"
            Write-Host "MEMBER_FAILURE_REMAINING_TREE_TERMINATED"
            $succeeded = $true
            return
        } finally {
            foreach ($probePid in @($childPid, $parentPid)) {
                if ($null -ne $probePid -and -not (Wait-ProcessAbsent -TargetProcessId $probePid -TimeoutMilliseconds 100)) {
                    Stop-Process -Id $probePid -Force -ErrorAction SilentlyContinue
                }
            }
            Remove-Item -LiteralPath $probeScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $parentPidPath -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $childPidPath -Force -ErrorAction SilentlyContinue
        }
        throw "native member failure probe unexpectedly completed"
    }

    if ($ValidateRemoteEncodingOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $probeScript = Join-Path ([IO.Path]::GetTempPath()) "ozon-argv-$probeId.ps1"
        $probeResult = Join-Path ([IO.Path]::GetTempPath()) "ozon-argv-$probeId.txt"
        $originalCommand = "printf `"%s`" '中文 | nested `"quotes`"'"
        $boundedCommand = New-BoundedRemoteCommand `
            -Command $originalCommand `
            -RemoteTimeoutSeconds 17
        try {
            [IO.File]::WriteAllText(
                $probeScript,
                'param([string]$OutputPath,[string]$Captured)' + [Environment]::NewLine +
                    '[IO.File]::WriteAllText($OutputPath,$Captured,[Text.UTF8Encoding]::new($false))',
                [Text.UTF8Encoding]::new($false)
            )
            Invoke-LoggedNative `
                -Label "native-argv-roundtrip-probe" `
                -Executable "powershell.exe" `
                -Arguments @(
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    $probeScript,
                    $probeResult,
                    $boundedCommand
                ) `
                -WallClockTimeoutSeconds 5
            $captured = [IO.File]::ReadAllText($probeResult, [Text.Encoding]::UTF8)
            if ($captured -ne $boundedCommand) {
                throw "REMOTE_COMMAND_NATIVE_ARGV_MISMATCH"
            }
            if ($boundedCommand -notmatch '^printf %s ([A-Za-z0-9+/=]+) \| base64 -d \|') {
                throw "REMOTE_COMMAND_PAYLOAD_MISSING"
            }
            $decoded = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Matches[1]))
            if ($decoded -ne $originalCommand) {
                throw "REMOTE_COMMAND_BASE64_ROUNDTRIP_MISMATCH"
            }
            Write-Host "REMOTE_COMMAND_ROUNDTRIP_PASSED"
            $succeeded = $true
            return
        } finally {
            Remove-Item -LiteralPath $probeScript -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $probeResult -Force -ErrorAction SilentlyContinue
        }
    }

    if (-not (Test-Path -LiteralPath $SshPrivateKey -PathType Leaf)) {
        throw "SSH private key file was not found"
    }
    if (-not (Test-Path -LiteralPath (Join-Path $repositoryRoot ".git"))) {
        throw "The script must run from the isolated Git worktree"
    }
    if (Test-Path -LiteralPath (Join-Path $repositoryRoot ".env")) {
        Write-Host "LOCAL_ENV_PRESENT_BUT_NOT_READ=true"
    }

    New-Item -ItemType Directory -Path $temporaryRoot | Out-Null
    $postgresPassword = New-RandomHex -ByteCount 24
    $minioUser = "verify$runId"
    $minioPassword = New-RandomHex -ByteCount 24

    Push-Location $repositoryRoot
    try {
        Invoke-LoggedNative -Label "git-archive-tracked-head" -Executable "git.exe" -Arguments @(
            "archive",
            "--format=tar",
            "--output=$archivePath",
            "HEAD"
        )
    } finally {
        Pop-Location
    }

    $environmentLines = @(
        "POSTGRES_DB=$databaseName",
        "POSTGRES_USER=$databaseUser",
        "POSTGRES_PASSWORD=$postgresPassword",
        "DATABASE_URL=postgresql+psycopg://${databaseUser}:${postgresPassword}@postgres:5432/$databaseName",
        "MIGRATION_TEST_DATABASE_URL=postgresql+psycopg://${databaseUser}:${postgresPassword}@postgres:5432/$databaseName",
        "MIGRATION_TEST_DATABASE_IDENTITY=${databaseName}:${databaseUser}",
        "ALLOW_DESTRUCTIVE_POSTGRES_TESTS=1",
        "REDIS_URL=redis://redis:6379/0",
        "APP_ENV=test",
        "APP_ORIGIN=http://127.0.0.1:5173",
        "SESSION_TTL_SECONDS=43200",
        "SESSION_COOKIE_SECURE=false",
        "TRUSTED_PROXY_CIDRS=",
        "S3_ENDPOINT_URL=http://minio:9000",
        "S3_BUCKET=$minioBucket",
        "S3_REGION=us-east-1",
        "S3_ACCESS_KEY_ID=$minioUser",
        "S3_SECRET_ACCESS_KEY=$minioPassword",
        "RUN_MINIO_CAPABILITY_TEST=true",
        "IMPORT_TASK_SOFT_TIME_LIMIT_SECONDS=240",
        "IMPORT_TASK_TIME_LIMIT_SECONDS=300",
        "IMPORT_PROCESSING_LEASE_SECONDS=360",
        "IMPORT_OUTBOX_LEASE_SECONDS=60",
        "IMPORT_OUTBOX_BATCH_SIZE=10",
        "BACKEND_IMAGE=$backendImage"
    )
    [IO.File]::WriteAllLines($environmentPath, $environmentLines, [Text.UTF8Encoding]::new($false))

    $composeDocument = @'
services:
  postgres:
    image: postgres:16.9-alpine
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    tmpfs:
      - /var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB"]
      interval: 3s
      timeout: 3s
      retries: 30
    mem_limit: 768m
    cpus: 0.75

  redis:
    image: redis:7.4.2-alpine
    command: ["redis-server", "--save", "", "--appendonly", "no"]
    tmpfs:
      - /data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 3s
      timeout: 3s
      retries: 30
    mem_limit: 256m
    cpus: 0.40

  minio:
    image: minio/minio:RELEASE.2025-04-22T22-12-26Z
    command: server /data
    environment:
      MINIO_ROOT_USER: ${S3_ACCESS_KEY_ID}
      MINIO_ROOT_PASSWORD: ${S3_SECRET_ACCESS_KEY}
    tmpfs:
      - /data
    healthcheck:
      test: ["CMD", "mc", "ready", "local"]
      interval: 3s
      timeout: 3s
      retries: 30
    mem_limit: 512m
    cpus: 0.50

  backend:
    image: ${BACKEND_IMAGE}
    build:
      context: ./backend
      target: test
    command: ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
    env_file: .wp08.env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      minio:
        condition: service_healthy
    mem_limit: 768m
    cpus: 0.60

  worker:
    image: ${BACKEND_IMAGE}
    command: ["uv", "run", "celery", "--app", "app.celery_app:celery_app", "worker", "--loglevel=INFO", "--queues", "imports", "--concurrency", "1"]
    env_file: .wp08.env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      minio:
        condition: service_healthy
    mem_limit: 768m
    cpus: 0.60

  scheduler:
    image: ${BACKEND_IMAGE}
    command: ["uv", "run", "celery", "--app", "app.celery_app:celery_app", "beat", "--loglevel=INFO"]
    env_file: .wp08.env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      minio:
        condition: service_healthy
    mem_limit: 384m
    cpus: 0.30

  test-runner:
    image: ${BACKEND_IMAGE}
    env_file: .wp08.env
    volumes:
      - ./.wp08-state:/state
    profiles: ["tools"]
    mem_limit: 1024m
    cpus: 0.75
'@
    [IO.File]::WriteAllText($composePath, $composeDocument, [Text.UTF8Encoding]::new($false))

    $remoteCreated = $true
    Invoke-Remote -Label "create-exact-remote-directory" -RemoteTimeoutSeconds 60 -Command (
        "test ! -e '$remoteDirectory' && install -d -m 700 '$remoteDirectory'"
    )
    Invoke-LoggedNative -Label "upload-tracked-source" -Executable "scp.exe" -Arguments @(
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", $SshPrivateKey,
        $archivePath,
        "${VpsHost}:$remoteDirectory/source.tar"
    )
    Invoke-LoggedNative -Label "upload-temporary-environment" -Executable "scp.exe" -Arguments @(
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", $SshPrivateKey,
        $environmentPath,
        "${VpsHost}:$remoteDirectory/.wp08.env"
    )
    Invoke-LoggedNative -Label "upload-isolated-compose" -Executable "scp.exe" -Arguments @(
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", $SshPrivateKey,
        $composePath,
        "${VpsHost}:$remoteDirectory/.wp08-compose.yaml"
    )
    Invoke-Remote -Label "extract-and-lock-test-files" -RemoteTimeoutSeconds 120 -Command (
        "cd '$remoteDirectory' && chmod 600 .wp08.env && " +
        "tar -xf source.tar && rm -f source.tar && install -d -m 700 .wp08-state"
    )

    Invoke-Remote -Label "docker-versions" -RemoteTimeoutSeconds 60 -Command "docker version --format '{{.Server.Version}}' && docker compose version"
    Invoke-Compose -Label "compose-static-validation" -Arguments "config --quiet"
    Invoke-Compose -Label "build-backend-test-image-serial" -RemoteTimeoutSeconds 1200 -Arguments "build --pull backend"
    Invoke-Compose -Label "start-isolated-dependencies" -RemoteTimeoutSeconds 300 -Arguments "up -d --wait postgres redis minio"

    $focusedTests = "run --rm test-runner uv run pytest -q -p no:cacheprovider " +
        "--import-mode=importlib -rs " +
        "tests/imports tests/catalog tests/storage tests/migrations"
    Invoke-Compose -Label "focused-postgresql-minio-test-suite" -RemoteTimeoutSeconds 1200 -Arguments $focusedTests
    Invoke-Compose -Label "migrate-current-head" -RemoteTimeoutSeconds 300 -Arguments "run --rm test-runner uv run alembic upgrade head"
    Invoke-Compose -Label "start-api-worker-scheduler" -RemoteTimeoutSeconds 300 -Arguments "up -d --wait backend worker scheduler"
    Invoke-Compose -Label "api-health" -Arguments (
        "exec -T backend uv run python -c " +
        "'from urllib.request import urlopen; assert urlopen(""http://127.0.0.1:8000/api/v1/health"", timeout=10).status == 200'"
    )

    Invoke-Compose -Label "pause-scheduler-before-broker-fault" -Arguments "stop scheduler"
    Invoke-Compose -Label "seed-broker-recovery-job" -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_seed_broker_recovery_job as f; f(""/state/wp08.json"")'"
    )
    Invoke-Compose -Label "pause-redis" -Arguments "stop redis"
    Invoke-Compose -Label "dispatch-while-redis-down" -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_dispatch_while_broker_is_down as f; f(""/state/wp08.json"")'"
    )
    Invoke-Compose -Label "restore-redis" -Arguments "up -d --wait redis"
    Invoke-Compose -Label "restore-beat" -Arguments "up -d scheduler"
    Invoke-Compose -Label "wait-beat-worker-compensation" -RemoteTimeoutSeconds 180 -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_wait_for_broker_recovery as f; f(""/state/wp08.json"", 120)'"
    )

    Invoke-Compose -Label "pause-scheduler-before-crash-injection" -Arguments "stop scheduler"
    Invoke-Compose -Label "inject-post-catalog-crash" -RemoteTimeoutSeconds 180 -AcceptedExitCodes @(91) -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_seed_post_catalog_crash as f; f(""/state/wp08.json"")'"
    )
    Write-Host "EXPECTED_CRASH_EXIT_CODE=91"
    Invoke-Remote -Label "bounded-lease-expiry-wait" -RemoteTimeoutSeconds 15 -Command "sleep 6"
    Invoke-Compose -Label "send-same-task-id-twice" -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_send_duplicate_crash_messages as f; f(""/state/wp08.json"")'"
    )
    Invoke-Compose -Label "wait-crash-recovery" -RemoteTimeoutSeconds 180 -Arguments (
        "run --rm test-runner uv run python -c " +
        "'from tests.imports.test_worker import live_wait_for_crash_recovery as f; f(""/state/wp08.json"", 120)'"
    )
    Invoke-Compose -Label "restore-scheduler-after-fault-gates" -Arguments "up -d scheduler"

    Invoke-Compose -Label "postgres-version" -Arguments "exec -T postgres postgres --version"
    Invoke-Compose -Label "redis-version" -Arguments "exec -T redis redis-server --version"
    Invoke-Compose -Label "minio-version" -Arguments "exec -T minio minio --version"
    Invoke-Compose -Label "celery-version" -Arguments "exec -T worker uv run celery --version"
    $succeeded = $true
    Write-Host "WP08_CONTAINER_INTEGRATION_PASSED"
    Write-Host "COMPOSE_PROJECT=$composeProject"
    Write-Host "DATABASE_NAME=$databaseName"
    Write-Host "MINIO_BUCKET=$minioBucket"
} catch {
    $primaryError = $_
    $succeeded = $false
    Write-Warning "WP08 primary execution failed: $($_.Exception.Message)"
} finally {
    try {
        if (Test-Path -LiteralPath $environmentPath) {
            Remove-Item -LiteralPath $environmentPath -Force
        }
    } catch {
        $cleanupFailed = $true
        Write-Warning "Local credential cleanup failed: $($_.Exception.Message)"
    }
    try {
        if (Test-Path -LiteralPath $temporaryRoot) {
            Remove-Item -LiteralPath $temporaryRoot -Recurse -Force
        }
    } catch {
        $cleanupFailed = $true
        Write-Warning "Local temporary directory cleanup failed: $($_.Exception.Message)"
    }

    if ($remoteCreated) {
        if (-not $succeeded -and $KeepFailedResources) {
            Write-Warning "KEEP_FAILED_RESOURCES enabled"
            Write-Warning "REMOTE_DIRECTORY=$remoteDirectory"
            Write-Warning "COMPOSE_PROJECT=$composeProject"
            Write-Warning (
                "CLEANUP_COMMAND=cd '$remoteDirectory' && docker compose --env-file " +
                ".wp08.env -p '$composeProject' -f .wp08-compose.yaml down " +
                "--volumes --remove-orphans --rmi local"
            )
        } else {
            try {
                Assert-IsolatedTarget `
                    -Directory $remoteDirectory `
                    -Project $composeProject `
                    -RunIdentifier $runId
                Invoke-Remote -Label "verify-compose-project-label-before-cleanup" -Command (
                    "cd '$remoteDirectory' && " +
                    "docker ps -a --filter 'label=com.docker.compose.project=$composeProject' " +
                    "--format '{{.Label ""com.docker.compose.project""}}' | " +
                    "awk 'NF && `$0 != ""$composeProject"" { exit 41 }'"
                )
            } catch {
                $cleanupFailed = $true
                Write-Warning "Project label verification failed: $($_.Exception.Message)"
            }

            $composeCleanupSucceeded = $false
            try {
                Invoke-Compose `
                    -Label "cleanup-exact-compose-project" `
                    -RemoteTimeoutSeconds 180 `
                    -Arguments "down --volumes --remove-orphans --rmi local"
                $composeCleanupSucceeded = $true
            } catch {
                $cleanupFailed = $true
                Write-Warning "Compose cleanup failed; exact-label fallback will continue: $($_.Exception.Message)"
            }

            if (-not $composeCleanupSucceeded) {
                try {
                    Invoke-Remote -Label "fallback-remove-project-containers" -RemoteTimeoutSeconds 120 -Command (
                        "docker ps -aq --filter 'label=com.docker.compose.project=$composeProject' " +
                        "| xargs -r docker rm -f"
                    )
                } catch {
                    $cleanupFailed = $true
                    Write-Warning "Container fallback cleanup failed: $($_.Exception.Message)"
                }
                try {
                    Invoke-Remote -Label "fallback-remove-project-volumes" -RemoteTimeoutSeconds 120 -Command (
                        "docker volume ls -q --filter 'label=com.docker.compose.project=$composeProject' " +
                        "| xargs -r docker volume rm -f"
                    )
                } catch {
                    $cleanupFailed = $true
                    Write-Warning "Volume fallback cleanup failed: $($_.Exception.Message)"
                }
                try {
                    Invoke-Remote -Label "fallback-remove-project-networks" -RemoteTimeoutSeconds 120 -Command (
                        "docker network ls -q --filter 'label=com.docker.compose.project=$composeProject' " +
                        "| xargs -r docker network rm"
                    )
                } catch {
                    $cleanupFailed = $true
                    Write-Warning "Network fallback cleanup failed: $($_.Exception.Message)"
                }
            }
            try {
                Invoke-Remote -Label "remove-exact-random-backend-image" -RemoteTimeoutSeconds 120 -Command (
                    "if docker image inspect '$backendImage' >/dev/null 2>&1; " +
                    "then docker image rm -f '$backendImage'; fi"
                )
            } catch {
                $cleanupFailed = $true
                Write-Warning "Exact image cleanup failed: $($_.Exception.Message)"
            }

            try {
                Invoke-Remote -Label "delete-exact-random-directory" -Command (
                    "test '$remoteDirectory' = '/tmp/$expectedPrefix$runId' && " +
                    "test `"$(basename '$remoteDirectory')`" = '$expectedPrefix$runId' && " +
                    "rm -rf -- '$remoteDirectory'"
                )
            } catch {
                $cleanupFailed = $true
                Write-Warning "Exact random directory cleanup failed: $($_.Exception.Message)"
            }
            if (-not $cleanupFailed) {
                Write-Host "CLEANUP_VERIFIED=true"
            }
        }
    }
}

if ($cleanupFailed) {
    $succeeded = $false
}
if ($null -ne $primaryError -or -not $succeeded) {
    exit 1
}
