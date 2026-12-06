[CmdletBinding()]
param(
    [string]$Version,
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\MiRemote'),
    [string]$PackagePath,
    [string]$PackageSha256,
    [switch]$SkipLaunch,
    [switch]$SkipShortcut
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$script:Repository = 'frankye970227/miremote'
$script:AssetName = 'MiRemote-Windows-x64.zip'

function Get-MiRemoteFileHash([string]$Path) {
    $algorithm = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
    finally { $stream.Dispose(); $algorithm.Dispose() }
}

function Select-MiRemoteRelease([object[]]$Releases) {
    $windows = @($Releases | Where-Object {
        -not $_.draft -and $_.tag_name -cmatch '^windows-v[0-9][A-Za-z0-9._-]*$' -and
        @($_.assets | Where-Object { $_.name -ceq $script:AssetName }).Count -eq 1
    } | Sort-Object published_at -Descending)
    $stable = @($windows | Where-Object { -not $_.prerelease })
    if ($stable.Count) { return $stable[0] }
    if ($windows.Count) { return $windows[0] }
    throw 'No published Windows release is available. Do not download the macOS package or build from source as a fallback.'
}

function Get-MiRemoteAssetUrl($Release, [string]$Name) {
    $assets = @($Release.assets | Where-Object { $_.name -ceq $Name -and $_.state -eq 'uploaded' })
    if ($assets.Count -ne 1) { throw "Missing or duplicate release asset: $Name" }
    $expected = 'https://github.com/' + $script:Repository + '/releases/download/' +
        [Uri]::EscapeDataString([string]$Release.tag_name) + '/' + [Uri]::EscapeDataString($Name)
    if ([string]$assets[0].browser_download_url -cne $expected) { throw "Unexpected release asset URL: $Name" }
    return $expected
}

function Get-MiRemoteChecksum([string]$Text, [string]$Name) {
    $pattern = '(?im)^([0-9a-f]{64})\s+\*?' + [regex]::Escape($Name) + '\s*$'
    $found = [regex]::Matches($Text, $pattern)
    if ($found.Count -ne 1) { throw "Missing or duplicate SHA256 entry: $Name" }
    return $found[0].Groups[1].Value.ToLowerInvariant()
}

function Assert-MiRemoteChildPath([string]$Parent, [string]$Child) {
    $prefix = [IO.Path]::GetFullPath($Parent).TrimEnd('\') + '\'
    $full = [IO.Path]::GetFullPath($Child)
    if (-not $full.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Refusing a path outside the installation directory.'
    }
}

function Expand-MiRemotePackage([string]$Archive, [string]$Destination) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    $names = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    [long]$total = 0
    try {
        foreach ($entry in $zip.Entries) {
            $name = $entry.FullName.Replace('\', '/')
            if (-not $name -or $name.StartsWith('/') -or $name.Contains(':') -or ($name.Split('/') -contains '..')) {
                throw 'Unsafe ZIP entry path.'
            }
            if (-not $names.Add($name)) { throw 'Duplicate ZIP entry path.' }
            if ((($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000) { throw 'ZIP symbolic links are not supported.' }
            Assert-MiRemoteChildPath $Destination (Join-Path $Destination $name)
            $total += $entry.Length
            if ($entry.Length -gt 512MB -or $total -gt 1GB) { throw 'ZIP extraction size limit exceeded.' }
        }
    } finally { $zip.Dispose() }
    [IO.Compression.ZipFile]::ExtractToDirectory($Archive, $Destination)
    foreach ($required in @('MiRemote-Windows.exe', 'LICENSE.txt', 'THIRD-PARTY-NOTICES.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Destination $required) -PathType Leaf)) {
            throw "The Windows package is incomplete: $required"
        }
    }
    $exe = Join-Path $Destination 'MiRemote-Windows.exe'
    $stream = [IO.File]::OpenRead($exe)
    $reader = New-Object IO.BinaryReader($stream)
    try {
        if ($reader.ReadUInt16() -ne 0x5A4D) { throw 'Invalid Windows executable.' }
        $stream.Position = 0x3C
        $offset = $reader.ReadUInt32()
        if ($offset -gt $stream.Length - 6) { throw 'Invalid PE header offset.' }
        $stream.Position = $offset
        if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
            throw 'The application must be a Windows x64 executable.'
        }
    } finally { $reader.Dispose(); $stream.Dispose() }
}

function Install-MiRemote {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or [Environment]::OSVersion.Version.Build -lt 22000) {
        throw 'This application requires Windows 11 x64.'
    }
    $osArchitecture = [Environment]::GetEnvironmentVariable('PROCESSOR_ARCHITECTURE', 'Machine')
    if (-not [Environment]::Is64BitOperatingSystem -or $osArchitecture -ne 'AMD64') {
        throw 'Only Windows x64 is supported by this package. ARM64 and x86 require another build.'
    }
    if ($Version -and $Version -cnotmatch '^windows-v[0-9][A-Za-z0-9._-]*$') {
        throw 'Version must be a Windows release tag beginning with windows-v.'
    }
    if ($PackagePath -and (-not $Version -or $PackageSha256 -notmatch '^[0-9a-fA-F]{64}$')) {
        throw 'Offline installation requires -Version and a trusted -PackageSha256.'
    }
    if (-not $SkipLaunch -and (Get-Process -Name 'MiRemote-Windows' -ErrorAction SilentlyContinue)) {
        throw 'MiRemote is already running. Exit it normally from its tray menu, then retry. No process was terminated.'
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
    $headers = @{ 'User-Agent' = 'MiRemote-Windows-Installer/1.0.0'; Accept = 'application/vnd.github+json' }
    $release = $null
    if (-not $PackagePath) {
        if ($Version) {
            $release = Invoke-RestMethod -Uri ('https://api.github.com/repos/' + $script:Repository + '/releases/tags/' + [Uri]::EscapeDataString($Version)) -Headers $headers -TimeoutSec 60
            if ($release.draft -or $release.tag_name -cne $Version) { throw 'The requested release is not published.' }
        } else {
            $releases = Invoke-RestMethod -Uri ('https://api.github.com/repos/' + $script:Repository + '/releases?per_page=100') -Headers $headers -TimeoutSec 60
            $release = Select-MiRemoteRelease @($releases)
            $Version = [string]$release.tag_name
        }
        $packageUrl = Get-MiRemoteAssetUrl $release $script:AssetName
        $checksumUrl = Get-MiRemoteAssetUrl $release 'SHA256SUMS'
    } else { $PackagePath = (Resolve-Path -LiteralPath $PackagePath).Path }

    New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
    $stage = Join-Path $InstallRoot ('.staging-' + [Guid]::NewGuid().ToString('N'))
    Assert-MiRemoteChildPath $InstallRoot $stage
    New-Item -ItemType Directory -Path $stage | Out-Null
    try {
        $archive = Join-Path $stage $script:AssetName
        if ($PackagePath) {
            Copy-Item -LiteralPath $PackagePath -Destination $archive
        } else {
            Invoke-WebRequest -Uri $checksumUrl -OutFile (Join-Path $stage 'SHA256SUMS') -Headers $headers -UseBasicParsing -TimeoutSec 120
            $PackageSha256 = Get-MiRemoteChecksum (Get-Content -LiteralPath (Join-Path $stage 'SHA256SUMS') -Raw) $script:AssetName
            Invoke-WebRequest -Uri $packageUrl -OutFile $archive -Headers $headers -UseBasicParsing -TimeoutSec 300
        }
        $actual = Get-MiRemoteFileHash $archive
        if ($actual -ne $PackageSha256.ToLowerInvariant()) { throw 'SHA256 mismatch. Nothing was installed.' }
        $app = Join-Path $stage 'app'
        Expand-MiRemotePackage $archive $app
        $exe = Join-Path $app 'MiRemote-Windows.exe'
        $selfTest = Join-Path $app 'install-self-test.json'
        $quotedReport = '"' + $selfTest + '"'
        $process = Start-Process -FilePath $exe -ArgumentList @('--self-test', '--diagnostics-json', $quotedReport) -WindowStyle Hidden -PassThru
        if (-not $process.WaitForExit(45000)) {
            $process.Kill()
            throw 'The isolated installation self-test timed out. The previous installation was kept.'
        }
        $process.Refresh()
        if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $selfTest)) { throw 'The application self-test failed.' }
        $testResult = Get-Content -LiteralPath $selfTest -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $testResult.success) { throw 'The application self-test reported a failure.' }
        $versions = Join-Path $InstallRoot 'versions'
        $target = Join-Path $versions ($Version + '-' + $actual.Substring(0, 12))
        Assert-MiRemoteChildPath $InstallRoot $target
        New-Item -ItemType Directory -Path $versions -Force | Out-Null
        $exeHash = Get-MiRemoteFileHash $exe
        if (Test-Path -LiteralPath $target) {
            $receiptPath = Join-Path $target 'install-receipt.json'
            $existingExe = Join-Path $target 'MiRemote-Windows.exe'
            if (-not (Test-Path -LiteralPath $receiptPath) -or -not (Test-Path -LiteralPath $existingExe) -or
                (Get-MiRemoteFileHash $existingExe) -ne $exeHash) {
                throw 'The version directory exists but is not a matching managed installation. No files were overwritten.'
            }
        } else {
            $receipt = [ordered]@{ tag = $Version; package_sha256 = $actual; exe_sha256 = $exeHash; self_test_success = $true; hardware_verified = $false }
            $receipt | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $app 'install-receipt.json') -Encoding UTF8
            Assert-MiRemoteChildPath $stage $app
            Move-Item -LiteralPath $app -Destination $target
        }
        $installedExe = Join-Path $target 'MiRemote-Windows.exe'
        $shortcutPath = $null
        if (-not $SkipShortcut) {
            $shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) 'MiRemote.lnk'
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut($shortcutPath)
            $shortcut.TargetPath = $installedExe
            $shortcut.WorkingDirectory = $target
            $shortcut.IconLocation = $installedExe + ',0'
            $shortcut.Description = 'MiRemote - Xiaomi Remote for Windows'
            $shortcut.Save()
        }
        $current = [ordered]@{ tag = $Version; exe = $installedExe; package_sha256 = $actual; shortcut = $shortcutPath }
        $currentTemp = Join-Path $InstallRoot ('current-' + [Guid]::NewGuid().ToString('N') + '.json')
        $current | ConvertTo-Json | Set-Content -LiteralPath $currentTemp -Encoding UTF8
        Move-Item -LiteralPath $currentTemp -Destination (Join-Path $InstallRoot 'current.json') -Force
        if (-not $SkipLaunch) { Start-Process -FilePath $installedExe -WorkingDirectory $target }
        [ordered]@{ installed = $true; tag = $Version; exe = $installedExe; package_sha256 = $actual;
            self_test_success = $true; hardware_verified = $false; launched = (-not $SkipLaunch);
            config_path = (Join-Path $env:APPDATA 'MiRemoteWindows\config.json') } | ConvertTo-Json -Compress
    } finally {
        if (Test-Path -LiteralPath $stage) {
            Assert-MiRemoteChildPath $InstallRoot $stage
            if ([IO.Path]::GetFileName($stage) -notmatch '^\.staging-[0-9a-f]{32}$') { throw 'Unexpected staging directory. Cleanup stopped.' }
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
    }
}

if ($MyInvocation.InvocationName -ne '.') { Install-MiRemote }
