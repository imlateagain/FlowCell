[CmdletBinding()]
param([switch]$DefinitionsOnly)
$ErrorActionPreference = 'Stop'

function Get-OrcaInstall {
    $roots = @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall', 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall')
    $entries = @(foreach ($root in $roots) {
        foreach ($key in @(Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue)) {
            $entry = Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction SilentlyContinue
            if ($entry.DisplayName -eq 'OrcaSlicer') { $entry }
        }
    })
    if ($entries.Count -ne 1) { throw "Expected one registered OrcaSlicer installation; found $($entries.Count)." }
    $entry = $entries[0]
    $location = [string]$entry.InstallLocation
    if (-not $location) {
        $uninstall = [string]$entry.UninstallString
        if ($uninstall -match '^"([^"]+\.exe)"') { $location = Split-Path -Parent $Matches[1] }
        elseif ($uninstall -match '^(.+?\.exe)(?:\s|$)') { $location = Split-Path -Parent $Matches[1] }
    }
    if (-not $location) { throw 'The OrcaSlicer installation location could not be determined.' }
    $exe = Join-Path $location 'orca-slicer.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "OrcaSlicer executable was not found: $exe" }
    return @{ Executable = (Get-Item -LiteralPath $exe).FullName; Version = [string]$entry.DisplayVersion }
}

function Get-ProgramRoot([string]$StartPath) {
    $item = Get-Item -LiteralPath $StartPath
    while ($item) {
        if ((Test-Path -LiteralPath (Join-Path $item.FullName 'Blender\flowcell.program.json')) -and (Test-Path -LiteralPath (Join-Path $item.FullName 'Windows\flowcell.program.json'))) { return $item.FullName }
        $item = $item.Parent
    }
    throw 'Could not locate the FlowCell Programs folder.'
}

function Set-OrcaLaunchers([string]$ProgramsRoot, [string]$Executable) {
    $blenderRoot = Join-Path $ProgramsRoot 'Blender'
    $count = 0
    foreach ($recordFile in @(Get-ChildItem -LiteralPath (Join-Path $blenderRoot 'Panels') -Filter '*.flowcell-source.json' -File -Recurse)) {
        $record = Get-Content -LiteralPath $recordFile.FullName -Raw | ConvertFrom-Json
        if ($record.bundledSourceId -ne 'blender.orca') { continue }
        $package = [string]$record.localPackagePath
        if (-not [IO.Path]::IsPathRooted($package)) { $package = Join-Path $blenderRoot $package }
        $package = [IO.Path]::GetFullPath($package)
        $allowed = [IO.Path]::GetFullPath((Join-Path $blenderRoot 'Blender Local Scripts')).TrimEnd('\') + '\'
        if (-not $package.StartsWith($allowed, [StringComparison]::OrdinalIgnoreCase)) { throw "Orca Button package is outside Blender Local Scripts: $package" }
        if (-not (Test-Path -LiteralPath (Join-Path $package 'flowcell.install.json') -PathType Leaf)) { throw "Orca Button package is missing: $package" }
        $runtime = Join-Path $package 'runtime'
        $settingsFile = Join-Path $runtime 'orca_launcher.json'
        $settings = @{}
        if (Test-Path -LiteralPath $settingsFile) {
            $existing = Get-Content -LiteralPath $settingsFile -Raw | ConvertFrom-Json
            if ($null -eq $existing -or $existing -is [array] -or $existing -is [string]) { throw "Invalid Orca launcher settings: $settingsFile" }
            foreach ($property in $existing.PSObject.Properties) { $settings[$property.Name] = $property.Value }
        }
        $settings['executable'] = $Executable
        [void](New-Item -ItemType Directory -Path $runtime -Force)
        $temporary = Join-Path $runtime ('.orca-launcher-' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [IO.File]::WriteAllText($temporary, (($settings | ConvertTo-Json -Depth 30) + "`n"), [Text.UTF8Encoding]::new($false))
            if (Test-Path -LiteralPath $settingsFile) { [IO.File]::Replace($temporary, $settingsFile, [NullString]::Value) }
            else { [IO.File]::Move($temporary, $settingsFile) }
        } finally { if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force } }
        $count++
    }
    return $count
}

if ($DefinitionsOnly) { return }
Add-Type -AssemblyName System.Windows.Forms
try {
    if (@(Get-Process -Name 'orca-slicer','OrcaSlicer' -ErrorAction SilentlyContinue).Count) { throw 'Close OrcaSlicer and save any open work, then run Update Orca again.' }
    $before = Get-OrcaInstall
    $programsRoot = Get-ProgramRoot $PSScriptRoot
    $winget = Get-Command winget.exe -ErrorAction Stop
    $output = @(& $winget.Source upgrade --id SoftFever.OrcaSlicer --exact --source winget --silent --disable-interactivity --accept-source-agreements 2>&1 | ForEach-Object { "$_" })
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0 -and $exitCode -ne -1978335189) { throw "OrcaSlicer update failed (winget exit $exitCode). $($output -join ' ')" }
    $after = Get-OrcaInstall
    $count = Set-OrcaLaunchers $programsRoot $after.Executable
    $message = "OrcaSlicer: $($before.Version) -> $($after.Version).`nExecutable: $($after.Executable)`nFlowCell Orca buttons connected: $count."
    if ($exitCode -eq -1978335189) { $message += "`nWindows Package Manager reported that no upgrade was applicable." }
    if ($count -eq 0) { $message += "`nNo installed Blender Orca button was found in this FlowCell profile." }
    [void][Windows.Forms.MessageBox]::Show($message, 'Update Orca')
} catch {
    [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Update Orca failed', 'OK', 'Error')
    exit 1
}
