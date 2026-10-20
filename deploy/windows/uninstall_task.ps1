param([string]$TaskName = 'CameraGuard')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Đã gỡ $TaskName."
} else {
    Write-Host "Không tìm thấy tác vụ $TaskName."
}
