$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "activate-solana-env.ps1") | Out-Null
$SolanaRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ValidationRoot = Join-Path $SolanaRoot "validation"
$WindowsReport = Join-Path $ValidationRoot "m1-05-windows-env-smoke-20261113.json"
$AfterInventory = Join-Path $ValidationRoot "m1-05-local-storage-after-20261113.json"

if ((Test-Path $WindowsReport) -or (Test-Path $AfterInventory)) {
    throw "A smoke/inventory output already exists; refusing to overwrite it."
}

$UvDir = (& uv cache dir | Select-Object -Last 1).Trim()
if ($LASTEXITCODE -ne 0) { throw "uv cache dir failed" }
$PipDir = (& py -3.11 -m pip cache dir | Select-Object -Last 1).Trim()
if ($LASTEXITCODE -ne 0) { throw "pip cache dir failed" }
$ProbeCode = 'import json,sys,tempfile; print(json.dumps(dict(tempdir=tempfile.gettempdir(),pycache_prefix=sys.pycache_prefix)))'
$PythonProbe = (& py -3.11 -B -c $ProbeCode | Select-Object -Last 1 | ConvertFrom-Json)
if ($LASTEXITCODE -ne 0) { throw "Python environment probe failed" }

foreach ($PathToVerify in @($UvDir, $PipDir, $PythonProbe.tempdir, $PythonProbe.pycache_prefix)) {
    if (-not $PathToVerify.StartsWith("E:\", [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Expected a project cache/temp path on E:, got $PathToVerify"
    }
}

$WslScript = "/mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/smoke-wsl-container.sh"
& wsl.exe -d SolMEVBuilder -u root --exec /bin/bash $WslScript
if ($LASTEXITCODE -ne 0) { throw "WSL/Apptainer smoke command failed with exit code $LASTEXITCODE" }

$Report = [ordered]@{
    status = "PASS"
    created_at_utc = [DateTime]::UtcNow.ToString("o")
    uv_cache_dir_command = $UvDir
    pip_cache_dir_command = $PipDir
    python_tempdir = $PythonProbe.tempdir
    python_pycache_prefix = $PythonProbe.pycache_prefix
    pytest_cache_dir = (Join-Path $SolanaRoot ".cache\pytest")
    windows_temp_variables = @{ TEMP = $env:TEMP; TMP = $env:TMP; TMPDIR = $env:TMPDIR }
    current_process_only = $true
    no_global_environment_changed = $true
    wsl_container_smoke = "m1-05-container-smoke-20261113.json"
}
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($WindowsReport, (($Report | ConvertTo-Json -Depth 5) + "`n"), $Utf8NoBom)

$InventoryScript = Join-Path $ValidationRoot "inventory_local_storage.py"
& py -3.11 -B $InventoryScript --phase after --output $AfterInventory
if ($LASTEXITCODE -ne 0) { throw "Post-configuration inventory failed with exit code $LASTEXITCODE" }

Write-Output ([ordered]@{
    windows_report = $WindowsReport
    after_inventory = $AfterInventory
    wsl_script = $WslScript
    status = "PASS"
} | ConvertTo-Json -Compress)
