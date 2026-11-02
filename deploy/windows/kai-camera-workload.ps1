param(
    [string]$BindAddress = "100.114.70.81",
    [string]$AllowedClient = "100.68.170.10",
    [int]$Port = 11435,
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

function Get-Workload {
    $window = [KaiForegroundWindow]::GetForegroundWindow()
    if ($window -eq [IntPtr]::Zero) {
        return @{ busy = $true; app = $null; reason = "foreground workload is unknown" }
    }
    [uint32]$foregroundProcessId = 0
    [void][KaiForegroundWindow]::GetWindowThreadProcessId($window, [ref]$foregroundProcessId)
    $process = Get-Process -Id $foregroundProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        return @{ busy = $true; app = $null; reason = "foreground workload is unknown" }
    }

    $name = $process.ProcessName
    if ($name -match '(?i)^(LockApp|LogonUI|ScreenSaver)$') {
        return @{ busy = $true; app = $name; reason = "Windows session is locked" }
    }
    if ($name -match '(?i)^(Photoshop|Lightroom|LightroomClassic|AfterFX|PremierePro|CameraRaw|Resolve|CaptureOne|TopazPhotoAI)$') {
        return @{ busy = $true; app = $name; reason = "foreground photo/video editor" }
    }

    $rect = New-Object KaiForegroundWindow+RECT
    $fullscreen = $false
    if (-not [KaiForegroundWindow]::GetWindowRect($window, [ref]$rect)) {
        return @{ busy = $true; app = $name; reason = "foreground window geometry is unknown" }
    } else {
        $style = [KaiForegroundWindow]::GetWindowStyle($window, -16)
        $hasCaption = ($style -band 0x00C00000) -ne 0
        $screenWidth = [KaiForegroundWindow]::GetSystemMetrics(0)
        $screenHeight = [KaiForegroundWindow]::GetSystemMetrics(1)
        if ($screenWidth -le 0 -or $screenHeight -le 0) {
            return @{ busy = $true; app = $name; reason = "foreground display is unknown" }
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
        return @{ busy = $true; app = $name; reason = "GPU load could not be verified; pausing camera" }
    }
    if ($gpuBusy -or $fullscreen) {
        return @{ busy = $true; app = $name; reason = "fullscreen or GPU-heavy foreground app" }
    }
    return @{ busy = $false; app = $name; reason = "foreground app is below workload threshold" }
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
                        LuidLow = desc.AdapterLuid.Low, LuidHigh = desc.AdapterLuid.High });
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

function Get-KaiNvidiaSample {
    $command = Get-Command 'nvidia-smi.exe' -ErrorAction SilentlyContinue
    if (-not $command) { $command = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue }
    if (-not $command) { return @() }
    $rows = @(& $command.Source '--query-gpu=name,utilization.gpu' '--format=csv,noheader,nounits' 2>$null)
    if ($LASTEXITCODE -ne 0) { return @() }
    return $rows
}

function Add-GpuTelemetry($value) {
    # Telemetry never changes Get-Workload's conservative busy decision.
    $value.gpu_utilization_percent = $null
    $value.gpu_vendor = $null
    $value.gpu_name = $null
    $value.gpu_device_id = $null
    $value.gpu_adapter_luid = $null
    $value.gpu_unavailable_reason = $null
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
    (Add-GpuTelemetry (Get-Workload)) | ConvertTo-Json -Compress
    exit 0
}

$listener = Start-KaiListenerWithRetry $BindAddress $Port
try {
    while ($true) {
        $client = $listener.AcceptTcpClient()
        try {
            $remote = $client.Client.RemoteEndPoint.Address.ToString()
            $reader = [System.IO.StreamReader]::new($client.GetStream())
            $requestLine = $reader.ReadLine()
            while (($header = $reader.ReadLine()) -ne $null -and $header -ne '') { }
            $status = 200
            if ($remote -ne $AllowedClient -or $requestLine -notmatch '^GET /status(?:\?| )') {
                $status = 403
                $body = @{ busy = $true; app = $null; reason = "request refused" }
            } else {
                $body = Add-GpuTelemetry (Get-Workload)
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
    $listener.Stop()
}
