# Run in the foreground. Stop from another terminal with scripts/stop_local.ps1.
param([switch]$WithFrontend)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$previousMode = $env:WARMROUTE_LOCAL
$previousJar = $env:WARMROUTE_DDB_LOCAL_JAR
Push-Location -LiteralPath $root
try {
    if (!$env:WARMROUTE_DDB_LOCAL_JAR) {
        $env:WARMROUTE_DDB_LOCAL_JAR = 'D:\tools_for_aws\dynamodb-local-2026-07-31\DynamoDBLocal.jar'
    }
    $env:WARMROUTE_DDB_LOCAL_JAR = (Resolve-Path -LiteralPath $env:WARMROUTE_DDB_LOCAL_JAR).Path
    $tools = Split-Path -Parent (Split-Path -Parent $env:WARMROUTE_DDB_LOCAL_JAR)
    $python = $env:WARMROUTE_PYTHON
    if (!$python) {
        foreach ($candidate in @('venvs\warmroute\bin\python.exe', 'venvs\warmroute\Scripts\python.exe')) {
            $path = Join-Path $tools $candidate
            if (Test-Path -LiteralPath $path) {
                $python = $path
                break
            }
        }
    }
    if (!$python) { $python = 'python' }
    $env:WARMROUTE_LOCAL = '1'
    if ($WithFrontend) {
        & $python -B -m local.runtime --frontend
    } else {
        & $python -B -m local.runtime
    }
    if ($LASTEXITCODE -ne 0) { throw 'WarmRoute failed. Check Java, Python and local ports 3000/8000.' }
}
finally {
    $env:WARMROUTE_LOCAL = $previousMode
    $env:WARMROUTE_DDB_LOCAL_JAR = $previousJar
    Pop-Location
}
