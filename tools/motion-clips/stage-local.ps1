param(
  [string]$Source = 'C:\Users\kaiwe\Downloads\Kai Motion Clips 2026-10-29',
  [string]$Destination = (Join-Path $env:TEMP 'kai-motion-preview-20261029\avatar\clips')
)
$ErrorActionPreference = 'Stop'
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Raw | ConvertFrom-Json
$index = [ordered]@{}
foreach ($motion in @('idle', 'walk', 'sit')) {
  $entry = $manifest.clips.$motion
  $inputPath = Join-Path $Source $entry.file
  if (-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
    throw "Missing selected clip: $inputPath"
  }
  $hash = (Get-FileHash -LiteralPath $inputPath -Algorithm SHA256).Hash
  if ($hash -ne $entry.sha256) { throw "Selected clip hash differs: $($entry.file)" }
  $index[$motion] = $entry.file
}
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
foreach ($motion in $index.Keys) {
  $file = $index[$motion]
  $inputPath = Join-Path $Source $file
  $outputPath = Join-Path $Destination $file
  if (Test-Path -LiteralPath $outputPath) {
    if ((Get-FileHash -LiteralPath $outputPath -Algorithm SHA256).Hash -ne $manifest.clips.$motion.sha256) {
      throw "Destination already contains a different file: $outputPath"
    }
  } else {
    Copy-Item -LiteralPath $inputPath -Destination $outputPath
  }
}
$indexPath = Join-Path $Destination 'index.json'
$indexJson = ConvertTo-Json -InputObject $index -Compress
if (Test-Path -LiteralPath $indexPath) {
  if ((Get-Content -LiteralPath $indexPath -Raw).Trim() -ne $indexJson) {
    throw "Existing clip index differs: $indexPath"
  }
} else {
  Set-Content -LiteralPath $indexPath -Value $indexJson -Encoding utf8
}
Write-Output "Staged selected Mixamo clips at $Destination"
