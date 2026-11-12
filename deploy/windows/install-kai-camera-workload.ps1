param(
    [string]$VenusTailnetAddress = "100.68.170.10",
    [string]$GamingPcTailnetAddress = "100.114.70.81",
    [int]$Port = 11435,
    [double]$GpuThresholdPercent = 10,
    [int]$SettleSeconds = 15,
    [int]$YieldSeconds = 3,
    [switch]$ModelServerExclusiveToKai,
    [switch]$PreflightOnly
)

$ErrorActionPreference = "Stop"
$source = Join-Path $PSScriptRoot "kai-camera-workload.ps1"
$installDir = Join-Path $env:ProgramData "Kai"
$destination = Join-Path $installDir "kai-camera-workload.ps1"
$taskName = "Kai Camera Workload Status"
$ruleName = "Kai Camera Workload Status from Venus"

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
if ([double]::IsNaN($GpuThresholdPercent) -or
    [double]::IsInfinity($GpuThresholdPercent) -or
    $GpuThresholdPercent -le 0 -or $GpuThresholdPercent -gt 100 -or
    $SettleSeconds -lt 1 -or $YieldSeconds -lt 0) {
    throw "Invalid GPU sharing threshold or timing"
}

if (-not (Test-Path -LiteralPath $source)) {
    throw "Missing workload monitor: $source"
}
$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile(
    $source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) { throw "Workload monitor has PowerShell syntax errors" }

# Existing firewall scope must remain narrow. Upgrades leave the rule alone;
# an unexpected rule is a review blocker instead of something to overwrite.
$rules = @(Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)
if ($rules.Count -gt 1) { throw "Multiple workload firewall rules; inspect before install" }
if ($rules.Count -eq 1) {
    $rule = $rules[0]
    $portFilter = $rule | Get-NetFirewallPortFilter
    $addressFilter = $rule | Get-NetFirewallAddressFilter
    if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Inbound' -or
        $rule.Action -ne 'Allow' -or $portFilter.Protocol -ne 'TCP' -or
        $portFilter.LocalPort -ne [string]$Port -or
        $addressFilter.LocalAddress -ne $GamingPcTailnetAddress -or
        $addressFilter.RemoteAddress -ne $VenusTailnetAddress) {
        throw "Existing workload firewall scope differs; inspect before install"
    }
}
if ($PreflightOnly) {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($task -and $task.Actions[0].Arguments -notlike "*`"$destination`"*") {
        throw "Existing task points to a different script; inspect before install"
    }
    Write-Output "Preflight passed: $destination, $taskName, existing firewall scope retained"
    return
}

New-Item -ItemType Directory -Path $installDir -Force | Out-Null
$backupDir = Join-Path $installDir ("backups\workload-{0}" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $destination) {
    $oldScript = Join-Path $backupDir 'kai-camera-workload.ps1'
    Copy-Item -LiteralPath $destination -Destination $oldScript
    if ((Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -ne
        (Get-FileHash -LiteralPath $oldScript -Algorithm SHA256).Hash) {
        throw "Installed script backup hash differs"
    }
}
if ($existingTask) {
    $taskXml = Export-ScheduledTask -TaskName $taskName
    $taskBackup = Join-Path $backupDir 'task.xml'
    [System.IO.File]::WriteAllText($taskBackup, $taskXml,
        [System.Text.UTF8Encoding]::new($false))
    if ((Get-Content -LiteralPath $taskBackup -Raw) -ne $taskXml) {
        throw "Scheduled task backup differs"
    }
}
Write-Output "Verified rollback backup: $backupDir"

if ($existingTask -and $existingTask.State -eq 'Running') {
    Stop-ScheduledTask -TaskName $taskName
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        if ((Get-ScheduledTask -TaskName $taskName).State -ne 'Running') { break }
        Start-Sleep -Seconds 1
    }
    if ((Get-ScheduledTask -TaskName $taskName).State -eq 'Running') {
        throw "Existing workload task did not stop; backup is at $backupDir"
    }
}
$tempScript = Join-Path $installDir 'kai-camera-workload.ps1.new'
Copy-Item -LiteralPath $source -Destination $tempScript -Force
if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne
    (Get-FileHash -LiteralPath $tempScript -Algorithm SHA256).Hash) {
    throw "Staged workload script hash differs; backup is at $backupDir"
}
Move-Item -LiteralPath $tempScript -Destination $destination -Force

$powershell = Join-Path $PSHOME "powershell.exe"
$threshold = $GpuThresholdPercent.ToString([Globalization.CultureInfo]::InvariantCulture)
$arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$destination`" -BindAddress $GamingPcTailnetAddress -AllowedClient $VenusTailnetAddress -Port $Port -GpuThresholdPercent $threshold -SettleSeconds $SettleSeconds -YieldSeconds $YieldSeconds"
if ($ModelServerExclusiveToKai) { $arguments += ' -ModelServerExclusiveToKai' }
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments
$trigger = if ($existingTask) { $existingTask.Triggers } else {
    New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
}
$principal = if ($existingTask) { $existingTask.Principal } else {
    New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
}
$settings = if ($existingTask) { $existingTask.Settings } else {
    New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
}
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null
if ($rules.Count -eq 0) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort $Port -LocalAddress $GamingPcTailnetAddress `
        -RemoteAddress $VenusTailnetAddress -Profile Any | Out-Null
}
Start-ScheduledTask -TaskName $taskName
Write-Output "Installed and started $taskName. Verify listener and Venus access next."
