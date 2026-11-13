$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\..\deploy\windows\kai-camera-workload.ps1') -DefinitionsOnly

$script:checks = 0
function Assert-Kai($condition, $message) {
    if (-not $condition) { throw "FAILED: $message" }
    $script:checks++
}
function New-Value { return @{ busy = $false; app = $null; reason = 'idle' } }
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
$originalModelProcessIds = ${function:Get-KaiModelProcessIds}
function Get-KaiModelProcessIds { return @{ 1 = $true } }
$value = Add-GpuTelemetry (New-Value) $false $true
Assert-Kai ($value.gpu_vendor -eq 'amd' -and $value.gpu_device_id -eq '0x7550') 'RX selected by PCI identity'
Assert-Kai ($value.gpu_adapter_luid -eq '0x00000000_0x000151aa') 'RX LUID exported'
Assert-Kai ($value.gpu_utilization_percent -eq 40.0) 'process shares combine by engine; iGPU excluded'
Assert-Kai ($value.external_gpu_utilization_percent -eq 19.0 -and
    $value.gpu_attribution -eq 'excludes_kai_model_processes') 'Kai model PID excluded from external utilization'
Assert-Kai ($value.busy -eq $false) 'telemetry does not change idle state'
$shared = Add-GpuTelemetry (New-Value)
Assert-Kai ($shared.gpu_attribution -eq 'unavailable' -and
    $shared.gpu_unavailable_reason -eq 'model server ownership is unverified') 'shared Ollama GPU use fails closed by default'

function Get-CimInstance {
    return @(
        [pscustomobject]@{ProcessId=10;ParentProcessId=1;Name='ollama.exe'},
        [pscustomobject]@{ProcessId=11;ParentProcessId=10;Name='model-runner.exe'},
        [pscustomobject]@{ProcessId=12;ParentProcessId=1;Name='game.exe'}
    )
}
Set-Item function:Get-KaiModelProcessIds $originalModelProcessIds
$ids = Get-KaiModelProcessIds
Assert-Kai ($ids.ContainsKey(10) -and $ids.ContainsKey(11) -and
    -not $ids.ContainsKey(12)) 'Ollama descendants excluded without reading command lines'
function Get-KaiModelProcessIds { return @{ 1 = $true } }

# A busy result must respond without expensive GPU probes. GPU utilization is
# explicitly unavailable, not zero or a copied value from an older request.
function Get-KaiDxgiAdapters { throw 'GPU provider should not be called' }
$value = Add-GpuTelemetry @{ busy = $true; app = $null; reason = 'busy' } $true
Assert-Kai ($value.busy -eq $true) 'busy workload remains busy'
Assert-Kai ($null -eq $value.gpu_utilization_percent -and
    $value.gpu_unavailable_reason -eq 'GPU sample skipped while PC busy') 'busy GPU sample is explicitly skipped'
function Get-KaiDxgiAdapters { return @($script:amd, $script:integrated) }

$now = [datetime]::UtcNow
$state = @{ below_since = $null; above_since = $null }
function New-PolicySample($gpu) {
    return @{ busy = $false; gpu_attribution = 'excludes_kai_model_processes'
        external_gpu_utilization_percent = $gpu; cpu_utilization_percent = 20
        ram_available_mib = 10000 }
}
$first = Update-KaiAdmission (New-PolicySample 9.9) $state $now 10 15 3
Assert-Kai ($first.busy -and -not $first.gpu_eligible) 'first subthreshold sample waits'
$gapState = @{ below_since = $null; above_since = $null }
[void](Update-KaiAdmission (New-PolicySample 1) $gapState $now 10 15 3)
$gap = Update-KaiAdmission (New-PolicySample 1) $gapState $now.AddSeconds(15) 10 15 3
Assert-Kai ($gap.busy -and -not $gap.gpu_eligible) 'missing samples reset settling window'
[void](Update-KaiAdmission (New-PolicySample 9.9) $state $now.AddSeconds(5) 10 15 3)
[void](Update-KaiAdmission (New-PolicySample 9.9) $state $now.AddSeconds(10) 10 15 3)
$ready = Update-KaiAdmission (New-PolicySample 9.9) $state $now.AddSeconds(15) 10 15 3
Assert-Kai (-not $ready.busy -and $ready.gpu_eligible) 'continuous subthreshold interval admits'
$at = Update-KaiAdmission (New-PolicySample 10) $state $now.AddSeconds(16) 10 15 3
Assert-Kai ($at.busy -and -not $at.yield_requested) 'at threshold immediately blocks admission'
$above = Update-KaiAdmission (New-PolicySample 12) $state $now.AddSeconds(19) 10 15 3
Assert-Kai ($above.busy -and $above.yield_requested) 'confirmed external use requests yield'
$withoutCpu = New-PolicySample 12; $withoutCpu.cpu_utilization_percent = $null
Assert-Kai ((Update-KaiAdmission $withoutCpu $state $now.AddSeconds(20) 10 15 3).yield_requested) 'known external GPU pressure yields even if CPU counter fails'
$own = Update-KaiAdmission (New-PolicySample 2) $state $now.AddSeconds(20) 10 15 3
Assert-Kai ($own.busy -and -not $own.yield_requested) 'Kai-only GPU work does not trigger yield'
$unknown = New-PolicySample 0; $unknown.gpu_attribution = 'unavailable'
Assert-Kai ((Update-KaiAdmission $unknown $state $now 10 15 3).busy) 'unknown attribution fails closed'
$pressure = New-PolicySample 0; $pressure.cpu_utilization_percent = 90
Assert-Kai ((Update-KaiAdmission $pressure $state $now 10 15 3).busy) 'CPU pressure blocks admission'
$pressure = New-PolicySample 0; $pressure.ram_available_mib = 1000
Assert-Kai ((Update-KaiAdmission $pressure $state $now 10 15 3).busy) 'RAM pressure blocks admission'
$foregroundState = @{ below_since = $null; above_since = $null }
$foreground = New-PolicySample 1; $foreground.busy = $true
[void](Update-KaiAdmission $foreground $foregroundState $now 10 15 3)
[void](Update-KaiAdmission $foreground $foregroundState $now.AddSeconds(5) 10 15 3)
[void](Update-KaiAdmission $foreground $foregroundState $now.AddSeconds(10) 10 15 3)
$foreground = Update-KaiAdmission $foreground $foregroundState $now.AddSeconds(15) 10 15 3
Assert-Kai (-not $foreground.busy -and $foreground.gpu_eligible) 'generic foreground busy signal does not override low whole-card GPU use'
$protectedState = @{ below_since = $null; above_since = $null }
$protected = New-PolicySample 1; $protected.protect_ai = $true
$firstProtected = Update-KaiAdmission $protected $protectedState $now 10 15 3
Assert-Kai ($firstProtected.busy -and -not $firstProtected.yield_requested) 'known lock/editor activity blocks immediately'
$protected = New-PolicySample 1; $protected.protect_ai = $true
$confirmedProtected = Update-KaiAdmission $protected $protectedState $now.AddSeconds(3) 10 15 3
Assert-Kai ($confirmedProtected.yield_requested) 'protected lock/editor activity requests yield after grace period'
$cacheFile = Join-Path $env:TEMP ('kai-workload-test-' + [guid]::NewGuid().ToString('N') + '.json')
$instance = 'test-instance'
@{ busy = $false; instance_id = $instance; sampled_at = $now.ToString('o') } |
    ConvertTo-Json | Set-Content -LiteralPath $cacheFile
Assert-Kai ((Get-KaiCachedStatus $cacheFile $instance $now).telemetry_state -eq 'fresh') 'fresh cached sample accepted'
Assert-Kai ((Get-KaiCachedStatus $cacheFile $instance $now.AddSeconds(13)).busy) 'stale cache fails closed'
Assert-Kai ((Get-KaiCachedStatus $cacheFile 'other-instance' $now).busy) 'prior task cache fails closed'
Remove-Item -LiteralPath $cacheFile

# Exercise Start-Job/cache lifecycle with synthetic values only. This never
# probes hardware, binds a listener, or starts the installed scheduled task.
$mockSource = Join-Path $env:TEMP ('kai-workload-mock-' + [guid]::NewGuid().ToString('N') + '.ps1')
$mockCache = Join-Path $env:TEMP ('kai-workload-cache-' + [guid]::NewGuid().ToString('N') + '.json')
@'
param([switch]$DefinitionsOnly)
function Get-Workload { return @{busy=$false; app='private-app'; protect_ai=$true; reason='mock idle'} }
function Add-GpuTelemetry($value) {
    $value.gpu_attribution='excludes_kai_model_processes'
    $value.external_gpu_utilization_percent=1.0
    return $value
}
function Get-KaiMachinePressure {
    return @{cpu_utilization_percent=10.0;ram_used_mib=1000;ram_available_mib=10000}
}
function Update-KaiAdmission($sample,$state,[datetime]$now,$threshold,$settle,$yield) {
    $sample.gpu_eligible=$true
    return $sample
}
'@ | Set-Content -LiteralPath $mockSource
$job = $null
try {
    $job = Start-KaiSampler $mockSource $mockCache 'mock-instance' 10 15 3
    $cached = $null
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 200
        $cached = Get-KaiCachedStatus $mockCache 'mock-instance' ([datetime]::UtcNow)
        if ($cached.telemetry_state -eq 'fresh') { break }
    }
    Assert-Kai ($cached.telemetry_state -eq 'fresh' -and $cached.gpu_eligible) 'background sampler writes fresh synthetic cache'
    Assert-Kai ($cached.PSObject.Properties.Name -notcontains 'app' -and
        $cached.PSObject.Properties.Name -notcontains 'protect_ai') 'cached status excludes foreground identity and internal protection flag'
    Assert-Kai ($job.State -eq 'Running') 'background sampler remains running until stopped'
} finally {
    if ($job) { Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $mockSource -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $mockCache -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath "$mockCache.mock-instance.tmp" -ErrorAction SilentlyContinue
}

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

# Locked or unverified Windows input desktops always protect PC inference.
function Get-KaiInputDesktopState { return 'locked' }
$lockedSession = Get-Workload
Assert-Kai ($lockedSession.busy -and $lockedSession.protect_ai -and
    $lockedSession.reason -eq 'Windows session is locked') 'locked Windows desktop always protects PC inference'
function Get-KaiInputDesktopState { return 'unknown' }
$unknownSession = Get-Workload
Assert-Kai ($unknownSession.busy -and $unknownSession.protect_ai) 'unknown Windows desktop state fails closed'
function Get-KaiInputDesktopState { return 'unlocked' }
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
