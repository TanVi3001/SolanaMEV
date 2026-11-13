# Dot-source this file in a PowerShell session before running project Python/uv tools.
# Changes are process-scoped and do not modify Windows user/system environment settings.

$SolanaRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$CacheRoot = Join-Path $SolanaRoot ".cache"

$UvCache = Join-Path $CacheRoot "uv"
$PipCache = Join-Path $CacheRoot "pip"
$PythonCache = Join-Path $CacheRoot "pycache"
$PytestCache = Join-Path $CacheRoot "pytest"
$TempRoot = Join-Path $CacheRoot "tmp\windows"

foreach ($PathToCreate in @($UvCache, $PipCache, $PythonCache, $PytestCache, $TempRoot)) {
    New-Item -ItemType Directory -Force -Path $PathToCreate | Out-Null
}

$env:UV_CACHE_DIR = $UvCache
$env:PIP_CACHE_DIR = $PipCache
$env:PYTHONPYCACHEPREFIX = $PythonCache
$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:TMPDIR = $TempRoot

$PytestCacheOption = "-o cache_dir=$PytestCache"
if ([string]::IsNullOrWhiteSpace($env:PYTEST_ADDOPTS)) {
    $env:PYTEST_ADDOPTS = $PytestCacheOption
} elseif ($env:PYTEST_ADDOPTS -notlike "*cache_dir=$PytestCache*") {
    $env:PYTEST_ADDOPTS = "$($env:PYTEST_ADDOPTS) $PytestCacheOption"
}

Write-Output ([ordered]@{
    solana_root = $SolanaRoot
    uv_cache_dir = $env:UV_CACHE_DIR
    pip_cache_dir = $env:PIP_CACHE_DIR
    python_bytecode_prefix = $env:PYTHONPYCACHEPREFIX
    pytest_cache_dir = $PytestCache
    temp = $env:TEMP
    tmp = $env:TMP
    tmpdir = $env:TMPDIR
    scope = "Current PowerShell process and child processes only"
} | ConvertTo-Json -Compress)
