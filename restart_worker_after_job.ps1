param([Parameter(Mandatory = $true)][string]$JobId)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = 'C:\Users\User\AppData\Local\Programs\Python\Python313\python.exe'
$logDir = Join-Path $root 'media\logs'

while ($true) {
    $status = (& sqlite3 (Join-Path $root 'database\projects.db') "select status from edit_jobs where id='$JobId';").Trim()
    if ($status -in @('COMPLETED', 'FAILED')) { break }
    Start-Sleep -Seconds 3
}

Start-Sleep -Seconds 2
$workers = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -match '(-m\s+backend\.worker)' }
foreach ($worker in $workers) {
    Stop-Process -Id $worker.ProcessId -Force -ErrorAction SilentlyContinue
}

Start-Process -FilePath $python -ArgumentList '-m','backend.worker' `
    -WorkingDirectory $root -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'worker.out.log') `
    -RedirectStandardError (Join-Path $logDir 'worker.err.log')
