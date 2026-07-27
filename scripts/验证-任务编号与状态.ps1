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
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$ObjectId,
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
    if ($null -eq $property) { return $null }
    $value = $property.Value
    if ($value -is [System.Array]) { return ,$value }
    return $value
}

function Test-PropertyPresent {
    param(
        [Parameter(Mandatory = $true)]$Object,
        [Parameter(Mandatory = $true)][string]$Name
    )

    return $null -ne $Object.PSObject.Properties[$Name]
}

function Test-JsonMemberIsArray {
    param(
        [Parameter(Mandatory = $true)][string]$Json,
        [Parameter(Mandatory = $true)][string]$MemberName
    )

    try {
        Add-Type -AssemblyName System.Web.Extensions -ErrorAction Stop
        $serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        $rawObject = $serializer.DeserializeObject($Json)
        if ($rawObject -isnot [System.Collections.IDictionary] -or -not $rawObject.ContainsKey($MemberName)) { return $false }
        return $rawObject[$MemberName] -is [System.Array]
    }
    catch {
        $document = $null
        try {
            $document = [System.Text.Json.JsonDocument]::Parse($Json)
            $member = [System.Text.Json.JsonElement]::new()
            if (-not $document.RootElement.TryGetProperty($MemberName, [ref]$member)) { return $false }
            return $member.ValueKind -eq [System.Text.Json.JsonValueKind]::Array
        }
        catch { return $false }
        finally {
            if ($null -ne $document) { $document.Dispose() }
        }
    }
}

function Test-JsonMemberIsInteger {
    param(
        [Parameter(Mandatory = $true)][string]$Json,
        [Parameter(Mandatory = $true)][string]$MemberName
    )

    try {
        Add-Type -AssemblyName System.Web.Extensions -ErrorAction Stop
        $serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        $rawObject = $serializer.DeserializeObject($Json)
        if ($rawObject -isnot [System.Collections.IDictionary] -or -not $rawObject.ContainsKey($MemberName)) { return $false }
        $value = $rawObject[$MemberName]
        return $value -is [byte] -or $value -is [sbyte] -or $value -is [int16] -or $value -is [uint16] -or $value -is [int32] -or $value -is [uint32] -or $value -is [int64] -or $value -is [uint64]
    }
    catch {
        $document = $null
        try {
            $document = [System.Text.Json.JsonDocument]::Parse($Json)
            $member = [System.Text.Json.JsonElement]::new()
            if (-not $document.RootElement.TryGetProperty($MemberName, [ref]$member) -or $member.ValueKind -ne [System.Text.Json.JsonValueKind]::Number) { return $false }
            $integerValue = [long]0
            return $member.TryGetInt64([ref]$integerValue)
        }
        catch { return $false }
        finally {
            if ($null -ne $document) { $document.Dispose() }
        }
    }
}

function ConvertTo-RelativePath {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$Path
    )

    $separators = [char[]]@([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
    $rootFull = [IO.Path]::GetFullPath($Root).TrimEnd($separators)
    $pathFull = [IO.Path]::GetFullPath($Path)
    $prefix = $rootFull + [IO.Path]::DirectorySeparatorChar
    if ($pathFull.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
        return $pathFull.Substring($prefix.Length).Replace('\', '/')
    }
    return $pathFull.Replace('\', '/')
}

function Resolve-SafeProjectPath {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$DeclaredPath
    )

    if ([string]::IsNullOrWhiteSpace($DeclaredPath) -or [IO.Path]::IsPathRooted($DeclaredPath)) {
        return [PSCustomObject]@{ Path = $null; Code = 'TASK-PATH-001' }
    }

    $segments = @($DeclaredPath -split '[\\/]')
    if (@($segments | Where-Object { $_ -eq '..' }).Count -gt 0) {
        return [PSCustomObject]@{ Path = $null; Code = 'TASK-PATH-001' }
    }

    try {
        $separators = [char[]]@([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
        $rootFull = [IO.Path]::GetFullPath($Root).TrimEnd($separators)
        $candidate = [IO.Path]::GetFullPath([IO.Path]::Combine($rootFull, $DeclaredPath))
        $prefix = $rootFull + [IO.Path]::DirectorySeparatorChar
        if (-not $candidate.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
            return [PSCustomObject]@{ Path = $null; Code = 'TASK-PATH-001' }
        }

        $cursor = $rootFull
        foreach ($segment in $segments) {
            if ([string]::IsNullOrWhiteSpace($segment) -or $segment -eq '.') { continue }
            $cursor = Join-Path $cursor $segment
            if (Test-Path -LiteralPath $cursor) {
                $item = Get-Item -LiteralPath $cursor -Force
                if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                    return [PSCustomObject]@{ Path = $null; Code = 'TASK-PATH-002' }
                }
            }
        }
        return [PSCustomObject]@{ Path = $candidate; Code = $null }
    }
    catch {
        return [PSCustomObject]@{ Path = $null; Code = 'TASK-PATH-001' }
    }
}

function Test-UtcTimestamp {
    param([object]$Value)

    if ($Value -isnot [string] -or $Value -notmatch '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?Z$') { return $null }
    try {
        $parsed = [DateTime]::MinValue
        $formats = [string[]]@("yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd'T'HH:mm:ss.FFFFFFF")
        $text = $Value.Substring(0, $Value.Length - 1)
        if (-not [DateTime]::TryParseExact($text, $formats, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$parsed)) { return $null }
        return [DateTimeOffset]::new([DateTime]::SpecifyKind($parsed, [DateTimeKind]::Utc))
    }
    catch { return $null }
}

function Get-FrontMatter {
    param([Parameter(Mandatory = $true)][string]$Path)

    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $Path
    $match = [regex]::Match($content, '(?ms)\A---\s*\r?\n(.*?)\r?\n---')
    if (-not $match.Success) { return @{} }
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
    $history = @(Get-PropertyValue $Task 'status_history' | ForEach-Object { $_ })
    if ($history.Count -eq 0 -or $null -eq $history[0]) {
        Add-GovernanceError 'TASK-STATE-004' $RegistryRelativePath $taskId '补全从 null 开始且连续的状态历史。'
        return
    }

    $previousTo = $null
    $previousAt = $null
    $previousAtRaw = $null
    $blockedPreviousStatus = $null
    $valid = $true
    for ($index = 0; $index -lt $history.Count; $index++) {
        $entry = $history[$index]
        $from = Get-PropertyValue $entry 'from'
        $to = [string](Get-PropertyValue $entry 'to')
        $atRaw = Get-PropertyValue $entry 'at'
        $at = Test-UtcTimestamp $atRaw

        if (($index -eq 0 -and $null -ne $from) -or ($index -gt 0 -and $from -ne $previousTo) -or $null -eq $at -or ($null -ne $previousAt -and $at -le $previousAt)) {
            $valid = $false
            break
        }
        if ($index -eq 0) {
            if ($to -ne '草拟中') { $valid = $false; break }
        }
        elseif ($from -in @('已验收', '已取消')) { $valid = $false; break }
        elseif ($from -eq '已阻塞') {
            if ($to -ne '已取消' -and $to -ne $blockedPreviousStatus) { $valid = $false; break }
            $blockedPreviousStatus = $null
        }
        elseif ($to -eq '已阻塞') {
            $entryPreviousStatus = Get-PropertyValue $entry 'previous_status'
            if ($from -notin @('草拟中', '待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收') -or $entryPreviousStatus -ne $from) { $valid = $false; break }
            $blockedPreviousStatus = $entryPreviousStatus
        }
        elseif ($to -eq '已取消') {
            if ($from -notin @('草拟中', '待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收')) { $valid = $false; break }
        }
        elseif (-not $script:ForwardTransitions.ContainsKey($from) -or $script:ForwardTransitions[$from] -ne $to) { $valid = $false; break }

        $previousTo = $to
        $previousAt = $at
        $previousAtRaw = $atRaw
    }
    $statusUpdatedAtRaw = Get-PropertyValue $Task 'status_updated_at'
    $statusUpdatedAt = Test-UtcTimestamp $statusUpdatedAtRaw
    if (-not $valid -or $previousTo -ne (Get-PropertyValue $Task 'status') -or $statusUpdatedAtRaw -ne $previousAtRaw -or $statusUpdatedAt -ne $previousAt) {
        Add-GovernanceError 'TASK-STATE-004' $RegistryRelativePath $taskId '按允许迁移补全状态历史，使末态等于当前状态，并使 status_updated_at 与最后一项 at 的字符串和 UTC 时间精确一致。'
    }
}

function Get-PathLifecycleStatus {
    param([Parameter(Mandatory = $true)]$Task)

    $status = [string](Get-PropertyValue $Task 'status')
    $history = @(Get-PropertyValue $Task 'status_history' | ForEach-Object { $_ })
    $searchBeforeIndex = $history.Count - 1

    if ($status -eq '已取消') {
        for ($index = $history.Count - 1; $index -ge 0; $index--) {
            $entry = $history[$index]
            if ([string](Get-PropertyValue $entry 'to') -eq '已取消') {
                $status = [string](Get-PropertyValue $entry 'from')
                $searchBeforeIndex = $index - 1
                break
            }
        }
    }

    if ($status -eq '已阻塞') {
        for ($index = $searchBeforeIndex; $index -ge 0; $index--) {
            $entry = $history[$index]
            if ([string](Get-PropertyValue $entry 'to') -eq '已阻塞') {
                return [string](Get-PropertyValue $entry 'previous_status')
            }
        }
    }

    return $status
}

function Test-TaskPathRequired {
    param(
        [Parameter(Mandatory = $true)][string]$LifecycleStatus,
        [Parameter(Mandatory = $true)][string]$Field
    )

    if ($Field -eq 'plan_path') {
        return $LifecycleStatus -in @('待批准', '已批准待实施', '实施中', '已实施待验证', '已验证待验收', '已验收')
    }
    return $LifecycleStatus -in @('已验证待验收', '已验收')
}

function Test-TaskRegistry {
    param([Parameter(Mandatory = $true)][string]$Root)

    $registryRelativePath = 'Codex必读/task-registry.yaml'
    $safeRegistry = Resolve-SafeProjectPath -Root $Root -DeclaredPath $registryRelativePath
    if ($null -ne $safeRegistry.Code) {
        Add-GovernanceError $safeRegistry.Code $registryRelativePath 'task-registry' '移除路径链路中的逃逸或 reparse point。'
        return $null
    }
    $registryPath = $safeRegistry.Path
    if (-not (Test-Path -LiteralPath $registryPath -PathType Leaf)) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '创建可解析的任务登记表。'
        return $null
    }
    try {
        $registryJson = Get-Content -Raw -Encoding UTF8 -LiteralPath $registryPath
        if ((Get-Command ConvertFrom-Json).Parameters.ContainsKey('DateKind')) {
            $registry = $registryJson | ConvertFrom-Json -DateKind String
        }
        else {
            $registry = $registryJson | ConvertFrom-Json
        }
    }
    catch {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '修复 JSON 语法并使用受支持的状态。'
        return $null
    }

    if (-not (Test-PropertyPresent $registry 'schema_version') -or -not (Test-PropertyPresent $registry 'revision') -or -not (Test-PropertyPresent $registry 'current_stage_id') -or -not (Test-PropertyPresent $registry 'current_main_task_id') -or -not (Test-PropertyPresent $registry 'main_tasks')) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '补全 schema、revision、current 字段和 main_tasks。'
        return $null
    }

    if (-not (Test-JsonMemberIsInteger -Json $registryJson -MemberName 'schema_version') -or -not (Test-JsonMemberIsInteger -Json $registryJson -MemberName 'revision')) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' 'schema_version 和 revision 必须是 JSON 原始整数，不得使用字符串、布尔值或小数。'
        return $null
    }

    $stageRaw = Get-PropertyValue $registry 'current_stage_id'
    $mainRaw = Get-PropertyValue $registry 'current_main_task_id'
    if (-not (Test-JsonMemberIsArray -Json $registryJson -MemberName 'main_tasks')) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' 'main_tasks 必须是 JSON 数组；bootstrap 必须使用真实空数组 []。'
        return $null
    }
    $tasks = @(Get-PropertyValue $registry 'main_tasks' | ForEach-Object { $_ })
    $isBootstrap = (Get-PropertyValue $registry 'schema_version') -eq 1 -and (Get-PropertyValue $registry 'revision') -eq 0 -and $null -eq $stageRaw -and $null -eq $mainRaw -and $tasks.Count -eq 0
    if ($isBootstrap) { return $registry }

    if ((Get-PropertyValue $registry 'schema_version') -ne 1 -or (Get-PropertyValue $registry 'revision') -lt 1 -or $null -eq $stageRaw -or $null -eq $mainRaw -or $tasks.Count -eq 0) {
        Add-GovernanceError 'TASK-STATE-001' $registryRelativePath 'task-registry' '仅允许完整 bootstrap 空状态，或同时设置 current 字段与非空 main_tasks。'
        return $null
    }

    $stageId = [string]$stageRaw
    $mainTaskId = [string]$mainRaw
    if ($stageId -notmatch '^P\d+-S\d{2}$' -or $mainTaskId -notmatch '^(P\d+-S\d{2})-T\d{2}$') {
        Add-GovernanceError 'TASK-ID-001' $registryRelativePath 'task-registry' '使用 P<阶段>-S<两位>-T<两位> 的主任务编号。'
    }
    elseif ($mainTaskId.Substring(0, $mainTaskId.LastIndexOf('-T')) -ne $stageId) {
        Add-GovernanceError 'TASK-ID-003' $registryRelativePath $mainTaskId '使 current_main_task_id 与 current_stage_id 属于同一阶段。'
    }

    $seenIds = @{}
    foreach ($task in $tasks) {
        $taskId = [string](Get-PropertyValue $task 'id')
        $parentId = [string](Get-PropertyValue $task 'parent_id')
        if ($taskId -notmatch '^(P\d+-S\d{2})-T\d{2}$') {
            Add-GovernanceError 'TASK-ID-001' $registryRelativePath $taskId '使用 P<阶段>-S<两位>-T<两位> 的主任务编号。'
        }
        if ($seenIds.ContainsKey($taskId)) { Add-GovernanceError 'TASK-ID-002' $registryRelativePath $taskId '为每个主任务分配唯一且不复用的 ID。' }
        else { $seenIds[$taskId] = $true }
        if ($taskId -match '^(P\d+-S\d{2})-T\d{2}$' -and $parentId -ne $Matches[1]) {
            Add-GovernanceError 'TASK-ID-003' $registryRelativePath $taskId '将 parent_id 设置为任务 ID 中对应的阶段 ID。'
        }
        $status = [string](Get-PropertyValue $task 'status')
        if ($status -notin $script:KnownStatuses) {
            Add-GovernanceError 'TASK-STATE-001' $registryRelativePath $taskId '使用登记表允许的固定状态值。'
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

function Get-SafePlanFiles {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$DirectoryPath
    )

    foreach ($item in Get-ChildItem -LiteralPath $DirectoryPath -Force) {
        $relativePath = ConvertTo-RelativePath $Root $item.FullName
        $safeItem = Resolve-SafeProjectPath -Root $Root -DeclaredPath $relativePath
        if ($null -ne $safeItem.Code) {
            Add-GovernanceError $safeItem.Code $relativePath $item.Name '在遍历或读取计划前移除路径链路中的 reparse point、junction 或 symlink。'
            continue
        }
        if ($item.PSIsContainer) {
            Get-SafePlanFiles -Root $Root -DirectoryPath $safeItem.Path
        }
        elseif ($item.Extension -ieq '.md') {
            Write-Output $safeItem.Path
        }
    }
}

function Get-MarkdownDeclarationContent {
    param([Parameter(Mandatory = $true)][AllowEmptyString()][string]$Content)

    $normalized = $Content.Replace("`r`n", "`n").Replace("`r", "`n")
    $declarationLines = [System.Collections.Generic.List[string]]::new()
    $insideFence = $false
    $fenceCharacter = ''
    $fenceLength = 0

    foreach ($line in ($normalized -split "`n")) {
        if (-not $insideFence) {
            $opener = [regex]::Match($line, '^( {0,3})(`{3,}|~{3,})(.*)$')
            if ($opener.Success) {
                $fenceSequence = $opener.Groups[2].Value
                $insideFence = $true
                $fenceCharacter = $fenceSequence.Substring(0, 1)
                $fenceLength = $fenceSequence.Length
                continue
            }
            $declarationLines.Add($line)
            continue
        }

        $closer = [regex]::Match($line, '^ {0,3}([`~]{3,})[ \t]*$')
        if ($closer.Success) {
            $closerSequence = $closer.Groups[1].Value
            if ($closerSequence.Length -ge $fenceLength -and $closerSequence -eq ($fenceCharacter * $closerSequence.Length)) {
                $insideFence = $false
                $fenceCharacter = ''
                $fenceLength = 0
            }
        }
    }

    return ($declarationLines -join "`n")
}

function Get-PlanDeclarationModel {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][string]$PlanPath
    )

    $relativePath = ConvertTo-RelativePath $Root $PlanPath
    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $PlanPath
    $declarationContent = Get-MarkdownDeclarationContent -Content $content
    $frontMatter = Get-FrontMatter $PlanPath
    $mainTaskId = if ($frontMatter.ContainsKey('main_task_id')) { [string]$frontMatter['main_task_id'] } else { '' }
    $escapedMainTaskId = [regex]::Escape($mainTaskId)
    $validWorkPackagePattern = '^' + $escapedMainTaskId + '-WP\d{2}$'
    $validStepPattern = '^' + $escapedMainTaskId + '-WP\d{2}-ST\d{2}$'
    $workPackageTokenPattern = '(?<![A-Za-z0-9-])(P\d+-S\d+-T\d+-WP\d+)(?![A-Za-z0-9-])'
    $stepTokenPattern = '(?<![A-Za-z0-9-])(P\d+-S\d+-T\d+-WP\d+-ST\d+)(?![A-Za-z0-9-])'
    $governanceTokenPattern = '(?<![A-Za-z0-9-])(?:P\d+-S\d+-T\d+(?:-WP\d+(?:-ST\d+)?)?|T\d+|WP\d+|ST\d+|Task\s+\d+)(?![A-Za-z0-9-])'
    $workPackages = [System.Collections.Generic.List[string]]::new()
    $steps = [System.Collections.Generic.List[string]]::new()

    foreach ($headingMatch in [regex]::Matches($declarationContent, '(?m)^(#{1,6})\s+(.+?)\s*$')) {
        $headingLevel = $headingMatch.Groups[1].Value.Length
        $heading = $headingMatch.Groups[2].Value
        if ($headingLevel -eq 3 -and $heading -match '^Task\s+\d+(?:\s|$)') {
            Add-GovernanceError 'TASK-NAME-001' $relativePath ([IO.Path]::GetFileName($PlanPath)) '将外部计划模板的 Task N 改写为完整工作包 ID；只改命名空间。'
            continue
        }

        $workPackageMatches = [regex]::Matches($heading, $workPackageTokenPattern)
        if ($workPackageMatches.Count -gt 0) {
            foreach ($workPackageMatch in $workPackageMatches) {
                $workPackageId = $workPackageMatch.Groups[1].Value
                if ($headingLevel -ne 3) {
                    Add-GovernanceError 'TASK-NAME-001' $relativePath $workPackageId '完整 WP ID 只能在 H3 标题中声明。'
                }
                elseif ($workPackageId -notmatch $validWorkPackagePattern) {
                    Add-GovernanceError 'TASK-NAME-001' $relativePath $workPackageId 'H3 工作包必须使用与计划 main_task_id 一致的完整 <main_task_id>-WP<两位序号>。'
                }
                else {
                    $workPackages.Add($workPackageId)
                }
            }
        }
        elseif ($headingLevel -eq 3 -and $heading -match $governanceTokenPattern) {
            Add-GovernanceError 'TASK-NAME-001' $relativePath $mainTaskId 'H3 工作包必须使用完整 <main_task_id>-WP<两位序号>；普通说明标题可不含治理 ID。'
        }
    }

    $stepDeclarationPatterns = @(
        ('(?m)^[ \t]*- \[[ xX]\][ \t]+\*\*' + $stepTokenPattern + '.*?\*\*[ \t]*$'),
        ('(?m)^[ \t]*\*\*' + $stepTokenPattern + '.*?\*\*[ \t]*$')
    )
    foreach ($declarationPattern in $stepDeclarationPatterns) {
        foreach ($stepMatch in [regex]::Matches($declarationContent, $declarationPattern)) {
            $stepId = $stepMatch.Groups[1].Value
            if ($stepId -notmatch $validStepPattern) {
                Add-GovernanceError 'TASK-NAME-001' $relativePath $stepId 'ST 声明必须使用与计划 main_task_id 一致的完整 <work_package_id>-ST<两位序号>。'
            }
            else {
                $steps.Add($stepId)
            }
        }
    }

    $declaredWorkPackages = @{}
    foreach ($workPackageId in $workPackages) { $declaredWorkPackages[$workPackageId] = $true }
    foreach ($stepId in $steps) {
        $parentWorkPackage = $stepId.Substring(0, $stepId.LastIndexOf('-ST'))
        if (-not $declaredWorkPackages.ContainsKey($parentWorkPackage)) {
            Add-GovernanceError 'TASK-NAME-001' $relativePath $stepId 'ST checkbox 声明的父工作包必须在同一计划中以 H3 声明。'
        }
    }

    return [PSCustomObject]@{
        Path = $PlanPath
        RelativePath = $relativePath
        FrontMatter = $frontMatter
        PlanType = if ($frontMatter.ContainsKey('type')) { [string]$frontMatter['type'] } else { '' }
        MainTaskId = $mainTaskId
        WorkPackages = @($workPackages | ForEach-Object { $_ })
        Steps = @($steps | ForEach-Object { $_ })
    }
}

function Test-PlanHeadings {
    param([Parameter(Mandatory = $true)][string]$Root)

    $safePlans = Resolve-SafeProjectPath -Root $Root -DeclaredPath 'docs/superpowers/plans'
    if ($null -ne $safePlans.Code) {
        Add-GovernanceError $safePlans.Code 'docs/superpowers/plans' 'plans' '在遍历或读取计划前移除路径链路中的 reparse point、junction 或 symlink。'
        return
    }
    if (-not (Test-Path -LiteralPath $safePlans.Path -PathType Container)) { return }

    $models = [System.Collections.Generic.List[object]]::new()
    $modelByPath = @{}
    foreach ($planPath in @(Get-SafePlanFiles -Root $Root -DirectoryPath $safePlans.Path)) {
        $model = Get-PlanDeclarationModel -Root $Root -PlanPath $planPath
        $models.Add($model)
        $modelByPath[[IO.Path]::GetFullPath($model.Path).ToLowerInvariant()] = $model
    }

    foreach ($model in $models) {
        $planMatter = $model.FrontMatter
        if (-not $planMatter.ContainsKey('type') -or $model.PlanType -notin @('stage-implementation-plan', 'implementation-plan')) {
            Add-GovernanceError 'TASK-STATE-002' $model.RelativePath $model.MainTaskId '每个安全 plan 必须声明 type，且仅允许 stage-implementation-plan 或 implementation-plan。'
            continue
        }
        if ($model.PlanType -eq 'stage-implementation-plan') {
            if ($planMatter.ContainsKey('parent_plan')) {
                Add-GovernanceError 'TASK-STATE-002' $model.RelativePath $model.MainTaskId '阶段根计划不得声明 parent_plan。'
            }
            continue
        }

        if ($model.PlanType -ne 'implementation-plan') { continue }
        if (-not $planMatter.ContainsKey('parent_plan') -or [string]::IsNullOrWhiteSpace($planMatter['parent_plan'])) {
            Add-GovernanceError 'TASK-STATE-002' $model.RelativePath $model.MainTaskId '正式独立计划必须声明 ProjectRoot 相对的 parent_plan。'
            continue
        }

        $parentPlan = Resolve-SafeProjectPath -Root $Root -DeclaredPath $planMatter['parent_plan']
        if ($null -ne $parentPlan.Code) {
            Add-GovernanceError $parentPlan.Code $model.RelativePath $model.MainTaskId 'parent_plan 必须是 ProjectRoot 内无 reparse point 的相对路径，且不得包含 ..。'
            continue
        }

        $parentRelativePath = ConvertTo-RelativePath $Root $parentPlan.Path
        $parentKey = [IO.Path]::GetFullPath($parentPlan.Path).ToLowerInvariant()
        $parentModel = if ($modelByPath.ContainsKey($parentKey)) { $modelByPath[$parentKey] } else { $null }
        if (-not $parentRelativePath.StartsWith('docs/superpowers/plans/', [StringComparison]::OrdinalIgnoreCase) -or [IO.Path]::GetExtension($parentPlan.Path) -ine '.md' -or $parentPlan.Path -eq $model.Path -or $null -eq $parentModel -or $parentModel.PlanType -ne 'stage-implementation-plan') {
            Add-GovernanceError 'TASK-STATE-002' $model.RelativePath $model.MainTaskId 'parent_plan 必须指向安全 plans 集合内存在、不同于当前计划且 type 为 stage-implementation-plan 的阶段根计划。'
        }
    }

    $seenWorkPackages = @{}
    $seenSteps = @{}
    foreach ($model in $models) {
        foreach ($workPackageId in $model.WorkPackages) {
            if ($seenWorkPackages.ContainsKey($workPackageId)) {
                Add-GovernanceError 'TASK-NAME-001' $model.RelativePath $workPackageId "完整 WP H3 声明必须在安全 plans 中唯一；首次声明于 $($seenWorkPackages[$workPackageId])。"
            }
            else {
                $seenWorkPackages[$workPackageId] = $model.RelativePath
            }
        }
        foreach ($stepId in $model.Steps) {
            if ($seenSteps.ContainsKey($stepId)) {
                Add-GovernanceError 'TASK-NAME-001' $model.RelativePath $stepId "完整 ST checkbox 声明必须在安全 plans 中唯一；首次声明于 $($seenSteps[$stepId])。"
            }
            else {
                $seenSteps[$stepId] = $model.RelativePath
            }
        }
    }
}

function Test-StatusProjection {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)]$Registry
    )

    $preferenceRelative = 'Codex必读/08-用户技术偏好适配.md'
    $safePreference = Resolve-SafeProjectPath -Root $Root -DeclaredPath $preferenceRelative
    if ($null -ne $safePreference.Code) { Add-GovernanceError $safePreference.Code $preferenceRelative '08-用户技术偏好适配' '移除 reparse point。' }
    elseif (Test-Path -LiteralPath $safePreference.Path -PathType Leaf) {
        $preferenceContent = Get-Content -Raw -Encoding UTF8 -LiteralPath $safePreference.Path
        $preferenceMatter = Get-FrontMatter $safePreference.Path
        $taskTokenPattern = '(?<![A-Za-z0-9-])(?:P\d+-S\d{2}-T\d{2}(?:-WP\d{2}(?:-ST\d{2})?)?|T\d{2}|WP\d{2}|ST\d{2}|Task\s+\d+)(?![A-Za-z0-9-])'
        $statusPattern = '(?:草拟中|待批准|已批准待实施|实施中|已实施待验证|已验证待验收|已验收|已阻塞|已取消|未开始|已完成|待验收)'
        $dynamicStatuses = @($script:KnownStatuses) + @('未开始', '已完成', '待验收')
        if ($preferenceMatter.ContainsKey('status') -and $preferenceMatter['status'] -in $dynamicStatuses) {
            Add-GovernanceError 'TASK-STATE-003' $preferenceRelative '08-用户技术偏好适配' '从技术偏好文档 frontmatter 移除正式或 legacy 动态 status。'
        }
        $preferenceBody = [regex]::Replace($preferenceContent, '(?ms)\A---\s*\r?\n.*?\r?\n---\s*', '')
        foreach ($recordBlock in ($preferenceBody -split '(?:\r?\n[ \t]*){2,}')) {
            if ($recordBlock -match $taskTokenPattern -and $recordBlock -match $statusPattern) {
                Add-GovernanceError 'TASK-STATE-003' $preferenceRelative '08-用户技术偏好适配' '从技术偏好文档正文移除动态任务进度；同一空行分隔记录块内跨行出现具体任务 ID 与状态也禁止。'
                break
            }
        }
    }

    $sourceRelative = 'Codex必读/06-当前阶段实施真源.md'
    $safeSource = Resolve-SafeProjectPath -Root $Root -DeclaredPath $sourceRelative
    if ($null -ne $safeSource.Code) { Add-GovernanceError $safeSource.Code $sourceRelative '06-当前阶段实施真源' '移除 reparse point。' }
    elseif (Test-Path -LiteralPath $safeSource.Path -PathType Leaf) {
        $sourceContent = Get-Content -Raw -Encoding UTF8 -LiteralPath $safeSource.Path
        $sourceMatter = Get-FrontMatter $safeSource.Path
        $expectedStage = [string](Get-PropertyValue $Registry 'current_stage_id')
        $expectedMain = [string](Get-PropertyValue $Registry 'current_main_task_id')
        if ($null -eq (Get-PropertyValue $Registry 'current_stage_id')) { $expectedStage = 'null' }
        if ($null -eq (Get-PropertyValue $Registry 'current_main_task_id')) { $expectedMain = 'null' }
        $expectedRevision = [string](Get-PropertyValue $Registry 'revision')
        $registryTasks = @(Get-PropertyValue $Registry 'main_tasks' | ForEach-Object { $_ })
        $expectedStatus = 'null'
        if ($expectedMain -ne 'null') {
            $currentTask = @($registryTasks | Where-Object { [string](Get-PropertyValue $_ 'id') -eq $expectedMain }) | Select-Object -First 1
            if ($null -ne $currentTask) { $expectedStatus = [string](Get-PropertyValue $currentTask 'status') }
        }
        if ($sourceMatter['current_stage_id'] -ne $expectedStage -or $sourceMatter['current_main_task_id'] -ne $expectedMain -or $sourceMatter['registry_revision'] -ne $expectedRevision -or -not $sourceMatter.ContainsKey('status') -or $sourceMatter['status'] -ne $expectedStatus) {
            Add-GovernanceError 'TASK-STATE-002' $sourceRelative '06-当前阶段实施真源' '使 06 frontmatter 与任务登记表投影一致。'
        }

        $expectedTaskStatuses = @{}
        foreach ($task in $registryTasks) {
            $expectedTaskStatuses[[string](Get-PropertyValue $task 'id')] = [string](Get-PropertyValue $task 'status')
        }
        $projectedTaskStatuses = @{}
        $projectionValid = $true
        $statusAlternation = (@($script:KnownStatuses | ForEach-Object { [regex]::Escape($_) }) -join '|')
        foreach ($line in @($sourceContent -split '\r?\n' | Where-Object { $_ -match '^TASK-STATUS-PROJECTION(?:[ \t]*\||$)' })) {
            $projectionMatch = [regex]::Match($line, ('^TASK-STATUS-PROJECTION \| (P\d+-S\d{2}-T\d{2}) \| (' + $statusAlternation + ')$'))
            if (-not $projectionMatch.Success) {
                $projectionValid = $false
                continue
            }
            $projectedTaskId = $projectionMatch.Groups[1].Value
            $projectedStatus = $projectionMatch.Groups[2].Value
            if ($projectedTaskStatuses.ContainsKey($projectedTaskId)) {
                $projectionValid = $false
                continue
            }
            $projectedTaskStatuses[$projectedTaskId] = $projectedStatus
        }
        if ($projectedTaskStatuses.Count -ne $expectedTaskStatuses.Count) { $projectionValid = $false }
        foreach ($taskId in $expectedTaskStatuses.Keys) {
            if (-not $projectedTaskStatuses.ContainsKey($taskId) -or $projectedTaskStatuses[$taskId] -ne $expectedTaskStatuses[$taskId]) {
                $projectionValid = $false
            }
        }
        foreach ($taskId in $projectedTaskStatuses.Keys) {
            if (-not $expectedTaskStatuses.ContainsKey($taskId)) { $projectionValid = $false }
        }
        if (-not $projectionValid) {
            Add-GovernanceError 'TASK-STATE-002' $sourceRelative '06-当前阶段实施真源' '正文必须为登记表中的每个 main_task 保留且仅保留一行：TASK-STATUS-PROJECTION | <完整主任务ID> | <固定状态>。'
        }
    }
    else {
        Add-GovernanceError 'TASK-STATE-002' $sourceRelative '06-当前阶段实施真源' '创建 06 人工可读投影，并使 frontmatter 与任务登记表一致。'
    }

    foreach ($task in @(Get-PropertyValue $Registry 'main_tasks' | ForEach-Object { $_ })) {
        $taskId = [string](Get-PropertyValue $task 'id')
        $lifecycleStatus = Get-PathLifecycleStatus -Task $task
        foreach ($field in @('plan_path', 'acceptance_path')) {
            $declaredPath = Get-PropertyValue $task $field
            $pathRequired = Test-TaskPathRequired -LifecycleStatus $lifecycleStatus -Field $field
            if ($null -eq $declaredPath -or ($declaredPath -is [string] -and [string]::IsNullOrWhiteSpace($declaredPath))) {
                if ($pathRequired) {
                    Add-GovernanceError 'TASK-CLOSE-001' 'Codex必读/task-registry.yaml' $taskId "在登记表中声明 $field。"
                }
                continue
            }
            if ($declaredPath -isnot [string]) {
                Add-GovernanceError 'TASK-PATH-001' 'Codex必读/task-registry.yaml' $taskId "$field 必须是 ProjectRoot 内的相对路径字符串。"
                continue
            }
            $safePath = Resolve-SafeProjectPath -Root $Root -DeclaredPath $declaredPath
            if ($null -ne $safePath.Code) {
                Add-GovernanceError $safePath.Code 'Codex必读/task-registry.yaml' $taskId '路径必须是 ProjectRoot 内无 reparse point 的相对路径，且不得包含 ..。'
                continue
            }
            if (-not (Test-Path -LiteralPath $safePath.Path -PathType Leaf)) {
                Add-GovernanceError 'TASK-CLOSE-001' (ConvertTo-RelativePath $Root $safePath.Path) $taskId '创建登记表声明的计划或验收文件。'
                continue
            }
            if ($field -eq 'plan_path') {
                $planMatter = Get-FrontMatter $safePath.Path
                $planRelativePath = ConvertTo-RelativePath $Root $safePath.Path
                if (-not $planMatter.ContainsKey('stage_id') -or -not $planMatter.ContainsKey('main_task_id') -or -not $planMatter.ContainsKey('status') -or -not $planMatter.ContainsKey('status_updated_at') -or $planMatter['stage_id'] -ne [string](Get-PropertyValue $task 'parent_id') -or $planMatter['main_task_id'] -ne $taskId -or $planMatter['status'] -ne [string](Get-PropertyValue $task 'status') -or $planMatter['status_updated_at'] -ne [string](Get-PropertyValue $task 'status_updated_at')) {
                    Add-GovernanceError 'TASK-STATE-002' $planRelativePath $taskId '使独立计划 frontmatter 与任务登记表一致。'
                }
            }
        }
    }
}

try {
    $rootPath = (Resolve-Path -LiteralPath $ProjectRoot -ErrorAction Stop).Path
    $registry = Test-TaskRegistry -Root $rootPath
    Test-PlanHeadings -Root $rootPath
    if ($null -ne $registry) { Test-StatusProjection -Root $rootPath -Registry $registry }
}
catch {
    Add-GovernanceError 'TASK-STATE-001' 'Codex必读/task-registry.yaml' 'task-registry' '修复登记表或文档格式，使验证器可稳定解析。'
}

if ($script:GovernanceErrors.Count -gt 0) {
    foreach ($record in $script:GovernanceErrors) {
        Write-Output ('{0} | {1} | {2} | {3}' -f $record.Code, $record.Path, $record.ObjectId, $record.Advice)
    }
    exit 1
}

Write-Output '任务编号与状态一致性验证通过。'
exit 0
