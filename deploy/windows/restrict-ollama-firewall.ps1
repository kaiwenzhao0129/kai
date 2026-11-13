[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$PreflightOnly,
    [string]$RollbackFile
)

$ErrorActionPreference = 'Stop'
$expectedVenus = @('10.10.10.1', '100.68.170.10')
$broadDisplayName = 'ollama.exe'

function Get-VenusOllamaRules {
    $valid = @{}
    $rules = @(Get-NetFirewallRule -DisplayName 'Ollama from Venus' |
        Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' })
    foreach ($rule in $rules) {
        $port = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule
        if ($port.Protocol -ne 'TCP' -or $port.LocalPort -notcontains '11434') { continue }
        $address = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule
        foreach ($remote in $address.RemoteAddress) { $valid[$remote] = $true }
    }
    foreach ($remote in $expectedVenus) {
        if (-not $valid.ContainsKey($remote)) { return $false }
    }
    return $true
}

function Get-BroadOllamaRules {
    $rules = @(Get-NetFirewallRule -DisplayName $broadDisplayName |
        Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' })
    $selected = @()
    foreach ($rule in $rules) {
        $application = Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule
        $port = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule
        $address = Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule
        if ($application.Program -notmatch '(?i)\\ollama\.exe$' -or
            $port.Protocol -notin @('TCP', 'UDP') -or
            $port.LocalPort -notcontains 'Any' -or
            $address.RemoteAddress -notcontains 'Any') {
            throw 'An enabled ollama.exe rule did not match the reviewed broad-rule shape; no change made.'
        }
        $selected += [pscustomobject]@{
            Name = $rule.Name
            DisplayName = $rule.DisplayName
            Enabled = $rule.Enabled.ToString()
            Direction = $rule.Direction.ToString()
            Action = $rule.Action.ToString()
            Profile = $rule.Profile.ToString()
            Program = $application.Program
            Protocol = $port.Protocol.ToString()
            LocalPort = @($port.LocalPort)
            RemoteAddress = @($address.RemoteAddress)
        }
    }
    return $selected
}

if ($RollbackFile) {
    if (-not (Test-Path -LiteralPath $RollbackFile -PathType Leaf)) {
        throw 'Rollback file was not found.'
    }
    $savedJson = Get-Content -LiteralPath $RollbackFile -Raw
    $saved = ConvertFrom-Json -InputObject $savedJson
    $validRecord = $saved -is [array] -and $saved.Count -eq 2
    if ($validRecord) {
        foreach ($entry in $saved) {
            if ($entry.DisplayName -ne $broadDisplayName -or
                $entry.Direction -ne 'Inbound' -or $entry.Action -ne 'Allow' -or
                $entry.Enabled.ToString() -ine 'True' -or
                $entry.Program -notmatch '(?i)\\ollama\.exe$') {
                $validRecord = $false
                break
            }
        }
    }
    if (-not $validRecord) {
        throw 'Rollback record failed validation; no firewall change made.'
    }
    if (-not (Get-VenusOllamaRules)) {
        throw 'Venus-scoped Ollama rules are missing; refusing to restore broad rules.'
    }
    foreach ($entry in $saved) {
        if ($PSCmdlet.ShouldProcess('saved Ollama rule', 'restore prior enabled state')) {
            Set-NetFirewallRule -Name $entry.Name -Enabled True
        }
    }
    $restored = 0
    foreach ($entry in $saved) {
        $rule = Get-NetFirewallRule -Name $entry.Name -ErrorAction SilentlyContinue
        if ($rule -and $rule.Enabled -eq 'True') { $restored++ }
    }
    if ($restored -ne $saved.Count) { throw 'Rollback verification failed.' }
    Write-Output 'Verified rollback: original broad Ollama rules restored.'
    exit 0
}

if (-not (Get-VenusOllamaRules)) {
    throw 'Both Venus-scoped TCP/11434 allow rules are required; no change made.'
}
$broad = @(Get-BroadOllamaRules)
if ($broad.Count -ne 2) {
    throw "Expected the two reviewed broad ollama.exe rules; found $($broad.Count). No change made."
}

if ($PreflightOnly) {
    Write-Output 'Preflight passed: two broad app rules identified; Venus-scoped Ollama rules verified; no changes made.'
    exit 0
}

$backupDir = Join-Path $env:ProgramData 'Kai\firewall-backups'
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$backupFile = Join-Path $backupDir ('ollama-rules-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.json')
$backupJson = ConvertTo-Json -InputObject $broad -Depth 4
Set-Content -LiteralPath $backupFile -Value $backupJson -Encoding UTF8
$verifiedJson = Get-Content -LiteralPath $backupFile -Raw
$verified = ConvertFrom-Json -InputObject $verifiedJson
$validRecord = $verified -is [array] -and $verified.Count -eq 2
if ($validRecord) {
    foreach ($entry in $verified) {
        if ($entry.Enabled.ToString() -ine 'True' -or
            $entry.DisplayName -ne $broadDisplayName -or
            $entry.Direction -ne 'Inbound' -or $entry.Action -ne 'Allow') {
            $validRecord = $false
            break
        }
    }
}
if (-not $validRecord) {
    throw 'Rollback record failed verification; no firewall change made.'
}

try {
    foreach ($entry in $verified) {
        if ($PSCmdlet.ShouldProcess('broad Ollama rule', 'disable inbound allow')) {
            Set-NetFirewallRule -Name $entry.Name -Enabled False
        }
    }
} catch {
    $restored = 0
    foreach ($entry in $verified) {
        try {
            Set-NetFirewallRule -Name $entry.Name -Enabled True
            $restored++
        } catch { }
    }
    if ($restored -ne $verified.Count) {
        throw "Firewall update failed and automatic restore was incomplete; use rollback file $backupFile."
    }
    throw "Firewall update failed; original states were restored. Rollback file: $backupFile."
}
$remaining = @(Get-NetFirewallRule -DisplayName $broadDisplayName |
    Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' })
if ($remaining.Count -ne 0 -or -not (Get-VenusOllamaRules)) {
    foreach ($entry in $verified) {
        try { Set-NetFirewallRule -Name $entry.Name -Enabled True } catch { }
    }
    throw 'Post-change verification failed; original broad rules were restored.'
}
$hash = (Get-FileHash -LiteralPath $backupFile -Algorithm SHA256).Hash
Write-Output "Broad Ollama app rules disabled. Verified rollback record: $backupFile (SHA-256 $hash). Venus-only rules remain active."
