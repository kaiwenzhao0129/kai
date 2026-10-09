param(
    [string]$BindAddress = "100.114.70.81",
    [string]$AllowedClient = "100.68.170.10",
    [int]$Port = 11435,
    [switch]$CheckOnly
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
        return @{ busy = $false; app = $null; reason = "desktop idle" }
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
    if ([KaiForegroundWindow]::GetWindowRect($window, [ref]$rect)) {
        $style = [KaiForegroundWindow]::GetWindowStyle($window, -16)
        $hasCaption = ($style -band 0x00C00000) -ne 0
        $screenWidth = [KaiForegroundWindow]::GetSystemMetrics(0)
        $screenHeight = [KaiForegroundWindow]::GetSystemMetrics(1)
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
        $gpuBusy = [bool]($samples | Where-Object {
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

function Add-GpuTelemetry($value) {
    # Best effort only: inability to read GPU counters must not change the
    # foreground safety decision above.
    $value.gpu_utilization_percent = $null
    $value.gpu_vendor = $null
    $value.gpu_name = $null
    $nvidiaSmi = Get-Command 'nvidia-smi.exe' -ErrorAction SilentlyContinue
    if (-not $nvidiaSmi) { $nvidiaSmi = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue }
    if ($nvidiaSmi) {
        try {
            $raw = @(& $nvidiaSmi.Source '--query-gpu=name,utilization.gpu' '--format=csv,noheader,nounits' 2>$null)
            if ($LASTEXITCODE -eq 0 -and $raw.Count -gt 0) {
                $parts = ([string]$raw[0]).Split(',', 2)
                if ($parts.Count -eq 2) {
                    $utilization = 0.0
                    if ([double]::TryParse($parts[1].Trim(), [Globalization.NumberStyles]::Float,
                            [Globalization.CultureInfo]::InvariantCulture, [ref]$utilization)) {
                        $value.gpu_name = $parts[0].Trim()
                        $value.gpu_vendor = 'nvidia'
                        $value.gpu_utilization_percent = [math]::Round([math]::Max(0, [math]::Min(100, $utilization)), 1)
                        return $value
                    }
                }
            }
        } catch { }
    }

    # AMD and non-NVIDIA systems still publish the Windows 3D-engine estimate.
    try {
        $samples = (Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction Stop).CounterSamples
        $threeD = @($samples | Where-Object { $_.InstanceName -match 'engtype_3D' })
        if ($threeD.Count -gt 0) {
            $total = ($threeD | Measure-Object -Property CookedValue -Sum).Sum
            $value.gpu_utilization_percent = [math]::Round([math]::Min(100, [double]$total), 1)
            $value.gpu_vendor = 'windows_counter'
        }
    } catch { }
    return $value
}

if ($CheckOnly) {
    (Add-GpuTelemetry (Get-Workload)) | ConvertTo-Json -Compress
    exit 0
}

$listener = [System.Net.Sockets.TcpListener]::new(
    [System.Net.IPAddress]::Parse($BindAddress), $Port
)
$listener.Start()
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
