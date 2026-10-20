param(
    [string]$TaskName = 'CameraGuard',
    [pscredential]$Credential
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$runScript = Join-Path $project 'deploy\windows\run.ps1'
$python = Join-Path $project '.venv\Scripts\python.exe'
$config = Join-Path $project 'config\config.yaml'
if (-not (Test-Path -LiteralPath $python)) { throw "Không tìm thấy Python môi trường riêng: $python" }
if (-not (Test-Path -LiteralPath $config)) { throw "Không tìm thấy cấu hình: $config" }
if (-not $Credential) {
    $Credential = Get-Credential -Message 'Nhập đúng tài khoản Windows sẽ chạy Camera Guard sau reboot.'
}
if (-not $Credential.UserName) { throw 'Cần tài khoản Windows để đăng ký tác vụ.' }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runScript`"" -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
$password = $Credential.GetNetworkCredential().Password
try {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description 'Camera Guard local monitoring' -User $Credential.UserName -Password $password -RunLevel Limited -Force | Out-Null
} finally {
    $password = $null
}
Write-Host "Đã đăng ký $TaskName cho $($Credential.UserName). Kiểm tra bằng: Start-ScheduledTask -TaskName '$TaskName'"
