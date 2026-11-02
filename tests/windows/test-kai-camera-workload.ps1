$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\..\deploy\windows\kai-camera-workload.ps1') -DefinitionsOnly

$script:checks = 0
function Assert-Kai($condition, $message) {
    if (-not $condition) { throw "FAILED: $message" }
    $script:checks++
}
function New-Value { return @{ busy = $true; app = $null; reason = 'unknown' } }
function New-Adapter($vendor, $device, $low, $name) {
    return [pscustomobject]@{ VendorId=$vendor; DeviceId=$device;
        LuidHigh=0; LuidLow=$low; Name=$name }
}

$script:amd = New-Adapter 0x1002 0x7550 0x151aa 'AMD Radeon RX 9070 XT'
$script:integrated = New-Adapter 0x1002 0x13c0 0x173d6 'AMD Radeon(TM) Graphics'
function Get-KaiDxgiAdapters { return @($script:amd, $script:integrated) }
function Get-KaiGpuCounterSamples($luid) {
    return @(
        [pscustomobject]@{InstanceName='pid_1_luid_0x00000000_0x000151aa_phys_0_eng_0_engtype_3D';CookedValue=21.0},
        [pscustomobject]@{InstanceName='pid_2_luid_0x00000000_0x000151aa_phys_0_eng_0_engtype_3D';CookedValue=19.0},
        [pscustomobject]@{InstanceName='pid_3_luid_0x00000000_0x000151aa_phys_0_eng_1_engtype_Copy';CookedValue=12.0},
        [pscustomobject]@{InstanceName='pid_4_luid_0x00000000_0x000173d6_phys_0_eng_0_engtype_3D';CookedValue=95.0}
    )
}
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($value.gpu_vendor -eq 'amd' -and $value.gpu_device_id -eq '0x7550') 'RX selected by PCI identity'
Assert-Kai ($value.gpu_adapter_luid -eq '0x00000000_0x000151aa') 'RX LUID exported'
Assert-Kai ($value.gpu_utilization_percent -eq 40.0) 'process shares combine by engine; iGPU excluded'
Assert-Kai ($value.busy -eq $true) 'telemetry does not change busy state'

function Get-KaiGpuCounterSamples($luid) { return @() }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($null -eq $value.gpu_utilization_percent -and
    $value.gpu_unavailable_reason -eq 'target GPU counter missing or invalid') 'missing counter is unavailable'
function Get-KaiGpuCounterSamples($luid) {
    return ,([pscustomobject]@{InstanceName='pid_1_luid_0x00000000_0x000151aa_phys_0_eng_0_engtype_3D';CookedValue=-1})
}
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($null -eq $value.gpu_utilization_percent -and $value.gpu_unavailable_reason) 'invalid counter is unavailable'
function Get-KaiGpuCounterSamples($luid) { throw 'counter disabled' }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($value.gpu_unavailable_reason -eq 'target GPU counter unavailable') 'counter error is explained'
function Get-KaiDxgiAdapters { return @($script:amd, $script:amd) }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($null -eq $value.gpu_utilization_percent -and
    $value.gpu_unavailable_reason -eq 'target AMD adapter is ambiguous') 'ambiguous RX is not guessed'

$script:nvidia = New-Adapter 0x10de 0x220a 0x11111 'NVIDIA GeForce RTX 3080'
function Get-KaiDxgiAdapters { return ,$script:nvidia }
function Get-KaiNvidiaSample { return 'NVIDIA GeForce RTX 3080, 37.5' }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($value.gpu_vendor -eq 'nvidia' -and $value.gpu_utilization_percent -eq 37.5) 'NVIDIA provider retained'
function Get-KaiNvidiaSample { return @() }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($null -eq $value.gpu_utilization_percent -and
    $value.gpu_unavailable_reason -eq 'NVIDIA utilization unavailable') 'missing NVIDIA result is unavailable'
function Get-KaiDxgiAdapters { throw 'no DXGI' }
$value = Add-GpuTelemetry (New-Value)
Assert-Kai ($value.gpu_unavailable_reason -eq 'GPU adapter enumeration unavailable') 'DXGI failure is explained'

# A foreground PID with no resolvable process is unknown, never idle.
function Get-Process { param($Id, $ErrorAction) return $null }
$workload = Get-Workload
Assert-Kai ($workload.busy -eq $true) 'unknown foreground stays busy'

$script:starts = 0
$script:stops = 0
$script:messages = @()
$factory = {
    param($ip, $port)
    $listener = [pscustomobject]@{}
    $listener | Add-Member ScriptMethod Start {
        $script:starts++
        if ($script:starts -lt 3) {
            throw ([System.Net.Sockets.SocketException]::new(10049))
        }
    }
    $listener | Add-Member ScriptMethod Stop { $script:stops++ }
    return $listener
}
$sleep = { param($seconds) }
$log = { param($message) $script:messages += $message }
$listener = Start-KaiListenerWithRetry '100.114.70.81' 11435 3 0 $factory $sleep $log
Assert-Kai ($script:starts -eq 3 -and $script:stops -eq 2) 'temporary bind failure retries and cleans up'
Assert-Kai ($script:messages.Count -eq 3 -and $script:messages[2] -eq 'listener started') 'retry and success logged safely'
$listener.Stop()
Assert-Kai ($script:stops -eq 3) 'successful listener can be stopped'

$script:starts = 0; $script:stops = 0; $script:messages = @()
$factory = {
    param($ip, $port)
    $listener = [pscustomobject]@{}
    $listener | Add-Member ScriptMethod Start {
        $script:starts++
        throw ([System.Net.Sockets.SocketException]::new(10049))
    }
    $listener | Add-Member ScriptMethod Stop { $script:stops++ }
    return $listener
}
$failed = $false
try { [void](Start-KaiListenerWithRetry '100.114.70.81' 11435 3 0 $factory $sleep $log) }
catch { $failed = $true }
Assert-Kai ($failed -and $script:starts -eq 3 -and $script:stops -eq 3) 'retry bound and cleanup'
Assert-Kai ($script:messages[-1] -match 'AddressNotAvailable') 'terminal failure logged without private activity'

Write-Output "Passed $script:checks workload telemetry/startup assertions"
