[CmdletBinding()]
param(
    [string]$VpsHost = "root@2.25.72.73",
    [string]$SshPrivateKey = "C:\Users\Administrator\.ssh\ozon_vps_2_25_72_73_ed25519",
    [switch]$KeepFailedResources,
    [switch]$ValidateSafetyOnly,
    [switch]$ValidateNativeTimeoutOnly,
    [switch]$ValidateExecutableWhitelistOnly,
    [switch]$ValidateWhitelistExitCodeOnly,
    [switch]$ValidateSshUploadGuardOnly,
    [switch]$ValidateSshStdinRemoteCommandOnly,
    [switch]$ValidateCleanupCommandOnly,
    [switch]$ValidateSshUploadStreamOnly,
    [switch]$ValidateSshUploadTimeoutOnly,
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
        [Parameter(Mandatory = $true)]
        [ValidateSet("git.exe", "ssh.exe")]
        [string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [int[]]$AcceptedExitCodes = @(0),
        [ValidateRange(1, 3600)][int]$WallClockTimeoutSeconds = 300
    )

    Write-Host "COMMAND_LABEL=$Label"
    $process = $null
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
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($WallClockTimeoutSeconds * 1000)) {
            try {
                if (-not $process.HasExited) {
                    $process.Kill()
                }
            } catch {
                # The bounded verification below is authoritative.
            }
            $terminated = $process.WaitForExit(2000)
            if (-not $terminated -or -not $process.HasExited) {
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
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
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

function Invoke-InternalPowerShellProbe {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [ValidateRange(1, 10)][int]$WallClockTimeoutSeconds
    )

    $process = $null
    try {
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = "powershell.exe"
        $startInfo.Arguments = ($Arguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "INTERNAL_PROBE_START_FAILED:$Label"
        }
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($WallClockTimeoutSeconds * 1000)) {
            try {
                if (-not $process.HasExited) {
                    $process.Kill()
                }
            } catch {
                # The bounded verification below is authoritative.
            }
            $terminated = $process.WaitForExit(2000)
            if (-not $terminated -or -not $process.HasExited) {
                throw "INTERNAL_PROBE_TERMINATION_FAILED:$Label"
            }
            throw "INTERNAL_PROBE_TIMEOUT:$Label"
        }
        $process.WaitForExit()
        $standardOutput = $outputTask.Result
        $standardError = $errorTask.Result
        if ($standardOutput) {
            [Console]::Out.Write($standardOutput)
        }
        if ($standardError) {
            [Console]::Error.Write($standardError)
        }
        if ($process.ExitCode -ne 0) {
            throw "INTERNAL_PROBE_EXIT_FAILED:${Label}:$($process.ExitCode)"
        }
    } finally {
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
}

function Get-RemainingDeadlineMilliseconds {
    param(
        [Parameter(Mandatory = $true)][DateTime]$Deadline
    )

    $remaining = [Math]::Floor(($Deadline - [DateTime]::UtcNow).TotalMilliseconds)
    if ($remaining -lt 1) {
        return 0
    }
    return [int][Math]::Min($remaining, [int]::MaxValue)
}

function Stop-HeldProcessAtDeadline {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][string]$FailureLabel
    )

    try {
        if (-not $Process.HasExited) {
            $Process.Kill()
        }
    } catch {
        # The bounded verification below is authoritative.
    }
    $terminated = $Process.WaitForExit(2000)
    if (-not $terminated -or -not $Process.HasExited) {
        throw "NATIVE_PROCESS_TERMINATION_FAILED:$FailureLabel"
    }
}

function Complete-SshUploadCopyTask {
    param(
        [Parameter(Mandatory = $true)][Threading.Tasks.Task]$CopyTask,
        [Parameter(Mandatory = $true)][string]$Label
    )

    $completed = $false
    try {
        $completed = $CopyTask.Wait(2000)
    } catch {
        [void]$CopyTask.Exception
        $completed = $CopyTask.IsCompleted
    }
    if (-not $completed -or -not $CopyTask.IsCompleted) {
        throw "SSH_UPLOAD_COPY_TERMINATION_FAILED:$Label"
    }
    try {
        [void]$CopyTask.GetAwaiter().GetResult()
    } catch {
        [void]$CopyTask.Exception
    }
    if ($CopyTask.IsFaulted) {
        return "faulted"
    }
    if ($CopyTask.IsCanceled) {
        return "canceled"
    }
    return "completed"
}

function Complete-SshUploadReadTask {
    param(
        [Parameter(Mandatory = $true)][Threading.Tasks.Task]$ReadTask,
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)]
        [ValidateSet("stdout", "stderr")]
        [string]$StreamName
    )

    $completed = $false
    try {
        $completed = $ReadTask.Wait(2000)
    } catch {
        [void]$ReadTask.Exception
        $completed = $ReadTask.IsCompleted
    }
    if (-not $completed -or -not $ReadTask.IsCompleted) {
        throw "SSH_UPLOAD_READ_TASK_TERMINATION_FAILED:${Label}:${StreamName}"
    }
    try {
        [void]$ReadTask.GetAwaiter().GetResult()
    } catch {
        [void]$ReadTask.Exception
    }
    if ($ReadTask.IsFaulted) {
        return "faulted"
    }
    if ($ReadTask.IsCanceled) {
        return "canceled"
    }
    return "completed"
}

function Get-SshUploadRemoteCommand {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet(
            "upload-tracked-source",
            "upload-temporary-environment",
            "upload-isolated-compose"
        )]
        [string]$Label
    )

    Assert-IsolatedTarget `
        -Directory $remoteDirectory `
        -Project $composeProject `
        -RunIdentifier $runId
    $remoteCommand = switch ($Label) {
        "upload-tracked-source" {
            "umask 077; dd bs=1 skip=3 status=none > '$remoteDirectory/source.tar'"
        }
        "upload-temporary-environment" {
            "umask 077; dd bs=1 skip=3 status=none > '$remoteDirectory/.wp08.env'"
        }
        "upload-isolated-compose" {
            "umask 077; dd bs=1 skip=3 status=none > '$remoteDirectory/.wp08-compose.yaml'"
        }
    }
    return $remoteCommand
}

function Invoke-SshUpload {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet(
            "upload-tracked-source",
            "upload-temporary-environment",
            "upload-isolated-compose"
        )]
        [string]$Label,
        [Parameter(Mandatory = $true)][string]$Source,
        [ValidateRange(46, 3600)][int]$WallClockTimeoutSeconds = 300
    )

    $remoteCommand = Get-SshUploadRemoteCommand -Label $Label
    $boundedCommand = New-BoundedStdinRemoteCommand `
        -Command $remoteCommand `
        -RemoteTimeoutSeconds ($WallClockTimeoutSeconds - 45)
    $sshArguments = @(
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", $SshPrivateKey,
        $VpsHost,
        $boundedCommand
    )

    Write-Host "COMMAND_LABEL=$Label"
    $process = $null
    $processStarted = $false
    $sourceStream = $null
    $copyTask = $null
    $outputTask = $null
    $errorTask = $null
    $standardInputClosed = $false
    $deferredError = $null
    $cleanupErrors = New-Object Collections.ArrayList
    $finalizationErrors = New-Object Collections.ArrayList
    $deadline = [DateTime]::UtcNow.AddSeconds($WallClockTimeoutSeconds)
    try {
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = "ssh.exe"
        $startInfo.Arguments = ($sshArguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardInput = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "NATIVE_PROCESS_START_FAILED:$Label"
        }
        $processStarted = $true
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        $transportPreamble = [byte[]](0xEF, 0xBB, 0xBF)
        $process.StandardInput.BaseStream.Write(
            $transportPreamble,
            0,
            $transportPreamble.Length
        )
        $sourceStream = [IO.File]::OpenRead($Source)
        $copyTask = $sourceStream.CopyToAsync($process.StandardInput.BaseStream)
        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        if ($remaining -eq 0) {
            throw "SSH_UPLOAD_DEADLINE_EXCEEDED:$Label"
        }
        $copyWaitTasks = [Threading.Tasks.Task[]]@(
            $copyTask,
            [Threading.Tasks.Task]::Delay($remaining)
        )
        $completedCopyTask = [Threading.Tasks.Task]::WhenAny(
            $copyWaitTasks
        ).GetAwaiter().GetResult()
        if (-not [Object]::ReferenceEquals($completedCopyTask, $copyTask)) {
            throw "SSH_UPLOAD_DEADLINE_EXCEEDED:$Label"
        }
        [void]$copyTask.GetAwaiter().GetResult()
        $process.StandardInput.Close()
        $standardInputClosed = $true

        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        if ($remaining -eq 0 -or -not $process.WaitForExit($remaining)) {
            throw "SSH_UPLOAD_DEADLINE_EXCEEDED:$Label"
        }
        $process.WaitForExit()
        $standardOutput = $outputTask.Result
        $standardError = $errorTask.Result
        if ($standardOutput) {
            [Console]::Out.Write($standardOutput)
        }
        if ($standardError) {
            [Console]::Error.Write($standardError)
        }
        Write-Host "COMMAND_EXIT_CODE=$($process.ExitCode)"
        if ($process.ExitCode -ne 0) {
            throw "$Label failed with exit code $($process.ExitCode)"
        }
    } catch {
        $deferredError = $_
        if ($processStarted) {
            try {
                Stop-HeldProcessAtDeadline -Process $process -FailureLabel $Label
            } catch {
                [void]$cleanupErrors.Add($_.Exception.Message)
            }
        }
        if ($null -ne $copyTask) {
            try {
                $copyTerminationStatus = Complete-SshUploadCopyTask `
                    -CopyTask $copyTask `
                    -Label $Label
                [void]$copyTerminationStatus
            } catch {
                [void]$cleanupErrors.Add($_.Exception.Message)
            }
        }
        foreach (
            $readTaskDescriptor in @(
                [PSCustomObject]@{
                    Task = $outputTask
                    Name = "stdout"
                },
                [PSCustomObject]@{
                    Task = $errorTask
                    Name = "stderr"
                }
            )
        ) {
            if ($null -ne $readTaskDescriptor.Task) {
                try {
                    $readTerminationStatus = Complete-SshUploadReadTask `
                        -ReadTask $readTaskDescriptor.Task `
                        -Label $Label `
                        -StreamName $readTaskDescriptor.Name
                    [void]$readTerminationStatus
                } catch {
                    [void]$cleanupErrors.Add($_.Exception.Message)
                }
            }
        }
    } finally {
        if ($processStarted -and -not $standardInputClosed) {
            try {
                $process.StandardInput.Close()
            } catch {
                [void]$finalizationErrors.Add(
                    "STDIN_CLOSE:$($_.Exception.Message)"
                )
            }
        }
        if ($null -ne $sourceStream) {
            try {
                $sourceStream.Dispose()
            } catch {
                [void]$finalizationErrors.Add(
                    "SOURCE_DISPOSE:$($_.Exception.Message)"
                )
            }
        }
        if ($null -ne $process) {
            try {
                $process.Dispose()
            } catch {
                [void]$finalizationErrors.Add(
                    "PROCESS_DISPOSE:$($_.Exception.Message)"
                )
            }
        }
    }

    if ($null -ne $deferredError) {
        $isTimeout = (
            $deferredError.Exception.Message -eq
            "SSH_UPLOAD_DEADLINE_EXCEEDED:$Label"
        )
        $primaryMessage = if ($isTimeout) {
            "NATIVE_PROCESS_TIMEOUT:$Label"
        } else {
            $deferredError.Exception.Message
        }
        $allClosureErrors = @($cleanupErrors) + @($finalizationErrors)
        if ($allClosureErrors.Count -gt 0) {
            throw (
                "$primaryMessage|PRIMARY_ERROR_ID=" +
                "$($deferredError.FullyQualifiedErrorId)|" +
                "SSH_UPLOAD_CLOSURE_ERRORS=" +
                ($allClosureErrors -join "|")
            )
        }
        if ($isTimeout) {
            Write-Host "COMMAND_EXIT_CODE=TIMEOUT"
            throw $primaryMessage
        }
        throw $deferredError
    }
    if ($finalizationErrors.Count -gt 0) {
        throw (
            "SSH_UPLOAD_FINALIZATION_FAILED:${Label}:" +
            ($finalizationErrors -join "|")
        )
    }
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

function New-BoundedStdinRemoteCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [ValidateRange(1, 1800)][int]$RemoteTimeoutSeconds
    )

    $payload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Command))
    return (
        "exec timeout --signal=TERM --kill-after=30s " +
        "${RemoteTimeoutSeconds}s sh -c " +
        '"$(printf %s ' + $payload + ' | base64 -d)"'
    )
}

function New-ExactRemoteDirectoryCleanupCommand {
    Assert-IsolatedTarget `
        -Directory $remoteDirectory `
        -Project $composeProject `
        -RunIdentifier $runId
    $expectedDirectory = "/tmp/$expectedPrefix$runId"
    return (
        "test '$remoteDirectory' = '$expectedDirectory' && " +
        "case '$remoteDirectory' in " +
        "'$expectedDirectory') rm -rf -- '$remoteDirectory' ;; " +
        "*) exit 64 ;; esac"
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
    $localWallClockTimeout = $RemoteTimeoutSeconds + 45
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
        -WallClockTimeoutSeconds $localWallClockTimeout
}

function Invoke-InternalGitShProbe {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [byte[]]$InputBytes = @(),
        [ValidateRange(1, 10)][int]$WallClockTimeoutSeconds = 5
    )

    $gitExecutable = (Get-Command git.exe -ErrorAction Stop).Source
    $gitParent = Split-Path $gitExecutable -Parent
    $gitRootCandidates = @(
        (Split-Path $gitParent -Parent),
        (Split-Path (Split-Path $gitParent -Parent) -Parent)
    )
    $shellExecutable = $null
    foreach ($gitRootCandidate in $gitRootCandidates) {
        $candidate = Join-Path $gitRootCandidate "usr\bin\sh.exe"
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $shellExecutable = $candidate
            break
        }
    }
    if ($null -eq $shellExecutable) {
        throw "INTERNAL_GIT_SH_NOT_FOUND"
    }
    $shellDirectory = (Split-Path $shellExecutable -Parent) -replace '\\', '/'
    if ($shellDirectory -match '^([A-Za-z]):(.*)$') {
        $shellDirectory = (
            "/" + $Matches[1].ToLowerInvariant() + $Matches[2]
        )
    }
    $validationFunctions = (
        'base64() { if test "$1" = "-d"; then ' +
        'basenc --base64 -d; else basenc --base64 "$@"; fi; }; ' +
        'timeout() { shift 3; "$@"; }; '
    )
    $commandWithPath = (
        "PATH='$shellDirectory':`$PATH; export PATH; " +
        $validationFunctions +
        $Command
    )

    $process = $null
    try {
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = $shellExecutable
        $startInfo.Arguments = (@("-c", $commandWithPath) | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardInput = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "INTERNAL_GIT_SH_START_FAILED"
        }
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        if ($InputBytes.Length -gt 0) {
            $process.StandardInput.BaseStream.Write(
                $InputBytes,
                0,
                $InputBytes.Length
            )
        }
        $process.StandardInput.Close()
        if (-not $process.WaitForExit($WallClockTimeoutSeconds * 1000)) {
            Stop-HeldProcessAtDeadline `
                -Process $process `
                -FailureLabel "internal-git-sh-probe"
            throw "INTERNAL_GIT_SH_TIMEOUT"
        }
        $process.WaitForExit()
        return [PSCustomObject]@{
            ExitCode = $process.ExitCode
            StandardOutput = $outputTask.Result
            StandardError = $errorTask.Result
        }
    } finally {
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
}

function Invoke-InternalBinaryStdinProbe {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$OutputPath,
        [ValidateRange(0, 255)][int]$ExitCode,
        [ValidateRange(1, 10)][int]$WallClockTimeoutSeconds
    )

    $process = $null
    $processStarted = $false
    $sourceStream = $null
    $copyTask = $null
    $standardInputClosed = $false
    $probeScriptPath = Join-Path (
        [IO.Path]::GetTempPath()
    ) "ozon-binary-stdin-probe-$([Guid]::NewGuid().ToString('N')).ps1"
    $deadline = [DateTime]::UtcNow.AddSeconds($WallClockTimeoutSeconds)
    try {
        [IO.File]::WriteAllText(
            $probeScriptPath,
            @'
param(
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [Parameter(Mandatory = $true)][int]$RequestedExitCode
)
$inputStream = [Console]::OpenStandardInput()
$outputStream = [IO.File]::Open(
    $OutputPath,
    [IO.FileMode]::Create,
    [IO.FileAccess]::Write,
    [IO.FileShare]::None
)
try {
    [byte[]]$transportPreamble = [byte[]]::new(3)
    if (
        $inputStream.Read($transportPreamble, 0, 3) -ne 3 -or
        $transportPreamble[0] -ne 0xEF -or
        $transportPreamble[1] -ne 0xBB -or
        $transportPreamble[2] -ne 0xBF
    ) {
        throw "BINARY_STDIN_TRANSPORT_PREAMBLE_MISSING"
    }
    $inputStream.CopyTo($outputStream)
} finally {
    $outputStream.Dispose()
}
exit $RequestedExitCode
'@,
            [Text.UTF8Encoding]::new($false)
        )
        $probeArguments = @(
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            $probeScriptPath,
            $OutputPath,
            [string]$ExitCode
        )
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = "powershell.exe"
        $startInfo.Arguments = ($probeArguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardInput = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "INTERNAL_STREAM_PROBE_START_FAILED"
        }
        $processStarted = $true
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        $transportPreamble = [byte[]](0xEF, 0xBB, 0xBF)
        $process.StandardInput.BaseStream.Write(
            $transportPreamble,
            0,
            $transportPreamble.Length
        )
        $sourceStream = [IO.File]::OpenRead($Source)
        $copyTask = $sourceStream.CopyToAsync($process.StandardInput.BaseStream)
        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        $copyWaitTasks = [Threading.Tasks.Task[]]@(
            $copyTask,
            [Threading.Tasks.Task]::Delay($remaining)
        )
        $completedCopyTask = [Threading.Tasks.Task]::WhenAny(
            $copyWaitTasks
        ).GetAwaiter().GetResult()
        if (-not [Object]::ReferenceEquals($completedCopyTask, $copyTask)) {
            throw "INTERNAL_STREAM_PROBE_TIMEOUT"
        }
        [void]$copyTask.GetAwaiter().GetResult()
        $process.StandardInput.Close()
        $standardInputClosed = $true
        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        if ($remaining -eq 0 -or -not $process.WaitForExit($remaining)) {
            throw "INTERNAL_STREAM_PROBE_TIMEOUT"
        }
        $process.WaitForExit()
        [void]$outputTask.Result
        [void]$errorTask.Result
        return $process.ExitCode
    } catch {
        if ($_.Exception.Message -eq "INTERNAL_STREAM_PROBE_TIMEOUT") {
            Stop-HeldProcessAtDeadline `
                -Process $process `
                -FailureLabel "internal-stream-probe"
        } elseif ($processStarted) {
            Stop-HeldProcessAtDeadline `
                -Process $process `
                -FailureLabel "internal-stream-probe"
        }
        throw
    } finally {
        if ($null -ne $process -and -not $standardInputClosed) {
            try {
                $process.StandardInput.Close()
            } catch {
                # Best effort for the validation-only process.
            }
        }
        if ($null -ne $sourceStream) {
            $sourceStream.Dispose()
        }
        if ($null -ne $process) {
            $process.Dispose()
        }
        Remove-Item `
            -LiteralPath $probeScriptPath `
            -Force `
            -ErrorAction SilentlyContinue
    }
}

function Invoke-InternalHeldSshTimeoutProbe {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [ValidateRange(1, 10)][int]$WallClockTimeoutSeconds
    )

    $listener = [Net.Sockets.TcpListener]::new(
        [Net.IPAddress]::Loopback,
        0
    )
    $client = $null
    $process = $null
    $processStarted = $false
    $sourceStream = $null
    $copyTask = $null
    $copyWasPendingAtDeadline = $false
    $outputTask = $null
    $errorTask = $null
    $readTasksWerePendingAtDeadline = $false
    $peerObservedClientWrite = $false
    $standardInputClosed = $false
    $deadline = [DateTime]::UtcNow.AddSeconds($WallClockTimeoutSeconds)
    try {
        $listener.Start()
        $port = ([Net.IPEndPoint]$listener.LocalEndpoint).Port
        $acceptTask = $listener.AcceptTcpClientAsync()
        $sshArguments = @(
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=NUL",
            "-o", "ConnectTimeout=5",
            "-p", [string]$port,
            "127.0.0.1",
            "true"
        )
        $startInfo = New-Object Diagnostics.ProcessStartInfo
        $startInfo.FileName = "ssh.exe"
        $startInfo.Arguments = ($sshArguments | ForEach-Object {
            ConvertTo-WindowsProcessArgument -Value $_
        }) -join " "
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardInput = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "INTERNAL_SSH_PROBE_START_FAILED"
        }
        $processStarted = $true
        [void]$process.Handle
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        $sourceStream = [IO.File]::OpenRead($Source)
        $copyTask = $sourceStream.CopyToAsync($process.StandardInput.BaseStream)
        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        $acceptWaitTasks = [Threading.Tasks.Task[]]@(
            $acceptTask,
            [Threading.Tasks.Task]::Delay($remaining)
        )
        $completedAcceptTask = [Threading.Tasks.Task]::WhenAny(
            $acceptWaitTasks
        ).GetAwaiter().GetResult()
        if (-not [Object]::ReferenceEquals($completedAcceptTask, $acceptTask)) {
            throw "INTERNAL_SSH_PROBE_DEADLINE_EXCEEDED"
        }
        $client = $acceptTask.GetAwaiter().GetResult()
        $peerBuffer = New-Object byte[] 1024
        $peerReadTask = $client.GetStream().ReadAsync(
            $peerBuffer,
            0,
            $peerBuffer.Length
        )
        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        $peerWaitTasks = [Threading.Tasks.Task[]]@(
            $peerReadTask,
            [Threading.Tasks.Task]::Delay($remaining)
        )
        $completedPeerTask = [Threading.Tasks.Task]::WhenAny(
            $peerWaitTasks
        ).GetAwaiter().GetResult()
        if (-not [Object]::ReferenceEquals($completedPeerTask, $peerReadTask)) {
            throw "INTERNAL_SSH_PROBE_DEADLINE_EXCEEDED"
        }
        $peerObservedClientWrite = (
            $peerReadTask.GetAwaiter().GetResult() -gt 0
        )

        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        $copyWaitTasks = [Threading.Tasks.Task[]]@(
            $copyTask,
            [Threading.Tasks.Task]::Delay($remaining)
        )
        $completedCopyTask = [Threading.Tasks.Task]::WhenAny(
            $copyWaitTasks
        ).GetAwaiter().GetResult()
        if (-not [Object]::ReferenceEquals($completedCopyTask, $copyTask)) {
            $copyWasPendingAtDeadline = -not $copyTask.IsCompleted
            throw "INTERNAL_SSH_PROBE_DEADLINE_EXCEEDED"
        }
        [void]$copyTask.GetAwaiter().GetResult()
        $process.StandardInput.Close()
        $standardInputClosed = $true

        $remaining = Get-RemainingDeadlineMilliseconds -Deadline $deadline
        if ($remaining -eq 0 -or -not $process.WaitForExit($remaining)) {
            throw "INTERNAL_SSH_PROBE_DEADLINE_EXCEEDED"
        }
        throw "INTERNAL_SSH_PROBE_EXITED_BEFORE_TIMEOUT:$($process.ExitCode)"
    } catch {
        $caughtError = $_
        $cleanupErrors = New-Object Collections.ArrayList
        if ($null -ne $outputTask -and $null -ne $errorTask) {
            $readTasksWerePendingAtDeadline = (
                -not $outputTask.IsCompleted -and
                -not $errorTask.IsCompleted
            )
        }
        if ($processStarted) {
            try {
                Stop-HeldProcessAtDeadline `
                    -Process $process `
                    -FailureLabel "internal-ssh-timeout-probe"
            } catch {
                [void]$cleanupErrors.Add($_.Exception.Message)
            }
        }
        if ($null -ne $copyTask) {
            try {
                $copyTerminationStatus = Complete-SshUploadCopyTask `
                    -CopyTask $copyTask `
                    -Label "internal-ssh-timeout-probe"
                [void]$copyTerminationStatus
            } catch {
                [void]$cleanupErrors.Add($_.Exception.Message)
            }
        }
        foreach (
            $readTaskDescriptor in @(
                [PSCustomObject]@{
                    Task = $outputTask
                    Name = "stdout"
                },
                [PSCustomObject]@{
                    Task = $errorTask
                    Name = "stderr"
                }
            )
        ) {
            if ($null -ne $readTaskDescriptor.Task) {
                try {
                    $readTerminationStatus = Complete-SshUploadReadTask `
                        -ReadTask $readTaskDescriptor.Task `
                        -Label "internal-ssh-timeout-probe" `
                        -StreamName $readTaskDescriptor.Name
                    [void]$readTerminationStatus
                } catch {
                    [void]$cleanupErrors.Add($_.Exception.Message)
                }
            }
        }
        if ($cleanupErrors.Count -gt 0) {
            throw (
                "INTERNAL_SSH_PROBE_CLEANUP_FAILED:" +
                ($cleanupErrors -join "|")
            )
        }
        if (
            $caughtError.Exception.Message -eq
            "INTERNAL_SSH_PROBE_DEADLINE_EXCEEDED"
        ) {
            if (-not $copyWasPendingAtDeadline) {
                throw "INTERNAL_SSH_COPY_COMPLETED_BEFORE_DEADLINE"
            }
            if (-not $readTasksWerePendingAtDeadline) {
                throw "INTERNAL_SSH_READ_TASK_COMPLETED_BEFORE_DEADLINE"
            }
            if (-not $peerObservedClientWrite) {
                throw "INTERNAL_SSH_TCP_CLIENT_WRITE_NOT_OBSERVED"
            }
            Write-Host "COPY_TASK_TERMINATION_VERIFIED"
            Write-Host "READ_TASK_TERMINATION_VERIFIED"
            Write-Host "SSH_UPLOAD_PRIMARY_TIMEOUT_PRESERVED"
            Write-Host "LOCAL_TCP_SSH_CLIENT_WRITE_OBSERVED"
            return
        }
        throw $caughtError
    } finally {
        if ($null -ne $process -and -not $standardInputClosed) {
            try {
                $process.StandardInput.Close()
            } catch {
                # Best effort for the validation-only process.
            }
        }
        if ($null -ne $sourceStream) {
            $sourceStream.Dispose()
        }
        if ($null -ne $client) {
            $client.Dispose()
        }
        $listener.Stop()
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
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
        try {
            Invoke-InternalPowerShellProbe `
                -Label "held-process-timeout-probe" `
                -Arguments @(
                    "-NoProfile",
                    "-Command",
                    "Write-Output probe-secret-must-not-leak; Start-Sleep -Seconds 30"
                ) `
                -WallClockTimeoutSeconds 1
        } catch {
            if ($_.Exception.Message -ne "INTERNAL_PROBE_TIMEOUT:held-process-timeout-probe") {
                throw
            }
            Write-Host "NATIVE_HELD_PROCESS_TERMINATED"
            $succeeded = $true
            return
        }
        throw "native timeout probe unexpectedly completed"
    }

    if ($ValidateExecutableWhitelistOnly) {
        foreach ($forbiddenExecutable in @("powershell.exe", "cmd.exe", "arbitrary.exe")) {
            try {
                Invoke-LoggedNative `
                    -Label "forbidden-executable-probe" `
                    -Executable $forbiddenExecutable `
                    -Arguments @("-Command", "Write-Output forbidden-executable-started")
                throw "EXECUTABLE_WHITELIST_BYPASSED:$forbiddenExecutable"
            } catch {
                if ($_.FullyQualifiedErrorId -notlike "ParameterArgumentValidationError*") {
                    throw
                }
                Write-Host "EXECUTABLE_WHITELIST_REJECTED=$forbiddenExecutable"
            }
        }
        $succeeded = $true
        return
    }

    if ($ValidateWhitelistExitCodeOnly) {
        Invoke-LoggedNative `
            -Label "git-zero-exit-probe" `
            -Executable "git.exe" `
            -Arguments @("--version")
        Write-Host "WHITELIST_EXIT_CODE_ZERO_VERIFIED"
        Invoke-LoggedNative `
            -Label "git-nonzero-exit-probe" `
            -Executable "git.exe" `
            -Arguments @("rev-parse", "--verify", "refs/heads/__wp08_missing__") `
            -AcceptedExitCodes @(128)
        Write-Host "WHITELIST_EXIT_CODE_NONZERO_VERIFIED"
        $succeeded = $true
        return
    }

    if ($ValidateSshStdinRemoteCommandOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $remoteProbePath = "/tmp/ozon-ssh-stdin-command-$probeId.bin"
        $sourcePath = Join-Path (
            [IO.Path]::GetTempPath()
        ) "ozon-ssh-stdin-command-$probeId.bin"
        $probeSourceStream = $null
        try {
            [byte[]]$payload = 0..255
            $remoteCommand = (
                "umask 077; payload=`$(basenc --base64); " +
                "payload=`${payload#77u/}; printf %s `"`$payload`" | " +
                "basenc --base64 -d > '$remoteProbePath'"
            )
            $boundedCommand = New-BoundedStdinRemoteCommand `
                -Command $remoteCommand `
                -RemoteTimeoutSeconds 5
            $commandPayload = [Convert]::ToBase64String(
                [Text.Encoding]::UTF8.GetBytes($remoteCommand)
            )
            if (
                $boundedCommand -notlike "*sh -c*${commandPayload}*" -or
                [Text.Encoding]::UTF8.GetString(
                    [Convert]::FromBase64String($commandPayload)
                ) -ne $remoteCommand
            ) {
                throw "SSH_STDIN_REMOTE_ARGV_BASE64_FAILED"
            }
            $probeExecutionCommand = (
                $boundedCommand -replace '^exec timeout ', 'timeout '
            )
            $writeResult = Invoke-InternalGitShProbe `
                -Command $probeExecutionCommand `
                -InputBytes $payload
            if ($writeResult.ExitCode -ne 0) {
                throw "SSH_STDIN_REMOTE_WRITE_FAILED:$($writeResult.StandardError)"
            }
            $readResult = Invoke-InternalGitShProbe -Command (
                "base64 '$remoteProbePath' | tr -d '\012\015'; " +
                "rm -f -- '$remoteProbePath'"
            )
            if (
                $readResult.ExitCode -ne 0 -or
                $readResult.StandardOutput.Trim() -ne
                [Convert]::ToBase64String($payload)
            ) {
                throw "SSH_STDIN_REMOTE_BINARY_READ_FAILED"
            }
            Write-Host "SSH_STDIN_REMOTE_ARGV_BASE64_VERIFIED"
            Write-Host "SSH_STDIN_REMOTE_BINARY_READ_VERIFIED"

            $probeSourceStream = [IO.File]::Open(
                $sourcePath,
                [IO.FileMode]::Create,
                [IO.FileAccess]::Write,
                [IO.FileShare]::None
            )
            $probeSourceStream.SetLength(16MB)
            $probeSourceStream.Dispose()
            $probeSourceStream = $null
            Invoke-InternalHeldSshTimeoutProbe `
                -Source $sourcePath `
                -WallClockTimeoutSeconds 1
            $succeeded = $true
            return
        } finally {
            if ($null -ne $probeSourceStream) {
                $probeSourceStream.Dispose()
            }
            Remove-Item -LiteralPath $sourcePath -Force -ErrorAction SilentlyContinue
            try {
                [void](Invoke-InternalGitShProbe -Command (
                    "rm -f -- '$remoteProbePath'"
                ))
            } catch {
                # Exact validation-only path cleanup.
            }
        }
    }

    if ($ValidateCleanupCommandOnly) {
        $cleanupCommand = New-ExactRemoteDirectoryCleanupCommand
        if (
            $cleanupCommand.Contains('$(') -or
            $cleanupCommand.Contains("basename") -or
            $cleanupCommand -notlike
            "*test '$remoteDirectory' = '/tmp/$expectedPrefix$runId'*" -or
            $cleanupCommand -notlike
            "*case '$remoteDirectory' in '/tmp/$expectedPrefix$runId')*"
        ) {
            throw "EXACT_CLEANUP_COMMAND_INVALID"
        }
        try {
            $setupResult = Invoke-InternalGitShProbe -Command (
                "mkdir -p '$remoteDirectory' && " +
                "printf sentinel > '$remoteDirectory/probe.txt'"
            )
            if ($setupResult.ExitCode -ne 0) {
                throw "CLEANUP_PROBE_SETUP_FAILED"
            }
            $cleanupResult = Invoke-InternalGitShProbe `
                -Command $cleanupCommand
            $verifyResult = Invoke-InternalGitShProbe -Command (
                "test ! -e '$remoteDirectory'"
            )
            if (
                $cleanupResult.ExitCode -ne 0 -or
                $verifyResult.ExitCode -ne 0
            ) {
                throw "CLEANUP_COMMAND_REMOTE_EXECUTION_FAILED"
            }
            Write-Host "EXACT_CLEANUP_COMMAND_VERIFIED"
            Write-Host "CLEANUP_COMMAND_REMOTE_EXECUTION_VERIFIED"
            $succeeded = $true
            return
        } finally {
            try {
                [void](Invoke-InternalGitShProbe -Command (
                    "rm -rf -- '$remoteDirectory'"
                ))
            } catch {
                # Exact randomized validation-only directory cleanup.
            }
        }
    }

    if ($ValidateSshUploadGuardOnly) {
        foreach (
            $uploadLabel in @(
                "upload-tracked-source",
                "upload-temporary-environment",
                "upload-isolated-compose"
            )
        ) {
            $expectedTarget = switch ($uploadLabel) {
                "upload-tracked-source" { "source.tar" }
                "upload-temporary-environment" { ".wp08.env" }
                "upload-isolated-compose" { ".wp08-compose.yaml" }
            }
            $expectedCommand = (
                "umask 077; dd bs=1 skip=3 status=none > '$remoteDirectory/$expectedTarget'"
            )
            $resolvedCommand = Get-SshUploadRemoteCommand -Label $uploadLabel
            if (
                [string]::IsNullOrWhiteSpace($resolvedCommand) -or
                $resolvedCommand -ne $expectedCommand
            ) {
                throw "SSH_UPLOAD_GUARD_COMMAND_INVALID:$uploadLabel"
            }
            $boundedCommand = New-BoundedRemoteCommand `
                -Command $resolvedCommand `
                -RemoteTimeoutSeconds 17
            if ($boundedCommand -notmatch '^printf %s ([A-Za-z0-9+/=]+) \|') {
                throw "SSH_UPLOAD_BOUNDED_COMMAND_INVALID:$uploadLabel"
            }
            $decodedCommand = [Text.Encoding]::UTF8.GetString(
                [Convert]::FromBase64String($Matches[1])
            )
            if ($decodedCommand -ne $expectedCommand) {
                throw "SSH_UPLOAD_BOUNDED_TARGET_INVALID:$uploadLabel"
            }
            Write-Host "SSH_UPLOAD_GUARD_ALLOWED=$uploadLabel"
            Write-Host "SSH_UPLOAD_GUARD_COMMAND_VERIFIED=$uploadLabel"
        }
        $originalRemoteDirectory = $remoteDirectory
        try {
            $remoteDirectory = "/tmp/ozon-t06-verify-non-run-target"
            [void](Get-SshUploadRemoteCommand -Label "upload-tracked-source")
            throw "SSH_UPLOAD_GUARD_BYPASSED_NON_RUN_TARGET"
        } catch {
            if (
                $_.Exception.Message -notlike
                "ISOLATION_GUARD_REJECTED:*"
            ) {
                throw
            }
            Write-Host "SSH_UPLOAD_GUARD_REJECTED_NON_RUN_TARGET"
        } finally {
            $remoteDirectory = $originalRemoteDirectory
        }
        $succeeded = $true
        return
    }

    if ($ValidateSshUploadStreamOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $sourcePath = Join-Path (
            [IO.Path]::GetTempPath()
        ) "ozon-ssh-stdin-source-$probeId.bin"
        $outputPath = Join-Path (
            [IO.Path]::GetTempPath()
        ) "ozon-ssh-stdin-output-$probeId.bin"
        try {
            [byte[]]$payload = 0..255
            [IO.File]::WriteAllBytes($sourcePath, $payload)
            $zeroExitCode = Invoke-InternalBinaryStdinProbe `
                -Source $sourcePath `
                -OutputPath $outputPath `
                -ExitCode 0 `
                -WallClockTimeoutSeconds 5
            $roundTrip = [IO.File]::ReadAllBytes($outputPath)
            if (
                $roundTrip.Length -ne $payload.Length -or
                [Convert]::ToBase64String($roundTrip) -ne
                [Convert]::ToBase64String($payload)
            ) {
                throw "SSH_STDIN_BINARY_ROUNDTRIP_FAILED"
            }
            if ($zeroExitCode -ne 0) {
                throw "SSH_STDIN_ZERO_EXIT_CODE_FAILED:$zeroExitCode"
            }
            Write-Host "SSH_STDIN_BINARY_NUL_ROUNDTRIP_PASSED"
            Write-Host "SSH_STDIN_EOF_VERIFIED"
            Write-Host "SSH_STDIN_EXIT_CODE_ZERO_VERIFIED"

            $nonzeroExitCode = Invoke-InternalBinaryStdinProbe `
                -Source $sourcePath `
                -OutputPath $outputPath `
                -ExitCode 7 `
                -WallClockTimeoutSeconds 5
            if ($nonzeroExitCode -ne 7) {
                throw "SSH_STDIN_NONZERO_EXIT_CODE_FAILED:$nonzeroExitCode"
            }
            Write-Host "SSH_STDIN_EXIT_CODE_NONZERO_VERIFIED"
            $succeeded = $true
            return
        } finally {
            Remove-Item -LiteralPath $sourcePath -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $outputPath -Force -ErrorAction SilentlyContinue
        }
    }

    if ($ValidateSshUploadTimeoutOnly) {
        $probeId = [Guid]::NewGuid().ToString("N")
        $sourcePath = Join-Path (
            [IO.Path]::GetTempPath()
        ) "ozon-ssh-timeout-source-$probeId.bin"
        $probeSourceStream = $null
        try {
            $probeSourceStream = [IO.File]::Open(
                $sourcePath,
                [IO.FileMode]::Create,
                [IO.FileAccess]::Write,
                [IO.FileShare]::None
            )
            $secretPrefix = [Text.Encoding]::UTF8.GetBytes(
                "probe-secret-must-not-leak"
            )
            $probeSourceStream.Write(
                $secretPrefix,
                0,
                $secretPrefix.Length
            )
            $probeSourceStream.SetLength(16MB)
            $probeSourceStream.Dispose()
            $probeSourceStream = $null
            Invoke-InternalHeldSshTimeoutProbe `
                -Source $sourcePath `
                -WallClockTimeoutSeconds 1
            Write-Host "SSH_UPLOAD_HELD_PROCESS_TERMINATED"
            $succeeded = $true
            return
        } finally {
            if ($null -ne $probeSourceStream) {
                $probeSourceStream.Dispose()
            }
            Remove-Item -LiteralPath $sourcePath -Force -ErrorAction SilentlyContinue
        }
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
            Invoke-InternalPowerShellProbe `
                -Label "native-argv-roundtrip-probe" `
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
      - ./compose.yaml:/compose.yaml:ro
    profiles: ["tools"]
    mem_limit: 1024m
    cpus: 0.75
'@
    [IO.File]::WriteAllText($composePath, $composeDocument, [Text.UTF8Encoding]::new($false))

    $remoteCreated = $true
    Invoke-Remote -Label "create-exact-remote-directory" -RemoteTimeoutSeconds 60 -Command (
        "test ! -e '$remoteDirectory' && install -d -m 700 '$remoteDirectory'"
    )
    Invoke-SshUpload `
        -Label "upload-tracked-source" `
        -Source $archivePath
    Invoke-SshUpload `
        -Label "upload-temporary-environment" `
        -Source $environmentPath
    Invoke-SshUpload `
        -Label "upload-isolated-compose" `
        -Source $composePath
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
                $cleanupDirectoryCommand = (
                    New-ExactRemoteDirectoryCleanupCommand
                )
                Invoke-Remote `
                    -Label "delete-exact-random-directory" `
                    -Command $cleanupDirectoryCommand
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
