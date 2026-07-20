[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$ProjectRoot)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:GovernanceErrors = @()
$script:KnownStatuses = @('草拟中', '待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收', '已验收', '已阻塞', '已取消')
$script:ForwardTransitions = @{
    '草拟中' = '待批准'
    '待批准' = '已批准待实施'
    '已批准待实施' = '实施中'
    '实施中' = '已实施待验证'
    '已实施待验证' = '已验证待验收'
    '已验证待验收' = '已验收'
}

function Add-GovernanceError {
    param(
        [Parameter(Mandatory = $true)][string]$Code,
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$ObjectId,
        [Parameter(Mandatory = $true)][string]$Advice
    )

    $script:GovernanceErrors += [PSCustomObject]@{
        Code = $Code
        Path = $Path
        ObjectId = $ObjectId
        Advice = $Advice
    }
}

function Get-PropertyValue {
    param(
        [Parameter(Mandatory = $true)]$Object,
        [Parameter(Mandatory = $true)][string]$Name
    )

    $property = $Object.PSObject.Properties[$Name]
    if ($null -eq $property) {
        return $null
    }
    return $property.Value
}

function ConvertTo-RelativePath {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$Path
    )

    $trimCharacters = [char[]]@([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    $rootFull = [System.IO.Path]::GetFullPath($Root).TrimEnd($trimCharacters)
    $pathFull = [System.IO.Path]::GetFullPath($Path)
    if ($pathFull.StartsWith($rootFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $pathFull.Substring($rootFull.Length).TrimStart($trimCharacters).Replace('\', '/')
    }
    return $pathFull.Replace('\', '/')
}

function Resolve-ProjectFilePath {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$DeclaredPath
    )

    try {
        $trimCharacters = [char[]]@([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
        $rootFull = [System.IO.Path]::GetFullPath($Root).TrimEnd($trimCharacters)
        $candidate = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($rootFull, $DeclaredPath))
        $rootPrefix = $rootFull + [System.IO.Path]::DirectorySeparatorChar
        if (-not $candidate.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $null
        }
        return $candidate
    }
    catch {
        return $null
    }
}

function Test-UtcTimestamp {
    param([object]$Value)

    if ($Value -isnot [string] -or $Value -notmatch '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?Z$') {
        return $null
    }
    try {
        $parsed = [DateTime]::MinValue
        $formats = [string[]]@("yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd'T'HH:mm:ss.FFFFFFF")
        if (-not [DateTime]::TryParseExact($Value.Substring(0, $Value.Length - 1), $formats, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$parsed)) {
            return $null
        }
        return [DateTimeOffset]::new([DateTime]::SpecifyKind($parsed, [DateTimeKind]::Utc))
    }
    catch {
        return $null
    }
}

function Get-FrontMatter {
    param([Parameter(Mandatory = $true)][string]$Path)

    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $Path
    $match = [regex]::Match($content, '(?ms)\A---\s*\r?\n(.*?)\r?\n---')
    if (-not $match.Success) {
        return @{}
    }

    $frontMatter = @{}
    foreach ($line in ($match.Groups[1].Value -split '\r?\n')) {
        $entry = [regex]::Match($line, '^\s*([^:#]+):\s*(.*?)\s*$')
        if ($entry.Success) {
            $frontMatter[$entry.Groups[1].Value.Trim()] = $entry.Groups[2].Value.Trim().Trim('"', "'")
        }
    }
    return $frontMatter
}

function Test-StatusHistory {
    param(
        [Parameter(Mandatory = $true)]$Task,
        [Parameter(Mandatory = $true)][string]$RegistryRelativePath
    )

    $taskId = [string](Get-PropertyValue $Task 'id')
    $history = @(Get-PropertyValue $Task 'status_history')
    if ($history.Count -eq 0 -or $null -eq $history[0]) {
        Add-GovernanceError 'TASK-STATE-004' $RegistryRelativePath $taskId '补全从 null 开始且连续的状态历史。'
        return
    }

    $previousTo = $null
    $previousAt = $null
    $blockedPreviousStatus = $null
    $valid = $true
    for ($index = 0; $index -lt $history.Count; $index++) {
        $entry = $history[$index]
        $from = Get-PropertyValue $entry 'from'
        $to = [string](Get-PropertyValue $entry 'to')
        $at = Test-UtcTimestamp (Get-PropertyValue $entry 'at')

        if (($index -eq 0 -and $null -ne $from) -or ($index -gt 0 -and $from -ne $previousTo) -or $null -eq $at -or ($null -ne $previousAt -and $at -le $previousAt)) {
            $valid = $false
            break
        }

        if ($index -eq 0) {
            if ($to -ne '草拟中') {
                $valid = $false
                break
            }
        }
        elseif ($from -in @('已验收', '已取消')) {
            $valid = $false
            break
        }
        elseif ($from -eq '已阻塞') {
            if ($to -ne $blockedPreviousStatus) {
                $valid = $false
                break
            }
            $blockedPreviousStatus = $null
        }
        elseif ($to -eq '已阻塞') {
            $entryPreviousStatus = Get-PropertyValue $entry 'previous_status'
            if ($from -notin @('草拟中', '待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收') -or $entryPreviousStatus -ne $from) {
                $valid = $false
                break
            }
            $blockedPreviousStatus = $entryPreviousStatus
        }
        elseif ($to -eq '已取消') {
            if ($from -notin @('草拟中', '待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收')) {
                $valid = $false
                break
            }
        }
        elseif (-not $script:ForwardTransitions.ContainsKey($from) -or $script:ForwardTransitions[$from] -ne $to) {
            $valid = $false
            break
        }

        $previousTo = $to
        $previousAt = $at
    }

    if (-not $valid -or $previousTo -ne (Get-PropertyValue $Task 'status')) {
        Add-GovernanceError 'TASK-STATE-004' $RegistryRelativePath $taskId '按允许迁移补全状态历史，并使末态等于当前状态。'
    }
}

function Test-TaskRegistry {
    param([Parameter(Mandatory = $true)][string]$Root)

    $registryPath = Join-Path $Root 'Codex必读/task-registry.yaml'
    $registryRelativePath = ConvertTo-RelativePath $Root $registryPath
    if (-not (Test-Path -LiteralPath $registryPath -PathType Leaf)) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '创建可解析的任务登记表。'
        return $null
    }

    try {
        $registry = Get-Content -Raw -Encoding UTF8 -LiteralPath $registryPath | ConvertFrom-Json
    }
    catch {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '修复 JSON 语法并使用受支持的状态。'
        return $null
    }

    $stageId = [string](Get-PropertyValue $registry 'current_stage_id')
    $mainTaskId = [string](Get-PropertyValue $registry 'current_main_task_id')
    $tasks = @(Get-PropertyValue $registry 'tasks')
    if ((Get-PropertyValue $registry 'schema_version') -ne 1 -or (Get-PropertyValue $registry 'revision') -ne 1 -or $tasks.Count -eq 0) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '设置 schema_version、revision 和至少一个任务。'
        return $null
    }
    if ($stageId -notmatch '^P\d+-S\d{2}$' -or $mainTaskId -notmatch '^(P\d+-S\d{2})-T\d{2}$') {
        Add-GovernanceError 'TASK-ID-001' $registryRelativePath 'task-registry' '使用 P<阶段>-S<两位>-T<两位> 的任务编号。'
    }
    elseif ($mainTaskId.Substring(0, $mainTaskId.LastIndexOf('-T')) -ne $stageId) {
        Add-GovernanceError 'TASK-ID-003' $registryRelativePath $mainTaskId '使 current_main_task_id 与 current_stage_id 属于同一阶段。'
    }

    $seenIds = @{}
    foreach ($task in $tasks) {
        $taskId = [string](Get-PropertyValue $task 'id')
        $parentId = [string](Get-PropertyValue $task 'parent_id')
        if ($taskId -notmatch '^(P\d+-S\d{2})-T\d{2}$') {
            Add-GovernanceError 'TASK-ID-001' $registryRelativePath $taskId '使用 P<阶段>-S<两位>-T<两位> 的任务编号。'
        }
        if ($seenIds.ContainsKey($taskId)) {
            Add-GovernanceError 'TASK-ID-002' $registryRelativePath $taskId '为每个主任务分配唯一 ID。'
        }
        else {
            $seenIds[$taskId] = $true
        }
        if ($taskId -match '^(P\d+-S\d{2})-T\d{2}$' -and $parentId -ne $Matches[1]) {
            Add-GovernanceError 'TASK-ID-003' $registryRelativePath $taskId '将 parent_id 设置为任务 ID 中对应的阶段 ID。'
        }

        $status = [string](Get-PropertyValue $task 'status')
        if ($status -notin $script:KnownStatuses) {
            Add-GovernanceError 'TASK-STATE-001' $registryRelativePath $taskId '使用登记表允许的状态值。'
            continue
        }
        if ($null -eq (Test-UtcTimestamp (Get-PropertyValue $task 'status_updated_at'))) {
            Add-GovernanceError 'TASK-STATE-004' $registryRelativePath $taskId '将 status_updated_at 设置为 ISO 8601 UTC 时间。'
        }
        Test-StatusHistory -Task $task -RegistryRelativePath $registryRelativePath
    }

    if (@($tasks | Where-Object { [string](Get-PropertyValue $_ 'id') -eq $mainTaskId }).Count -eq 0) {
        Add-GovernanceError 'TASK-ID-003' $registryRelativePath $mainTaskId '使 current_main_task_id 指向登记表中的实际主任务。'
    }

    return $registry
}

function Test-PlanHeadings {
    param([Parameter(Mandatory = $true)][string]$Root)

    $plansPath = Join-Path $Root 'docs/superpowers/plans'
    if (-not (Test-Path -LiteralPath $plansPath -PathType Container)) {
        return
    }
    foreach ($plan in Get-ChildItem -LiteralPath $plansPath -Filter '*.md' -File) {
        if ((Get-Content -Raw -Encoding UTF8 -LiteralPath $plan.FullName) -match '(?m)^###\s+Task\s+\d+') {
            Add-GovernanceError 'TASK-NAME-001' (ConvertTo-RelativePath $Root $plan.FullName) $plan.Name '使用主任务 ID 命名计划标题，删除 legacy Task 编号。'
        }
    }
}

function Test-StatusProjection {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)]$Registry
    )

    $preferencePath = Join-Path $Root 'Codex必读/08-用户技术偏好适配.md'
    if (Test-Path -LiteralPath $preferencePath -PathType Leaf) {
        if ((Get-Content -Raw -Encoding UTF8 -LiteralPath $preferencePath) -match '(?:Task|T\d{2}).{0,20}(?:未开始|实施中|已完成|待验收)') {
            Add-GovernanceError 'TASK-STATE-003' (ConvertTo-RelativePath $Root $preferencePath) '08-用户技术偏好适配' '从技术偏好文档中移除动态任务进度。'
        }
    }

    $sourcePath = Join-Path $Root 'Codex必读/06-当前阶段实施真源.md'
    if (Test-Path -LiteralPath $sourcePath -PathType Leaf) {
        $sourceMatter = Get-FrontMatter $sourcePath
        if ($sourceMatter['current_stage_id'] -ne [string](Get-PropertyValue $Registry 'current_stage_id') -or $sourceMatter['current_main_task_id'] -ne [string](Get-PropertyValue $Registry 'current_main_task_id') -or $sourceMatter['registry_revision'] -ne [string](Get-PropertyValue $Registry 'revision')) {
            Add-GovernanceError 'TASK-STATE-002' (ConvertTo-RelativePath $Root $sourcePath) '06-当前阶段实施真源' '使 06 frontmatter 与任务登记表投影一致。'
        }
    }

    foreach ($task in @(Get-PropertyValue $Registry 'tasks')) {
        $taskId = [string](Get-PropertyValue $task 'id')
        foreach ($field in @('plan_path', 'acceptance_path')) {
            $declaredPath = Get-PropertyValue $task $field
            if ($declaredPath -isnot [string] -or [string]::IsNullOrWhiteSpace($declaredPath)) {
                Add-GovernanceError 'TASK-CLOSE-001' 'Codex必读/task-registry.yaml' $taskId "在登记表中声明 $field。"
                continue
            }
            $absolutePath = Resolve-ProjectFilePath -Root $Root -DeclaredPath $declaredPath
            if ($null -eq $absolutePath) {
                Add-GovernanceError 'TASK-CLOSE-001' 'Codex必读/task-registry.yaml' $taskId '将计划或验收路径限制在 ProjectRoot 内，且不得使用 .. 逃逸。'
                continue
            }
            if (-not (Test-Path -LiteralPath $absolutePath -PathType Leaf)) {
                Add-GovernanceError 'TASK-CLOSE-001' (ConvertTo-RelativePath $Root $absolutePath) $taskId '创建登记表声明的计划或验收文件。'
                continue
            }
            if ($field -eq 'plan_path') {
                $planMatter = Get-FrontMatter $absolutePath
                if (-not $planMatter.ContainsKey('stage_id') -or -not $planMatter.ContainsKey('main_task_id') -or -not $planMatter.ContainsKey('status') -or -not $planMatter.ContainsKey('status_updated_at') -or $planMatter['stage_id'] -ne [string](Get-PropertyValue $task 'parent_id') -or $planMatter['main_task_id'] -ne $taskId -or $planMatter['status'] -ne [string](Get-PropertyValue $task 'status') -or $planMatter['status_updated_at'] -ne [string](Get-PropertyValue $task 'status_updated_at')) {
                    Add-GovernanceError 'TASK-STATE-002' (ConvertTo-RelativePath $Root $absolutePath) $taskId '使独立计划 frontmatter 与任务登记表一致。'
                }
            }
        }
    }
}

try {
    $rootPath = (Resolve-Path -LiteralPath $ProjectRoot -ErrorAction Stop).Path
    $registry = Test-TaskRegistry -Root $rootPath
    Test-PlanHeadings -Root $rootPath
    if ($null -ne $registry) {
        Test-StatusProjection -Root $rootPath -Registry $registry
    }
}
catch {
    Add-GovernanceError 'TASK-STATE-001' 'Codex必读/task-registry.yaml' 'task-registry' '修复登记表或文档格式，使验证器可稳定解析。'
}

if ($script:GovernanceErrors.Count -gt 0) {
    foreach ($errorRecord in $script:GovernanceErrors) {
        Write-Output ('{0} | {1} | {2} | {3}' -f $errorRecord.Code, $errorRecord.Path, $errorRecord.ObjectId, $errorRecord.Advice)
    }
    exit 1
}

Write-Output '任务编号与状态一致性验证通过。'
exit 0
