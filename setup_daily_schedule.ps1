# Chạy script này 1 lần trong PowerShell để Windows tự động quét bounty & gửi Telegram lúc 08:00 mỗi sáng!
# Cách gỡ lịch nếu không muốn chạy nữa: Unregister-ScheduledTask -TaskName "GeminiBountyHunterDaily" -Confirm:$false

$TaskName = "GeminiBountyHunterDaily"
$BatPath = Join-Path $PSScriptRoot "run_daily.bat"

$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$BatPath`""
$Trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Host "Da dang ky lich tu dong '$TaskName' chay luc 08:00 sang moi ngay!" -ForegroundColor Green
Write-Host "File chay: $BatPath"
