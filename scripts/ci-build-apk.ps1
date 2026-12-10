<#
.SYNOPSIS
Bootstrap Android SDK 36 (if missing), optionally decode a release keystore from
ANDROID_KEYSTORE_BASE64, run neu-lite-android/build.ps1, and stage APK + SHA-256
+ release notes under dist/.
#>
param(
    [switch]$RequireReleaseKeystore,
    [string]$OutDir = "dist"
)

$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } elseif ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { "" }
if (-not $sdk -or -not (Test-Path $sdk)) {
    throw "ANDROID_HOME / ANDROID_SDK_ROOT is not set or does not exist."
}

$platformJar = Join-Path $sdk "platforms\android-36\android.jar"
$buildTools = Join-Path $sdk "build-tools\36.0.0\aapt2.exe"
if (-not (Test-Path $platformJar) -or -not (Test-Path $buildTools)) {
    Write-Host "== Installing Android SDK platforms;android-36 & build-tools;36.0.0 =="
    $sdkmanager = Get-ChildItem -Path $sdk -Filter "sdkmanager.bat" -Recurse -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
    if (-not $sdkmanager) {
        throw "sdkmanager.bat not found under $sdk"
    }
    $yesStream = ("y`n" * 20)
    $yesStream | & $sdkmanager --sdk_root=$sdk --licenses | Out-Null
    & $sdkmanager --sdk_root=$sdk "platforms;android-36" "build-tools;36.0.0"
    if ($LASTEXITCODE -ne 0) { throw "sdkmanager install failed" }
}

$ksPath = Join-Path $repoRoot "neu-lite-android\neu-lite.keystore"
$wroteSecretKeystore = $false

if ($env:ANDROID_KEYSTORE_BASE64) {
    Write-Host "== Decoding keystore from ANDROID_KEYSTORE_BASE64 =="
    $rawB64 = ($env:ANDROID_KEYSTORE_BASE64 -replace '\s+', '')
    [System.IO.File]::WriteAllBytes($ksPath, [Convert]::FromBase64String($rawB64))
    $wroteSecretKeystore = $true
} elseif ($RequireReleaseKeystore) {
    throw "Missing ANDROID_KEYSTORE_BASE64 secret. Set it via: gh secret set ANDROID_KEYSTORE_BASE64 --repo ChuXunYu/SmartNEU"
}

try {
    Push-Location (Join-Path $repoRoot "neu-lite-android")
    try {
        & pwsh -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
        if ($LASTEXITCODE -ne 0) { throw "APK build failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }
} finally {
    if ($wroteSecretKeystore -and (Test-Path $ksPath)) {
        Remove-Item -LiteralPath $ksPath -Force
    }
}

$apkSrc = Join-Path $repoRoot "neu-lite-android\日在NEU.apk"
if (-not (Test-Path -LiteralPath $apkSrc)) {
    throw "Built APK not found at $apkSrc"
}

$manifest = Get-Content (Join-Path $repoRoot "neu-lite-android\AndroidManifest.xml") -Raw
$version = [regex]::Match($manifest, 'android:versionName="([^"]+)"').Groups[1].Value
$versionCode = [regex]::Match($manifest, 'android:versionCode="([^"]+)"').Groups[1].Value
if (-not $version) { $version = "0.0.0" }

$distPath = Join-Path $repoRoot $OutDir
New-Item -ItemType Directory -Force -Path $distPath | Out-Null

$assetName = "RizaiNEU-v$version.apk"
$apkDest = Join-Path $distPath $assetName
Copy-Item -LiteralPath $apkSrc -Destination $apkDest -Force

$sha256 = (Get-FileHash -LiteralPath $apkDest -Algorithm SHA256).Hash
"$sha256  $assetName" | Set-Content -Path (Join-Path $distPath "SHA256SUMS.txt") -Encoding utf8NoBOM

$changelogPath = Join-Path $repoRoot "CHANGELOG.md"
$changes = "详见 [CHANGELOG.md](https://github.com/ChuXunYu/SmartNEU/blob/main/CHANGELOG.md)。"
if (Test-Path $changelogPath) {
    $changelog = Get-Content $changelogPath -Raw
    $escaped = [regex]::Escape($version)
    $m = [regex]::Match($changelog, "(?ms)^## v?$escaped[^\r\n]*\r?\n(.*?)(?=^## |\z)")
    if ($m.Success -and $m.Groups[1].Value.Trim()) {
        $changes = $m.Groups[1].Value.Trim()
    }
}

$notes = @"
# 日在NEU v$version

$changes

## 构建信息

- versionCode: $versionCode
- 文件: ``$assetName``
- SHA-256: ``$sha256``
"@
$notes | Set-Content -Path (Join-Path $distPath "release-notes.md") -Encoding utf8NoBOM

Write-Host "Staged artifact: $apkDest"
Write-Host "SHA-256:         $sha256"
