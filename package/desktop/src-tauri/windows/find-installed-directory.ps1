[CmdletBinding()]
param([string]$ProductName = 'TrailSnap', [string]$OutputFile)
$ErrorActionPreference = 'Stop'
if (-not $ProductName -or $ProductName -match '[\\/]') {
    throw 'Invalid product name'
}
$uninstallSubKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall'
$prefix = $ProductName + '-'
$views = @(
    @{ Hive = [Microsoft.Win32.RegistryHive]::CurrentUser; View = [Microsoft.Win32.RegistryView]::Default },
    @{ Hive = [Microsoft.Win32.RegistryHive]::CurrentUser; View = [Microsoft.Win32.RegistryView]::Registry64 },
    @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; View = [Microsoft.Win32.RegistryView]::Registry64 },
    @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; View = [Microsoft.Win32.RegistryView]::Registry32 }
)
$discovered = New-Object 'System.Collections.Generic.List[string]'
foreach ($target in $views) {
    $baseKey = $null
    $rootKey = $null
    try {
        $baseKey = [Microsoft.Win32.RegistryKey]::OpenBaseKey($target.Hive, $target.View)
        $rootKey = $baseKey.OpenSubKey($uninstallSubKey, $false)
        if (-not $rootKey) { continue }
        $names = @($rootKey.GetSubKeyNames())
        foreach ($name in $names) {
            if (-not $name.Equals($ProductName, [StringComparison]::OrdinalIgnoreCase) -and
                -not $name.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
                continue
            }
            $childKey = $null
            try {
                $childKey = $rootKey.OpenSubKey($name, $false)
                if (-not $childKey) { continue }
                $rawLocation = [string]$childKey.GetValue('InstallLocation', '')
                $trimmed = $rawLocation.Trim().Trim('"').Trim()
                if (-not $trimmed) { continue }
                $path = [IO.Path]::GetFullPath($trimmed).TrimEnd('\', '/')
                if (-not $path) { continue }
                if ((Test-Path -LiteralPath (Join-Path $path 'uninstall.exe') -PathType Leaf) -and
                    ((Test-Path -LiteralPath (Join-Path $path 'trailsnap-desktop.exe') -PathType Leaf) -or
                     (Test-Path -LiteralPath (Join-Path $path 'TrailSnap.exe') -PathType Leaf))) {
                    $discovered.Add($path)
                }
            } catch {
                # Ignore unreadable or malformed subkeys rather than aborting setup.
                continue
            } finally {
                if ($childKey) { $childKey.Dispose() }
            }
        }
    } catch {
        continue
    } finally {
        if ($rootKey) { $rootKey.Dispose() }
        if ($baseKey) { $baseKey.Dispose() }
    }
}
$seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
$locations = @(
    foreach ($item in ($discovered | Sort-Object)) {
        if ($seen.Add($item)) { $item }
    }
)
$result = @($locations) -join "`r`n"
if ($OutputFile) {
    # NSIS reads UTF-16 directly; console code pages cannot corrupt Chinese paths.
    try {
        [IO.File]::WriteAllText($OutputFile, $result, (New-Object Text.UnicodeEncoding($false, $false)))
    } catch {
        if ($result) {
            Set-Content -LiteralPath $OutputFile -Value $result -Encoding Unicode -NoNewline
        } else {
            Set-Content -LiteralPath $OutputFile -Value ([byte[]]@()) -Encoding Byte
        }
    }
} elseif ($result) {
    $result
}
if (@($locations).Count -gt 1) { exit 2 }
exit 0
