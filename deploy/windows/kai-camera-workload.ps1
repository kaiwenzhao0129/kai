param(
    [string]$BindAddress = "100.114.70.81",
    [string]$AllowedClient = "100.68.170.10",
    [int]$Port = 11435,
    [double]$GpuThresholdPercent = 10,
    [int]$SettleSeconds = 15,
    [int]$YieldSeconds = 3,
    [switch]$ModelServerExclusiveToKai,
    [switch]$CheckOnly,
    [switch]$DefinitionsOnly
)

$ErrorActionPreference = "Stop"

if (-not ("KaiForegroundWindow" -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class KaiForegroundWindow {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", EntryPoint="GetWindowLongW")] public static extern int GetWindowStyle(IntPtr hWnd, int index);
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int index);
}
'@
}

function Get-KaiInputDesktopState {
    if (-not ('KaiSessionDesktop' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class KaiSessionDesktop {
    [DllImport("user32.dll", SetLastError=true)]
    public static extern IntPtr OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll", EntryPoint="GetUserObjectInformationW", CharSet=CharSet.Unicode, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool GetUserObjectInformation(IntPtr handle, int index,
        StringBuilder info, uint length, out uint needed);
    [DllImport("user32.dll", SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool CloseDesktop(IntPtr handle);
}
'@
    }
    $desktop = [KaiSessionDesktop]::OpenInputDesktop(0, $false, 0x0001)
    if ($desktop -eq [IntPtr]::Zero) { return 'unknown' }
    try {
        $name = New-Object System.Text.StringBuilder 256
        [uint32]$needed = 0
        if (-not [KaiSessionDesktop]::GetUserObjectInformation(
                $desktop, 2, $name, 512, [ref]$needed)) { return 'unknown' }
        if ($name.ToString() -eq 'Default') { return 'unlocked' }
        return 'locked'
    } catch {
        return 'unknown'
    } finally {
        [void][KaiSessionDesktop]::CloseDesktop($desktop)
    }
}

function Get-Workload {
    $session = Get-KaiInputDesktopState
    if ($session -ne 'unlocked') {
        $reason = if ($session -eq 'locked') {
            'Windows session is locked'
        } else { 'Windows session state is unavailable' }
        return @{ busy = $true; protect_ai = $true; app = $null; reason = $reason }
    }
    $window = [KaiForegroundWindow]::GetForegroundWindow()
    if ($window -eq [IntPtr]::Zero) {
        return @{ busy = $true; protect_ai = $false; app = $null; reason = "foreground workload is unknown" }
    }
    [uint32]$foregroundProcessId = 0
    [void][KaiForegroundWindow]::GetWindowThreadProcessId($window, [ref]$foregroundProcessId)
    $process = Get-Process -Id $foregroundProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        return @{ busy = $true; protect_ai = $false; app = $null; reason = "foreground workload is unknown" }
    }

    $name = $process.ProcessName
    if ($name -match '(?i)^(LockApp|LogonUI|ScreenSaver)$') {
        return @{ busy = $true; protect_ai = $true; app = $name; reason = "Windows session is locked" }
    }
    if ($name -match '(?i)^(Photoshop|Lightroom|LightroomClassic|AfterFX|PremierePro|CameraRaw|Resolve|CaptureOne|TopazPhotoAI)$') {
        return @{ busy = $true; protect_ai = $true; app = $name; reason = "foreground photo/video editor" }
    }

    $rect = New-Object KaiForegroundWindow+RECT
    $fullscreen = $false
    if (-not [KaiForegroundWindow]::GetWindowRect($window, [ref]$rect)) {
        return @{ busy = $true; protect_ai = $false; app = $name; reason = "foreground window geometry is unknown" }
    } else {
        $style = [KaiForegroundWindow]::GetWindowStyle($window, -16)
        $hasCaption = ($style -band 0x00C00000) -ne 0
        $screenWidth = [KaiForegroundWindow]::GetSystemMetrics(0)
        $screenHeight = [KaiForegroundWindow]::GetSystemMetrics(1)
        if ($screenWidth -le 0 -or $screenHeight -le 0) {
            return @{ busy = $true; protect_ai = $false; app = $name; reason = "foreground display is unknown" }
        }
        $fullscreen = -not $hasCaption -and
            ($rect.Right - $rect.Left) -ge ($screenWidth * 0.95) -and
            ($rect.Bottom - $rect.Top) -ge ($screenHeight * 0.95)
    }

    $gpuBusy = $false
    $gpuCheckFailed = $false
    try {
        # Scope the expensive Windows counter enumeration to this foreground
        # PID and the 3D engine. Enumerating every process/engine can take
        # longer than Kai's workload-status request timeout.
        $counterPath = "\GPU Engine(pid_${foregroundProcessId}_*engtype_3D*)\Utilization Percentage"
        $samples = (Get-Counter $counterPath -ErrorAction Stop).CounterSamples
        if (-not $samples -or @($samples | Where-Object {
            [double]::IsNaN($_.CookedValue) -or $_.CookedValue -lt 0 -or $_.CookedValue -gt 100
        }).Count -gt 0) { throw "foreground GPU counter is missing or invalid" }
        $threeD = @($samples | Where-Object {
            $_.InstanceName -match "pid_$foregroundProcessId(?:_|$).*engtype_3D"
        })
        if ($threeD.Count -eq 0) { throw "foreground GPU counter is missing" }
        $gpuBusy = [bool]($threeD | Where-Object {
            $_.InstanceName -match "pid_$foregroundProcessId(?:_|$).*engtype_3D" -and $_.CookedValue -ge 12
        } | Select-Object -First 1)
    } catch {
        $gpuCheckFailed = $true
    }

    if ($gpuCheckFailed) {
        return @{ busy = $true; protect_ai = $false; app = $name; reason = "foreground GPU load unavailable; use whole-card telemetry" }
    }
    if ($gpuBusy -or $fullscreen) {
        return @{ busy = $true; protect_ai = $false; app = $name; reason = "foreground activity detected; use whole-card telemetry" }
    }
    return @{ busy = $false; protect_ai = $false; app = $name; reason = "foreground app is below workload threshold" }
}

# DXGI's adapter LUID is the same identifier in Windows GPU Engine counter
# instance names. PCI vendor/device IDs distinguish the RX 9070 XT (0x7550)
# from the AMD integrated adapter; counter order and phys_N are not identities.
function Get-KaiDxgiAdapters {
    if (-not ('KaiDxgiTelemetry' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public sealed class KaiDxgiAdapterInfo {
    public string Name;
    public uint VendorId, DeviceId, LuidLow;
    public int LuidHigh;
    public ulong DedicatedVideoMemoryBytes;
}
public static class KaiDxgiTelemetry {
    [StructLayout(LayoutKind.Sequential)] private struct Luid { public uint Low; public int High; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] private struct Desc {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Name;
        public uint VendorId, DeviceId, SubSysId, Revision;
        public UIntPtr DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
        public Luid AdapterLuid;
        public uint Flags;
    }
    [DllImport("dxgi.dll", ExactSpelling = true)]
    private static extern int CreateDXGIFactory1(ref Guid iid, out IntPtr factory);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int EnumAdapters1Fn(IntPtr self, uint index, out IntPtr adapter);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetDesc1Fn(IntPtr self, out Desc desc);
    private static T Method<T>(IntPtr obj, int slot) where T : class {
        IntPtr table = Marshal.ReadIntPtr(obj);
        return (T)(object)Marshal.GetDelegateForFunctionPointer(Marshal.ReadIntPtr(table, slot * IntPtr.Size), typeof(T));
    }
    public static KaiDxgiAdapterInfo[] Enumerate() {
        Guid iid = new Guid("770aae78-f26f-4dba-a829-253c83d1b387");
        IntPtr factory;
        Marshal.ThrowExceptionForHR(CreateDXGIFactory1(ref iid, out factory));
        var found = new List<KaiDxgiAdapterInfo>();
        try {
            var enumerate = Method<EnumAdapters1Fn>(factory, 12);
            for (uint index = 0; index < 32; index++) {
                IntPtr adapter;
                int result = enumerate(factory, index, out adapter);
                if (result == unchecked((int)0x887A0002)) break; // DXGI_ERROR_NOT_FOUND
                Marshal.ThrowExceptionForHR(result);
                try {
                    Desc desc;
                    Marshal.ThrowExceptionForHR(Method<GetDesc1Fn>(adapter, 10)(adapter, out desc));
                    found.Add(new KaiDxgiAdapterInfo { Name = desc.Name,
                        VendorId = desc.VendorId, DeviceId = desc.DeviceId,
                        LuidLow = desc.AdapterLuid.Low, LuidHigh = desc.AdapterLuid.High,
                        DedicatedVideoMemoryBytes = desc.DedicatedVideoMemory.ToUInt64() });
                } finally { Marshal.Release(adapter); }
            }
        } finally { Marshal.Release(factory); }
        return found.ToArray();
    }
}
'@
    }
    return [KaiDxgiTelemetry]::Enumerate()
}

function Get-KaiGpuCounterSamples($luid) {
    $path = "\GPU Engine(*luid_${luid}*)\Utilization Percentage"
    return (Get-Counter $path -SampleInterval 1 -MaxSamples 2 -ErrorAction Stop |
        Select-Object -Last 1).CounterSamples
}

function Get-KaiModelProcessIds {
    # Names and parent IDs only. Never read or publish command lines or titles.
    $processes = @(Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,Name -ErrorAction Stop)
    $known = @{}
    foreach ($process in $processes) {
        $known[[int]$process.ProcessId] = $process
    }
    $model = @{}
    foreach ($process in $processes) {
        if ($process.Name -match '(?i)^(ollama|ollama_llama_server|llama-server)\.exe$') {
            $model[[int]$process.ProcessId] = $true
        }
    }
    # Ollama can spawn a model runner under a different executable name.
    $changed = $true
    while ($changed) {
        $changed = $false
        foreach ($process in $processes) {
            $processId = [int]$process.ProcessId
            if (-not $model.ContainsKey($processId) -and
                $model.ContainsKey([int]$process.ParentProcessId)) {
                $model[$processId] = $true
                $changed = $true
            }
        }
    }
    return $model
}

function Get-KaiNvidiaSample {
    $command = Get-Command 'nvidia-smi.exe' -ErrorAction SilentlyContinue
    if (-not $command) { $command = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue }
    if (-not $command) { return @() }
    $rows = @(& $command.Source '--query-gpu=name,utilization.gpu' '--format=csv,noheader,nounits' 2>$null)
    if ($LASTEXITCODE -ne 0) { return @() }
    return $rows
}

function Add-GpuTelemetry($value, [bool]$skipBusy = $false,
        [bool]$exclusiveModelServer = $false) {
    # Telemetry records whole-card utilization; admission is decided separately.
    $value.gpu_utilization_percent = $null
    $value.gpu_vendor = $null
    $value.gpu_name = $null
    $value.gpu_device_id = $null
    $value.gpu_adapter_luid = $null
    $value.gpu_unavailable_reason = $null
    $value.external_gpu_utilization_percent = $null
    $value.gpu_attribution = 'unavailable'
    $value.vram_capacity_mib = $null
    $value.vram_used_mib = $null
    # CheckOnly retains a fast diagnostic path; it is not used for admission.
    # The background sampler still samples whole-card GPU during generic
    # foreground activity so external GPU utilization can decide admission.
    if ($skipBusy -and $value.busy -eq $true) {
        $value.gpu_unavailable_reason = 'GPU sample skipped while PC busy'
        return $value
    }
    try { $adapters = @(Get-KaiDxgiAdapters) } catch {
        $value.gpu_unavailable_reason = 'GPU adapter enumeration unavailable'
        return $value
    }
    $amd = @($adapters | Where-Object { $_.VendorId -eq 0x1002 -and $_.DeviceId -eq 0x7550 })
    if ($amd.Count -eq 1) {
        $adapter = $amd[0]
        $value.gpu_vendor = 'amd'
        $value.gpu_name = $adapter.Name
        $value.gpu_device_id = '0x7550'
        if ($adapter.DedicatedVideoMemoryBytes) {
            $value.vram_capacity_mib = [math]::Round(
                [double]$adapter.DedicatedVideoMemoryBytes / 1048576, 0)
        }
        $luid = ('0x{0:x8}_0x{1:x8}' -f [uint32]$adapter.LuidHigh, [uint32]$adapter.LuidLow)
        $value.gpu_adapter_luid = $luid
        try { $samples = @(Get-KaiGpuCounterSamples $luid) } catch {
            $value.gpu_unavailable_reason = 'target GPU counter unavailable'
            return $value
        }
        $matched = @($samples | Where-Object { $_.InstanceName -match
            "(?i)luid_$luid" -and $_.InstanceName -match 'phys_\d+_eng_\d+_engtype_' })
        if ($matched.Count -eq 0 -or @($matched | Where-Object {
            $_.CookedValue -eq $null -or [double]::IsNaN([double]$_.CookedValue) -or
            $_.CookedValue -lt 0 -or $_.CookedValue -gt 100
        }).Count -gt 0) {
            $value.gpu_unavailable_reason = 'target GPU counter missing or invalid'
            return $value
        }
        # Match Task Manager's busiest-engine convention. Sum process shares
        # for each physical engine, then take the maximum across engines.
        $engineTotals = @{}
        foreach ($sample in $matched) {
            [void]($sample.InstanceName -match '(?i)phys_(\d+)_eng_(\d+)_engtype_')
            $engine = "$($Matches[1]):$($Matches[2])"
            if (-not $engineTotals.ContainsKey($engine)) { $engineTotals[$engine] = 0.0 }
            $engineTotals[$engine] += [double]$sample.CookedValue
        }
        $peak = ($engineTotals.Values | Measure-Object -Maximum).Maximum
        $value.gpu_utilization_percent = [math]::Round([math]::Min(100, [double]$peak), 1)
        try { $modelPids = Get-KaiModelProcessIds } catch {
            $value.gpu_unavailable_reason = 'GPU process attribution unavailable'
            return $value
        }
        $external = @{}
        $modelServerActivity = $false
        foreach ($sample in $matched) {
            if ($sample.InstanceName -notmatch '(?i)pid_(\d+)_') {
                $value.gpu_unavailable_reason = 'GPU process attribution unavailable'
                return $value
            }
            if ($modelPids.ContainsKey([int]$Matches[1])) {
                if ($sample.CookedValue -gt 0) { $modelServerActivity = $true }
                continue
            }
            [void]($sample.InstanceName -match '(?i)phys_(\d+)_eng_(\d+)_engtype_')
            $engine = "$($Matches[1]):$($Matches[2])"
            if (-not $external.ContainsKey($engine)) { $external[$engine] = 0.0 }
            $external[$engine] += [double]$sample.CookedValue
        }
        $externalPeak = if ($external.Count) {
            ($external.Values | Measure-Object -Maximum).Maximum
        } else { 0.0 }
        $value.external_gpu_utilization_percent = [math]::Round(
            [math]::Min(100, [double]$externalPeak), 1)
        if ($modelServerActivity -and -not $exclusiveModelServer) {
            $value.gpu_unavailable_reason = 'model server ownership is unverified'
            return $value
        }
        $value.gpu_attribution = 'excludes_kai_model_processes'
        return $value
    }
    if ($amd.Count -gt 1) {
        $value.gpu_unavailable_reason = 'target AMD adapter is ambiguous'
        return $value
    }
    $nvidia = @($adapters | Where-Object { $_.VendorId -eq 0x10de })
    if ($nvidia.Count -eq 1) {
        $value.gpu_vendor = 'nvidia'
        $value.gpu_name = $nvidia[0].Name
        $value.gpu_device_id = ('0x{0:x4}' -f [uint32]$nvidia[0].DeviceId)
        $value.gpu_adapter_luid = ('0x{0:x8}_0x{1:x8}' -f
            [uint32]$nvidia[0].LuidHigh, [uint32]$nvidia[0].LuidLow)
        try { $rows = @(Get-KaiNvidiaSample) } catch { $rows = @() }
        if ($rows.Count -eq 1) {
            $parts = ([string]$rows[0]).Split(',', 2)
            $parsed = 0.0
            if ($parts.Count -eq 2 -and [double]::TryParse($parts[1].Trim(),
                    [Globalization.NumberStyles]::Float,
                    [Globalization.CultureInfo]::InvariantCulture, [ref]$parsed) -and
                $parsed -ge 0 -and $parsed -le 100) {
                $value.gpu_utilization_percent = [math]::Round($parsed, 1)
                return $value
            }
        }
        $value.gpu_unavailable_reason = 'NVIDIA utilization unavailable'
        return $value
    }
    $value.gpu_unavailable_reason = if ($nvidia.Count -gt 1) {
        'NVIDIA adapter is ambiguous'
    } else { 'target GPU adapter unavailable' }
    return $value
}

function Get-KaiMachinePressure {
    $cpu = (Get-Counter '\Processor(_Total)\% Processor Time' -ErrorAction Stop).CounterSamples[0].CookedValue
    $os = Get-CimInstance Win32_OperatingSystem -Property TotalVisibleMemorySize,FreePhysicalMemory -ErrorAction Stop
    if ($null -eq $cpu -or [double]::IsNaN([double]$cpu) -or $cpu -lt 0 -or $cpu -gt 100 -or
        $null -eq $os.FreePhysicalMemory -or $null -eq $os.TotalVisibleMemorySize -or
        $os.FreePhysicalMemory -gt $os.TotalVisibleMemorySize) {
        throw 'machine pressure counters invalid'
    }
    return @{ cpu_utilization_percent = [math]::Round([double]$cpu, 1)
        ram_available_mib = [math]::Round([double]$os.FreePhysicalMemory / 1024, 0)
        ram_used_mib = [math]::Round(
            ([double]$os.TotalVisibleMemorySize - [double]$os.FreePhysicalMemory) / 1024, 0) }
}

function Update-KaiAdmission($sample, $state, [datetime]$now,
        [double]$threshold, [int]$settleSeconds, [int]$yieldSeconds) {
    if ($threshold -le 0 -or $threshold -gt 100 -or $settleSeconds -lt 1 -or
        $yieldSeconds -lt 0) { throw 'invalid GPU sharing policy' }
    if ($null -ne $state.last_sample_at) {
        $gap = ($now - $state.last_sample_at).TotalSeconds
        if ($gap -le 0 -or $gap -gt 10) {
            $state.below_since = $null
            $state.above_since = $null
        }
    }
    $state.last_sample_at = $now
    $sample.gpu_eligible = $false
    $sample.yield_requested = $false
    $gpu = $sample.external_gpu_utilization_percent
    $gpuUnknown = $sample.gpu_attribution -ne 'excludes_kai_model_processes' -or
        $null -eq $gpu
    if ($gpuUnknown) {
        $state.below_since = $null; $state.above_since = $null
        $sample.busy = $true
        $sample.reason = 'GPU attribution unavailable'
        return $sample
    }
    if ($gpu -ge $threshold) {
        $state.below_since = $null
        if ($null -eq $state.above_since) { $state.above_since = $now }
        $sample.busy = $true
        $sample.reason = 'non-Kai GPU use is at or above the sharing threshold'
        $sample.yield_requested = ($now - $state.above_since).TotalSeconds -ge $yieldSeconds
        return $sample
    }
    if ($null -eq $sample.cpu_utilization_percent -or
        $null -eq $sample.ram_available_mib) {
        $state.below_since = $null; $state.above_since = $null
        $sample.busy = $true
        $sample.reason = 'machine pressure unavailable'
        return $sample
    }
    # The legacy foreground probe cannot measure the whole card and can fail
    # even when the independent adapter counters are healthy. Treat only
    # positively identified lock/editor sessions as protected. Let the
    # external-GPU threshold decide generic/fullscreen/unknown foreground use.
    if ($sample.protect_ai -eq $true) {
        $state.below_since = $null
        if ($null -eq $state.above_since) { $state.above_since = $now }
        $sample.busy = $true
        $sample.reason = 'protected lock or photo/video editing activity'
        $sample.yield_requested = ($now - $state.above_since).TotalSeconds -ge $yieldSeconds
        return $sample
    }
    if ($sample.cpu_utilization_percent -ge 80 -or
        $sample.ram_available_mib -lt 4096) {
        $state.below_since = $null
        if ($null -eq $state.above_since) { $state.above_since = $now }
        $sample.busy = $true
        $sample.reason = 'CPU or RAM pressure'
        $sample.yield_requested = ($now - $state.above_since).TotalSeconds -ge $yieldSeconds
        return $sample
    }
    $state.above_since = $null
    if ($null -eq $state.below_since) { $state.below_since = $now }
    $sample.gpu_eligible = ($now - $state.below_since).TotalSeconds -ge $settleSeconds
    $sample.busy = -not $sample.gpu_eligible
    $sample.reason = if ($sample.gpu_eligible) {
        'non-Kai GPU use remained below threshold through settling interval'
    } else { 'waiting for continuous low non-Kai GPU use' }
    return $sample
}

function Get-KaiCachedStatus($path, $instanceId, [datetime]$now,
        [int]$maxAgeSeconds = 12) {
    try {
        $sample = Get-Content -LiteralPath $path -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
        $time = [datetime]::Parse($sample.sampled_at,
            [Globalization.CultureInfo]::InvariantCulture,
            [Globalization.DateTimeStyles]::AdjustToUniversal)
        $age = ($now.ToUniversalTime() - $time).TotalSeconds
        if ($sample.instance_id -ne $instanceId -or $age -lt 0 -or
            $age -gt $maxAgeSeconds -or $sample.busy -isnot [bool]) {
            throw 'sample is stale or invalid'
        }
        $sample.PSObject.Properties.Remove('instance_id')
        $sample | Add-Member -NotePropertyName age_seconds -NotePropertyValue ([math]::Round($age, 1))
        $sample | Add-Member -NotePropertyName telemetry_state -NotePropertyValue 'fresh'
        return $sample
    } catch {
        return @{ busy = $true; gpu_eligible = $false; state = 'unavailable'
            telemetry_state = 'unavailable'; sampled_at = $null; age_seconds = $null
            reason = 'workload sample missing, stale, or invalid' }
    }
}

function Start-KaiSampler($source, $path, $instanceId, [double]$threshold,
        [int]$settleSeconds, [int]$yieldSeconds,
        [bool]$exclusiveModelServer = $false) {
    return Start-Job -ArgumentList $source,$path,$instanceId,$threshold,$settleSeconds,$yieldSeconds,$exclusiveModelServer -ScriptBlock {
        param($source,$path,$instanceId,$threshold,$settleSeconds,$yieldSeconds,$exclusiveModelServer)
        . $source -DefinitionsOnly
        $state = @{ below_since = $null; above_since = $null }
        while ($true) {
            $now = [datetime]::UtcNow
            try {
                $sample = Add-GpuTelemetry (Get-Workload) $false $exclusiveModelServer
            } catch {
                $sample = @{ busy = $true; gpu_attribution = 'unavailable'
                    external_gpu_utilization_percent = $null }
            }
            try {
                $pressure = Get-KaiMachinePressure
                $sample.cpu_utilization_percent = $pressure.cpu_utilization_percent
                $sample.ram_used_mib = $pressure.ram_used_mib
                $sample.ram_available_mib = $pressure.ram_available_mib
            } catch {
                $sample.cpu_utilization_percent = $null
                $sample.ram_used_mib = $null
                $sample.ram_available_mib = $null
            }
            $sample = Update-KaiAdmission $sample $state $now $threshold $settleSeconds $yieldSeconds
            $sample.Remove('app')
            $sample.Remove('protect_ai')
            $sample.sampled_at = $now.ToString('o')
            $sample.instance_id = $instanceId
            $temporary = "$path.$instanceId.tmp"
            try {
                [IO.File]::WriteAllText($temporary, ($sample | ConvertTo-Json -Compress))
                Move-Item -LiteralPath $temporary -Destination $path -Force
            } catch { }
            Start-Sleep -Seconds 1
        }
    }
}

function Write-KaiStartupLog($message) {
    # Startup events only: no foreground app, process, request, or secret data.
    $path = Join-Path $env:ProgramData 'Kai\workload-startup.log'
    try {
        if (Test-Path -LiteralPath $path) {
            if ((Get-Item -LiteralPath $path).Length -gt 262144) {
                Move-Item -LiteralPath $path -Destination "$path.1" -Force
            }
        }
        Add-Content -LiteralPath $path -Value ("{0:u} {1}" -f (Get-Date), $message)
    } catch { }
}

function Start-KaiListenerWithRetry($address, $listenPort, [int]$attempts = 12,
        [int]$delaySeconds = 5,
        [scriptblock]$factory = { param($ip, $port)
            [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Parse($ip), $port)
        },
        [scriptblock]$sleep = { param($seconds) Start-Sleep -Seconds $seconds },
        [scriptblock]$log = { param($message) Write-KaiStartupLog $message }) {
    if ($attempts -lt 1 -or $delaySeconds -lt 0) { throw 'invalid listener retry settings' }
    for ($attempt = 1; $attempt -le $attempts; $attempt++) {
        $listener = & $factory $address $listenPort
        try {
            $listener.Start()
            & $log 'listener started'
            return $listener
        } catch {
            $failure = $_.Exception
            while ($failure.InnerException) { $failure = $failure.InnerException }
            $code = if ($failure -is [System.Net.Sockets.SocketException]) {
                $failure.SocketErrorCode
            } else { $null }
            $listener.Stop()
            if ($code -eq [System.Net.Sockets.SocketError]::AddressNotAvailable -and
                $attempt -lt $attempts) {
                & $log "bind address unavailable; retry $attempt/$attempts"
                & $sleep $delaySeconds
                continue
            }
            if ($code) {
                & $log "listener failed: socket $code"
                throw
            }
            & $log 'listener failed: unexpected startup error'
            throw
        }
    }
}

if ($DefinitionsOnly) { return }

if ($CheckOnly) {
    $check = Add-GpuTelemetry (Get-Workload) $true
    $check.Remove('app')
    $check.Remove('protect_ai')
    $check | ConvertTo-Json -Compress
    exit 0
}

$listener = Start-KaiListenerWithRetry $BindAddress $Port
$cachePath = Join-Path $env:ProgramData 'Kai\workload-status.json'
$instanceId = [guid]::NewGuid().ToString('N')
$sampler = $null
try {
    $sampler = Start-KaiSampler $PSCommandPath $cachePath $instanceId `
        $GpuThresholdPercent $SettleSeconds $YieldSeconds $ModelServerExclusiveToKai.IsPresent
    while ($true) {
        $client = $listener.AcceptTcpClient()
        try {
            if ($sampler.State -ne 'Running') {
                Write-KaiStartupLog 'background sampler stopped'
                throw 'background sampler stopped'
            }
            $remote = $client.Client.RemoteEndPoint.Address.ToString()
            $reader = [System.IO.StreamReader]::new($client.GetStream())
            $requestLine = $reader.ReadLine()
            while (($header = $reader.ReadLine()) -ne $null -and $header -ne '') { }
            $status = 200
            if ($remote -ne $AllowedClient -or $requestLine -notmatch '^GET /status(?:\?| )') {
                $status = 403
                $body = @{ busy = $true; app = $null; reason = "request refused" }
            } else {
                $body = Get-KaiCachedStatus $cachePath $instanceId ([datetime]::UtcNow)
            }
            $json = $body | ConvertTo-Json -Compress
            $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
            $stream = $client.GetStream()
            $head = "HTTP/1.1 $status $(if ($status -eq 200) { 'OK' } else { 'Forbidden' })`r`nContent-Type: application/json`r`nCache-Control: no-store`r`nContent-Length: $($bytes.Length)`r`nConnection: close`r`n`r`n"
            $headerBytes = [System.Text.Encoding]::ASCII.GetBytes($head)
            $stream.Write($headerBytes, 0, $headerBytes.Length)
            $stream.Write($bytes, 0, $bytes.Length)
            $stream.Flush()
        } finally {
            $client.Dispose()
        }
    }
} finally {
    if ($sampler) {
        Stop-Job $sampler -ErrorAction SilentlyContinue
        Remove-Job $sampler -Force -ErrorAction SilentlyContinue
    }
    $listener.Stop()
}
