param(
    [string]$VenusTailnetAddress = "100.68.170.10",
    [string]$GamingPcTailnetAddress = "100.114.70.81",
    [int]$Port = 11435
)

$ErrorActionPreference = "Stop"
$source = Join-Path $PSScriptRoot "kai-camera-workload.ps1"
$installDir = Join-Path $env:ProgramData "Kai"
$destination = Join-Path $installDir "kai-camera-workload.ps1"
$taskName = "Kai Camera Workload Status"

foreach ($address in @($VenusTailnetAddress, $GamingPcTailnetAddress)) {
    try { $parsed = [System.Net.IPAddress]::Parse($address) } catch {
        throw "Expected an IPv4 address, received: $address"
    }
    if ($parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw "Expected an IPv4 address, received: $address"
    }
}
if ($Port -lt 1024 -or $Port -gt 65535) {
    throw "Port must be between 1024 and 65535"
}

if (-not (Test-Path -LiteralPath $source)) {
    throw "Missing workload monitor: $source"
}
New-Item -ItemType Directory -Path $installDir -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $destination -Force

$ruleName = "Kai Camera Workload Status from Venus"
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $Port -LocalAddress $GamingPcTailnetAddress `
    -RemoteAddress $VenusTailnetAddress -Profile Any | Out-Null

$powershell = Join-Path $PSHOME "powershell.exe"
$arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$destination`" -BindAddress $GamingPcTailnetAddress -AllowedClient $VenusTailnetAddress -Port $Port"
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Output "Installed and started $taskName. Workload endpoint: http://${GamingPcTailnetAddress}:$Port/status"
