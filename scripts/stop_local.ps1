# Signal only our launcher. Never stop Java or Python by executable name.
$ErrorActionPreference = 'Stop'
$name = 'Local\WarmRouteLocalStop'
try {
    $signal = [System.Threading.EventWaitHandle]::OpenExisting($name)
}
catch [System.Threading.WaitHandleCannotBeOpenedException] {
    Write-Output 'WarmRoute is already stopped.'
    return
}
try {
    [void]$signal.Set()
}
finally {
    $signal.Dispose()
}
for ($i = 0; $i -lt 150; $i++) {
    Start-Sleep -Milliseconds 100
    try {
        $check = [System.Threading.EventWaitHandle]::OpenExisting($name)
        $check.Dispose()
    }
    catch [System.Threading.WaitHandleCannotBeOpenedException] {
        Write-Output 'WarmRoute stopped.'
        return
    }
}
throw 'Shutdown timed out. Check the launcher terminal.'
