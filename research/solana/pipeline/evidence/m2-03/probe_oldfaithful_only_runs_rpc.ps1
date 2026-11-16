param(
    [string]$Endpoint = 'https://api.mainnet-beta.solana.com',
    [string]$InputCsv = '',
    [string]$ReportPath = '',
    [string]$ResumePath = '',
    [int]$DelayMilliseconds = 1000,
    [int]$TimeoutSeconds = 15
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..\..')).Path
if (-not $InputCsv) {
    $InputCsv = Join-Path $repoRoot 'research\solana\pipeline\evidence\m2-03\validblocks-e1064-full-pagination-diff-20261114.csv'
}
if (-not $ReportPath) {
    $stamp = Get-Date -Format 'yyyyMMddTHHmmss'
    $ReportPath = Join-Path $PSScriptRoot "validblocks-e1064-diff-runs-mainnet-rpc-$stamp.json"
}

if (-not (Test-Path -LiteralPath $InputCsv -PathType Leaf)) {
    throw "Input CSV not found: $InputCsv"
}
if ($DelayMilliseconds -lt 250 -or $TimeoutSeconds -lt 5) {
    throw 'Use at least 250 ms between requests and at least a 5 second timeout.'
}

$inputHash = (Get-FileHash -LiteralPath $InputCsv -Algorithm SHA256).Hash.ToLowerInvariant()
$targetSlots = @(
    Import-Csv -LiteralPath $InputCsv |
        Where-Object { $_.difference_type -eq 'old_faithful_only' } |
        ForEach-Object { [int64]$_.slot } |
        Sort-Object -Unique
)
if ($targetSlots.Count -ne 590) {
    throw "Expected 590 unique old_faithful_only slots; found $($targetSlots.Count). Refusing a stale or different input."
}

$runs = [System.Collections.Generic.List[object]]::new()
$runStart = $targetSlots[0]
$previous = $targetSlots[0]
foreach ($slot in ($targetSlots | Select-Object -Skip 1)) {
    if ($slot -ne ($previous + 1)) {
        $runs.Add([pscustomobject]@{ start = [int64]$runStart; end = [int64]$previous; count = [int]($previous - $runStart + 1) })
        $runStart = $slot
    }
    $previous = $slot
}
$runs.Add([pscustomobject]@{ start = [int64]$runStart; end = [int64]$previous; count = [int]($previous - $runStart + 1) })

$report = [ordered]@{
    schema = 'solanamev.m2-03.public-rpc-diff-runs.v1'
    created_at = (Get-Date).ToString('o')
    updated_at = (Get-Date).ToString('o')
    repository_head = (git -C $repoRoot rev-parse HEAD).Trim()
    endpoint = $Endpoint
    method = 'getBlocks'
    commitment = 'finalized'
    input_path = 'research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-diff-20261114.csv'
    input_sha256 = $inputHash
    scope = [ordered]@{
        epoch = 1064
        difference_type = 'old_faithful_only'
        target_slot_count = $targetSlots.Count
        contiguous_run_count = $runs.Count
        max_run_count = ($runs | Measure-Object -Property count -Maximum).Maximum
        min_slot = $targetSlots[0]
        max_slot = $targetSlots[-1]
    }
    request_policy = "One getFirstAvailableBlock request, then one getBlocks request per contiguous run, with ${DelayMilliseconds}ms minimum delay and no retries. Stop on the first transport or RPC error."
    floor_check = $null
    run_results = @()
    status = 'IN_PROGRESS'
    remaining_slot_count = $targetSlots.Count
    failed_run = $null
}

if ($ResumePath) {
    if (-not (Test-Path -LiteralPath $ResumePath -PathType Leaf)) { throw "Resume report not found: $ResumePath" }
    $prior = Get-Content -LiteralPath $ResumePath -Raw | ConvertFrom-Json
    if ($prior.schema -ne $report.schema -or $prior.input_sha256 -ne $inputHash -or $prior.endpoint -ne $Endpoint) {
        throw 'Resume report schema, input checksum, or endpoint does not match this run.'
    }
    if ($prior.scope.target_slot_count -ne $targetSlots.Count -or $prior.scope.contiguous_run_count -ne $runs.Count) {
        throw 'Resume report scope differs from the current diff input.'
    }
    $ReportPath = $ResumePath
    $report.created_at = $prior.created_at
    $report.floor_check = $prior.floor_check
    $report.run_results = @($prior.run_results)
    $report.failed_run = $prior.failed_run
    $report.status = 'IN_PROGRESS'
}
elseif (Test-Path -LiteralPath $ReportPath) {
    throw "Refusing to overwrite an existing report: $ReportPath"
}

$nextRequestId = 2
$priorRequestIds = @($report.run_results | Where-Object { $_.request_id -ne $null } | ForEach-Object { [int]$_.request_id })
if ($priorRequestIds.Count -gt 0) { $nextRequestId = (($priorRequestIds | Measure-Object -Maximum).Maximum + 1) }

function Save-Checkpoint {
    $report.updated_at = (Get-Date).ToString('o')
    $passed = @($report.run_results | Where-Object { $_.status -eq 'PASS' })
    $seen = [System.Collections.Generic.HashSet[long]]::new()
    foreach ($item in $passed) {
        foreach ($value in $item.matched_target_slots) { [void]$seen.Add([long]$value) }
    }
    $report.remaining_slot_count = $targetSlots.Count - $seen.Count
    $json = $report | ConvertTo-Json -Depth 12
    $temporary = "$ReportPath.tmp"
    Set-Content -LiteralPath $temporary -Value $json -Encoding UTF8
    Move-Item -LiteralPath $temporary -Destination $ReportPath -Force
    $reportHash = (Get-FileHash -LiteralPath $ReportPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Set-Content -LiteralPath "$ReportPath.sha256" -Value "$reportHash  $(Split-Path -Leaf $ReportPath)" -Encoding ASCII
}

try {
    if (-not $report.floor_check) {
        $floorBody = @{ jsonrpc = '2.0'; id = 1; method = 'getFirstAvailableBlock'; params = @() } | ConvertTo-Json -Compress
        $floorResponse = Invoke-RestMethod -Uri $Endpoint -Method Post -ContentType 'application/json' -Body $floorBody -TimeoutSec $TimeoutSeconds
        if ($floorResponse.error) { throw "getFirstAvailableBlock RPC error: $($floorResponse.error | ConvertTo-Json -Compress)" }
        $report.floor_check = [ordered]@{
            method = 'getFirstAvailableBlock'
            result = [int64]$floorResponse.result
            target_min_slot = $targetSlots[0]
            target_at_or_above_reported_floor = ([int64]$floorResponse.result -le $targetSlots[0])
            observed_at = (Get-Date).ToString('o')
        }
        if (-not $report.floor_check.target_at_or_above_reported_floor) {
            $report.status = 'BLOCKED_HISTORY_FLOOR'
            throw 'Target slots are below the endpoint reported first-available block.'
        }
        Save-Checkpoint
    }

    $alreadyProcessed = @{}
    foreach ($item in $report.run_results) {
        if ($item.status -eq 'PASS') { $alreadyProcessed["$($item.start_slot):$($item.end_slot_inclusive)"] = $true }
    }
    $done = 0
    foreach ($run in $runs) {
        $key = "$($run.start):$($run.end)"
        if ($alreadyProcessed.ContainsKey($key)) { $done++; continue }
        $requestId = $nextRequestId
        $nextRequestId++
        $body = @{ jsonrpc = '2.0'; id = $requestId; method = 'getBlocks'; params = @($run.start, $run.end, @{ commitment = 'finalized' }) } | ConvertTo-Json -Compress -Depth 5
        try {
            $response = Invoke-RestMethod -Uri $Endpoint -Method Post -ContentType 'application/json' -Body $body -TimeoutSec $TimeoutSeconds
            if ($response.error) { throw "getBlocks RPC error: $($response.error | ConvertTo-Json -Compress)" }
            $returned = @($response.result | ForEach-Object { [int64]$_ })
            $returnedSet = [System.Collections.Generic.HashSet[long]]::new()
            foreach ($value in $returned) { [void]$returnedSet.Add([long]$value) }
            $expected = @($targetSlots | Where-Object { $_ -ge $run.start -and $_ -le $run.end })
            $matched = @($expected | Where-Object { $returnedSet.Contains([long]$_) })
            $notListed = @($expected | Where-Object { -not $returnedSet.Contains([long]$_) })
            $extra = @($returned | Where-Object { $_ -lt $run.start -or $_ -gt $run.end })
            $duplicateCount = $returned.Count - @($returned | Sort-Object -Unique).Count
            $canonical = ConvertTo-Json -InputObject ([object[]]$returned) -Compress -Depth 4
            $canonicalBytes = [Text.Encoding]::UTF8.GetBytes($canonical)
            $sha256 = [Security.Cryptography.SHA256]::Create()
            try { $canonicalHashBytes = $sha256.ComputeHash($canonicalBytes) }
            finally { $sha256.Dispose() }
            $canonicalHash = ([BitConverter]::ToString($canonicalHashBytes)).Replace('-', '').ToLowerInvariant()
            $resultStatus = if ($matched.Count -eq $expected.Count -and $notListed.Count -eq 0 -and $extra.Count -eq 0 -and $duplicateCount -eq 0) { 'PASS' } else { 'MISMATCH' }
            $record = [ordered]@{
                status = $resultStatus
                request_id = $requestId
                start_slot = $run.start
                end_slot_inclusive = $run.end
                target_count = $expected.Count
                response_count = $returned.Count
                unique_response_count = @($returned | Sort-Object -Unique).Count
                duplicate_response_count = $duplicateCount
                matched_target_count = $matched.Count
                not_listed_target_count = $notListed.Count
                out_of_range_count = $extra.Count
                matched_target_slots = $matched
                targets_not_listed = $notListed
                returned_slots = $returned
                canonical_result_sha256 = $canonicalHash
            }
            $report.run_results = @(@($report.run_results | Where-Object { "$($_.start_slot):$($_.end_slot_inclusive)" -ne $key }) + $record)
            $done++
            Save-Checkpoint
            Write-Output ("range={0}/{1} slots={2}..{3} matched={4}/{5} status={6}" -f $done, $runs.Count, $run.start, $run.end, $matched.Count, $expected.Count, $resultStatus)
            if ($resultStatus -ne 'PASS') {
                $report.status = 'PARTIAL_MISMATCH'
                $report.failed_run = "$($run.start):$($run.end)"
                Save-Checkpoint
                break
            }
        }
        catch {
            $report.failed_run = "$($run.start):$($run.end)"
            $report.status = 'PARTIAL_RPC_OR_TRANSPORT_ERROR'
            $errorRecord = [ordered]@{ status = 'ERROR'; request_id = $requestId; start_slot = $run.start; end_slot_inclusive = $run.end; target_count = $run.count; error = $_.Exception.Message }
            $report.run_results = @(@($report.run_results | Where-Object { "$($_.start_slot):$($_.end_slot_inclusive)" -ne $key }) + $errorRecord)
            Save-Checkpoint
            Write-Output ("STOP range={0}/{1} error={2}" -f ($done + 1), $runs.Count, $_.Exception.Message)
            break
        }
        if ($done -lt $runs.Count) { Start-Sleep -Milliseconds $DelayMilliseconds }
    }

    $passedSlots = [System.Collections.Generic.HashSet[long]]::new()
    foreach ($item in $report.run_results | Where-Object { $_.status -eq 'PASS' }) {
        foreach ($value in $item.matched_target_slots) { [void]$passedSlots.Add([long]$value) }
    }
    $passedRunCount = @($report.run_results | Where-Object { $_.status -eq 'PASS' } | ForEach-Object { "$($_.start_slot):$($_.end_slot_inclusive)" } | Sort-Object -Unique).Count
    if ($passedSlots.Count -eq $targetSlots.Count -and $passedRunCount -eq $runs.Count) {
        $report.status = 'PASS_ALL_590_FINALIZED_GETBLOCKS_MATCH'
        $report.failed_run = $null
    }
    elseif ($report.status -eq 'IN_PROGRESS') {
        $report.status = 'PARTIAL'
    }
    Save-Checkpoint
}
catch {
    if ($report.status -eq 'IN_PROGRESS') { $report.status = 'BLOCKED_OR_PARTIAL' }
    $report.terminal_error = $_.Exception.Message
    Save-Checkpoint
    Write-Error $_.Exception.Message
}

[pscustomobject]@{
    report_path = $ReportPath
    status = $report.status
    completed_runs = @($report.run_results | Where-Object { $_.status -eq 'PASS' }).Count
    total_runs = $runs.Count
    matched_slots = $targetSlots.Count - $report.remaining_slot_count
    remaining_slots = $report.remaining_slot_count
    report_sha256 = (Get-FileHash -LiteralPath $ReportPath -Algorithm SHA256).Hash.ToLowerInvariant()
} | ConvertTo-Json -Compress
