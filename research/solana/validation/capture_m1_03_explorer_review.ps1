param(
    [Parameter(Mandatory = $true)]
    [string] $InputCsv,

    [Parameter(Mandatory = $true)]
    [string] $OutputDir,

    [string] $ChromePath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $InputCsv -PathType Leaf)) {
    throw "Input CSV not found: $InputCsv"
}
if (-not (Test-Path -LiteralPath $ChromePath -PathType Leaf)) {
    throw "Chrome not found: $ChromePath"
}

$rows = @(Import-Csv -LiteralPath $InputCsv)
if ($rows.Count -eq 0) {
    throw 'Input CSV contains no review samples.'
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$outputAbsolute = (Resolve-Path -LiteralPath $OutputDir).Path
$profileDirectory = Join-Path $env:TEMP ('solana-beach-m1-03-' + [guid]::NewGuid().ToString('N'))
$results = [System.Collections.Generic.List[object]]::new()
$sampleIndex = 0
$programId = 'CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C'

foreach ($row in $rows) {
    $sampleIndex++
    $signature = [string]$row.signature
    $url = "https://solanabeach.io/transaction/$signature"
    $screenshotName = "sample$sampleIndex-solanabeach.png"
    $screenshotPath = Join-Path $outputAbsolute $screenshotName

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    $html = (& $ChromePath `
        --headless=new `
        --disable-gpu `
        --disable-extensions `
        --no-first-run `
        "--user-data-dir=$profileDirectory" `
        --window-size=1600,2000 `
        --virtual-time-budget=20000 `
        --timeout=60000 `
        "--screenshot=$screenshotPath" `
        --dump-dom `
        $url 2>$null | Out-String)
    $ErrorActionPreference = $previousErrorActionPreference

    if (-not (Test-Path -LiteralPath $screenshotPath -PathType Leaf)) {
        throw "Chrome did not save a screenshot for sample $sampleIndex."
    }

    $body = [regex]::Match($html, '<body[^>]*>(.*?)</body>', 'IgnoreCase,Singleline').Groups[1].Value
    $body = [regex]::Replace($body, '<(script|style)[^>]*>.*?</\1>', ' ', 'IgnoreCase,Singleline')
    $body = [Net.WebUtility]::HtmlDecode([regex]::Replace($body, '<[^>]+>', ' '))
    $body = [regex]::Replace($body, '\s+', ' ').Trim()

    $slotMatch = [regex]::Match($body, 'Block\s+(?<slot>\d{6,})')
    $statusMatch = [regex]::Match($body, 'Status\s+(?<status>Success|Failed)', 'IgnoreCase')
    $feeMatch = [regex]::Match($body, 'Fee\s+(?<fee>[0-9]+(?:\.[0-9]+)?)\s*SOL', 'IgnoreCase')

    $feeLamports = $null
    if ($feeMatch.Success) {
        $feeLamports = [long]([decimal]::Parse(
            $feeMatch.Groups['fee'].Value,
            [Globalization.CultureInfo]::InvariantCulture
        ) * [decimal]1000000000)
    }

    $screenshotHash = (Get-FileHash -LiteralPath $screenshotPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $observedSlot = if ($slotMatch.Success) { [long]$slotMatch.Groups['slot'].Value } else { $null }
    $observedStatus = if ($statusMatch.Success) { $statusMatch.Groups['status'].Value } else { 'unknown' }

    $results.Add([pscustomobject][ordered]@{
        sample_id = "sample$sampleIndex"
        signature = $signature
        explorer_url = $url
        page_title = [regex]::Match($html, '<title[^>]*>(.*?)</title>', 'IgnoreCase,Singleline').Groups[1].Value
        screenshot = $screenshotName
        screenshot_sha256 = $screenshotHash
        signature_visible_in_page = $body.Contains($signature)
        local_slot = [long]$row.slot
        explorer_slot = $observedSlot
        slot_matches = ($null -ne $observedSlot -and $observedSlot -eq [long]$row.slot)
        explorer_status = $observedStatus
        explorer_fee_lamports = $feeLamports
        local_fee_lamports = [long]$row.transaction_fee_lamports
        fee_matches = ($null -ne $feeLamports -and $feeLamports -eq [long]$row.transaction_fee_lamports)
        fee_payer_visible = $body.Contains([string]$row.fee_payer)
        raydium_cpmm_program_visible = $body.Contains($programId)
        input_mint_visible = $body.Contains([string]$row.input_mint)
        output_mint_visible = $body.Contains([string]$row.output_mint)
    })
}

$report = [pscustomobject][ordered]@{
    schema_version = '1.0.0'
    checked_at_utc = [DateTimeOffset]::UtcNow.ToString('o')
    provider = 'Solana Beach'
    source_csv = [IO.Path]::GetFullPath($InputCsv)
    notes = @(
        'This UI capture validates visible signature, slot, status, fee, fee payer, and Raydium CPMM program fields only.',
        'Token transfer mints, decimals, and raw amounts are corroborated separately in rpc_validation.json; the explorer default view does not expose all of those fields.'
    )
    checks = $results
}
$reportPath = Join-Path $outputAbsolute 'm1-03-explorer-ui-validation.json'
$json = $report | ConvertTo-Json -Depth 8
[IO.File]::WriteAllText($reportPath, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))

$results | Select-Object sample_id, signature_visible_in_page, local_slot, explorer_slot, slot_matches,
    explorer_status, local_fee_lamports, explorer_fee_lamports, fee_matches, fee_payer_visible,
    raydium_cpmm_program_visible, input_mint_visible, output_mint_visible, screenshot |
    Format-Table -AutoSize
Write-Output "Report: $reportPath"
