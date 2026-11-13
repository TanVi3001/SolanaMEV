param(
    [string] $RegistryPath = '.\research\solana\programs\registry.json',
    [string] $RpcEvidencePath = '.\research\solana\programs\evidence\mainnet-program-verification.json',
    [string] $OutputDir = '.\research\solana\programs\evidence\explorer-ui-2026-11-13',
    [string] $ChromePath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
)

$ErrorActionPreference = 'Stop'

foreach ($path in @($RegistryPath, $RpcEvidencePath, $ChromePath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required input not found: $path"
    }
}

$registry = Get-Content -LiteralPath $RegistryPath -Raw | ConvertFrom-Json
$rpcEvidence = Get-Content -LiteralPath $RpcEvidencePath -Raw | ConvertFrom-Json
if ($registry.programs.Count -ne $rpcEvidence.program_count) {
    throw 'Registry program count does not match the saved RPC verification count.'
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$outputAbsolute = (Resolve-Path -LiteralPath $OutputDir).Path
$profileDirectory = Join-Path $env:TEMP ('solana-program-explorer-' + [guid]::NewGuid().ToString('N'))
$results = [System.Collections.Generic.List[object]]::new()

foreach ($program in $registry.programs) {
    $programId = [string]$program.program_id
    $url = "https://solanabeach.io/address/$programId"
    $screenshotName = "$programId.png"
    $screenshotPath = Join-Path $outputAbsolute $screenshotName

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    $html = (& $ChromePath `
        --headless=new `
        --disable-gpu `
        --disable-extensions `
        --no-first-run `
        "--user-data-dir=$profileDirectory" `
        --window-size=1600,1100 `
        --virtual-time-budget=15000 `
        --timeout=45000 `
        "--screenshot=$screenshotPath" `
        --dump-dom `
        $url 2>$null | Out-String)
    $ErrorActionPreference = $previousErrorActionPreference

    if (-not (Test-Path -LiteralPath $screenshotPath -PathType Leaf)) {
        throw "Chrome did not save an explorer screenshot for $programId."
    }

    $body = [regex]::Match($html, '<body[^>]*>(.*?)</body>', 'IgnoreCase,Singleline').Groups[1].Value
    $body = [regex]::Replace($body, '<(script|style)[^>]*>.*?</\1>', ' ', 'IgnoreCase,Singleline')
    $body = [Net.WebUtility]::HtmlDecode([regex]::Replace($body, '<[^>]+>', ' '))
    $body = [regex]::Replace($body, '\s+', ' ').Trim()

    $rpcProgram = @($rpcEvidence.programs | Where-Object { $_.program_id -eq $programId }) | Select-Object -First 1
    $pageTitle = [regex]::Match($html, '<title[^>]*>(.*?)</title>', 'IgnoreCase,Singleline').Groups[1].Value
    $loaderOwnerVisible = $body.Contains('BPFLoaderUpgradeab1e11111111111111111111111')
    $addressLabelMatch = [regex]::Match($body, 'Address\s+(?<label>.*?)\s+Owner Program', 'IgnoreCase')
    $results.Add([pscustomobject][ordered]@{
        protocol = [string]$program.protocol
        product = [string]$program.product
        role = [string]$program.role
        program_id = $programId
        explorer_url = $url
        page_title = $pageTitle
        address_visible_in_page = $body.Contains($programId)
        display_label = if ($addressLabelMatch.Success) { $addressLabelMatch.Groups['label'].Value.Trim() } else { $null }
        account_details_page_loaded = ($pageTitle -like '*Account details*')
        loader_owner_visible = $loaderOwnerVisible
        account_page_resolved_for_requested_id = (($pageTitle -like '*Account details*') -and $addressLabelMatch.Success -and $loaderOwnerVisible)
        rpc_exists = [bool]$rpcProgram.exists
        rpc_executable = [bool]$rpcProgram.executable
        screenshot = $screenshotName
        screenshot_sha256 = (Get-FileHash -LiteralPath $screenshotPath -Algorithm SHA256).Hash.ToLowerInvariant()
    })
}

$registryAbsolute = (Resolve-Path -LiteralPath $RegistryPath).Path
$rpcAbsolute = (Resolve-Path -LiteralPath $RpcEvidencePath).Path
$report = [pscustomobject][ordered]@{
    schema_version = '1.0.0'
    checked_at_utc = [DateTimeOffset]::UtcNow.ToString('o')
    explorer = 'Solana Beach'
    registry_sha256 = (Get-FileHash -LiteralPath $registryAbsolute -Algorithm SHA256).Hash.ToLowerInvariant()
    rpc_evidence_sha256 = (Get-FileHash -LiteralPath $rpcAbsolute -Algorithm SHA256).Hash.ToLowerInvariant()
    program_count = $registry.programs.Count
    ui_account_pages_loaded = @($results | Where-Object { $_.account_page_resolved_for_requested_id }).Count
    ui_full_address_visible_count = @($results | Where-Object { $_.address_visible_in_page }).Count
    ui_loader_owner_visible_count = @($results | Where-Object { $_.loader_owner_visible }).Count
    rpc_executable_programs = @($results | Where-Object { $_.rpc_exists -and $_.rpc_executable }).Count
    checks = $results
}

$reportPath = Join-Path $outputAbsolute 'program-explorer-verification.json'
$json = $report | ConvertTo-Json -Depth 8
[IO.File]::WriteAllText($reportPath, $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))

$results | Select-Object protocol, product, role, program_id, display_label, address_visible_in_page,
    account_details_page_loaded, loader_owner_visible, account_page_resolved_for_requested_id, rpc_exists, rpc_executable, screenshot |
    Format-Table -AutoSize
Write-Output "Report: $reportPath"
