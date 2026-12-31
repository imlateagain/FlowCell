# Krita Brush Sync: opens a window right away, runs the sync, then lists what was added.
# sync-mode.txt beside this script says what this button syncs: pc, tablet or all.
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
$script = Join-Path $PSScriptRoot 'sync_brushes.py'
$mode = 'all'
$modeFile = Join-Path $PSScriptRoot 'sync-mode.txt'
if (Test-Path -LiteralPath $modeFile) { $mode = (Get-Content -LiteralPath $modeFile -Raw).Trim().ToLower() }
$intro = switch ($mode) {
    'pc' { 'Looking for new brushes in F:\Brushes\PC and adding them to Krita on this PC...' }
    'tablet' { 'Looking for new brushes in F:\Brushes\Tablet and sending them to the tablet...' }
    default { 'Adding new brushes from F:\Brushes\PC to Krita on this PC and from F:\Brushes\Tablet to the tablet...' }
}
$title = switch ($mode) { 'pc' { 'Krita Brush Sync - PC' } 'tablet' { 'Krita Brush Sync - Tablet' } default { 'Krita Brush Sync - PC and Tablet' } }

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = $title
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.AutoSize = $true
$form.AutoSizeMode = 'GrowAndShrink'
$form.Padding = New-Object System.Windows.Forms.Padding(20)
$form.Font = New-Object System.Drawing.Font('Segoe UI', 10)

$panel = New-Object System.Windows.Forms.FlowLayoutPanel
$panel.FlowDirection = 'TopDown'
$panel.WrapContents = $false
$panel.AutoSize = $true
$panel.AutoSizeMode = 'GrowAndShrink'

$heading = New-Object System.Windows.Forms.Label
$heading.AutoSize = $true
$heading.Font = New-Object System.Drawing.Font('Segoe UI Semibold', 12)
$heading.Text = "Okay, we're doing it."

$label = New-Object System.Windows.Forms.Label
$label.AutoSize = $true
$label.MinimumSize = New-Object System.Drawing.Size(360, 0)
$label.MaximumSize = New-Object System.Drawing.Size(560, 0)
$label.Margin = New-Object System.Windows.Forms.Padding(0, 8, 0, 12)
$label.Text = $intro

$ok = New-Object System.Windows.Forms.Button
$ok.Text = 'OK'
$ok.AutoSize = $true
$ok.Visible = $false
$ok.Add_Click({ $form.Close() })

$panel.Controls.AddRange(@($heading, $label, $ok))
$form.Controls.Add($panel)
$form.AcceptButton = $ok
$form.Show()
$form.Activate()
[System.Windows.Forms.Application]::DoEvents()

try {
    if (!(Test-Path -LiteralPath $python)) { throw "Python is unavailable: $python" }
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $python
    $start.Arguments = '"' + $script + '" ' + $mode
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $start.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $start.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    # The sync writes its current step to this file; the window shows it.
    $progressFile = Join-Path $env:TEMP ("krita-brush-sync-progress-" + [guid]::NewGuid().ToString('N') + '.txt')
    $start.EnvironmentVariables['BRUSH_SYNC_PROGRESS'] = $progressFile
    $process = [System.Diagnostics.Process]::Start($start)
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    $shown = ''
    # Keep the window responsive while the sync runs.
    while (-not $process.HasExited) {
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 100
        try { $step = [System.IO.File]::ReadAllText($progressFile, [System.Text.Encoding]::UTF8).Trim() } catch { $step = $shown }
        if ($step -and $step -ne $shown -and -not $form.IsDisposed) {
            $shown = $step
            $label.Text = $step + '...'
        }
    }
    Remove-Item -LiteralPath $progressFile -ErrorAction SilentlyContinue
    $process.WaitForExit()
    $code = $process.ExitCode
    $output = $stdout.Result.Trim()
    $errors = $stderr.Result.Trim()
    if ($code -eq 1 -and $errors) { $output = ($output + "`n`n" + $errors).Trim() }
    if (!$output) { $output = "Brush sync exited with code $code." }
} catch {
    $code = 1
    $output = $_.Exception.Message
}

if ($form.IsDisposed -or -not $form.Visible) {
    # The window was closed early: show the result on its own.
    [System.Windows.Forms.MessageBox]::Show($output, $title) | Out-Null
} else {
    $heading.Text = switch ($code) {
        1 { 'Finished, with problems.' }
        2 { if ($mode -eq 'tablet') { 'Tablet not connected.' } else { 'Done, except the tablet.' } }
        3 { 'Already running.' }
        default { 'Done.' }
    }
    $label.Text = $output
    $ok.Visible = $true
    $ok.Focus() | Out-Null
    $form.Activate()
    while ($form.Visible) {
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 50
    }
}
exit $code
