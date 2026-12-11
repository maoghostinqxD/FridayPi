# Friday Monitor - live logs from Raspberry Pi.
# Run: powershell -ExecutionPolicy Bypass -File friday-monitor.ps1

$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$Host.UI.RawUI.WindowTitle = "Friday Monitor (Raspberry Pi)"
$pi = "youlo@192.168.0.185"

# Unicode markers decoded from base64 to avoid encoding issues in PS 5.1.
function U([string]$b64) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64)) }
$mHeard  = U '0KPRgdC70YvRiNCw0Ls='
$mAnswer = U '0J7RgtCy0LXRgg=='
$mMicro  = U '0JzQuNC60YDQvtGE0L7QvSDQvtGC0LrRgNGL0YI='
$mAi     = U '0JjQmA=='
$mErr    = U '0L3QtdC00L7RgdGC0YPQv9C10L0='

function Show-Header {
    Clear-Host
    Write-Host "=== Friday Monitor ===" -ForegroundColor Cyan
    Write-Host "Pi: $pi   |   Ctrl+C - exit" -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "Colors: heard=cyan | answer=green | errors=red | status=yellow" -ForegroundColor DarkGray
    Write-Host ("-" * 70) -ForegroundColor DarkGray
}

Show-Header

try {
    $out = Join-Path $env:TEMP 'friday-journal.log'
    $err = Join-Path $env:TEMP 'friday-journal.err'
    if (Test-Path $out) { Remove-Item $out -Force }
    if (Test-Path $err) { Remove-Item $err -Force }

    $process = Start-Process -FilePath "ssh" `
        -ArgumentList @("-o", "BatchMode=yes", "-o", "ConnectTimeout=10", $pi,
                        "journalctl -u friday -f -o cat") `
        -PassThru -NoNewWindow -RedirectStandardOutput $out `
        -RedirectStandardError $err

    Write-Host "Connecting to Pi...`n" -ForegroundColor DarkCyan

    $seen = 0
    while ($true) {
        if (Test-Path $out) {
            $lines = Get-Content $out -Encoding UTF8 -ErrorAction SilentlyContinue
            if ($lines.Count -gt $seen) {
                foreach ($line in $lines[$seen..($lines.Count - 1)]) {
                    if $line -match 'HEARD:' {
                        Write-Host $line -ForegroundColor Cyan
                    } elseif ($line -match 'ANSWER:') {
                        Write-Host $line -ForegroundColor Green
                    } elseif ($line -match 'ERROR|FAIL' -or $line.Contains($mErr)) {
                        Write-Host $line -ForegroundColor Red
                    } elseif ($line.Contains($mMicro) -or $line.Contains($mAi) -or $line -match 'Vosk|TTS backend') {
                        Write-Host $line -ForegroundColor Yellow
                    } else {
                        Write-Host $line -ForegroundColor DarkGray
                    }
                }
                $seen = $lines.Count
            }
        }
        if ($process.HasExited) {
            Write-Host "`nSSH disconnected. Exit code: $($process.ExitCode)" -ForegroundColor Red
            break
        }
        Start-Sleep -Milliseconds 300
    }
} catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
}
