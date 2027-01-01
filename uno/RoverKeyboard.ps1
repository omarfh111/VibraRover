# USB keyboard controller for RoverSensors.ino. Windows PowerShell 5.1, no modules.
param([ValidatePattern('^COM[0-9]+$')][string]$Port = 'COM3', [switch]$SelfTest, [switch]$Connect,
      [switch]$Wifi, [ValidatePattern('^COM[0-9]+$')][string]$PairPort)
$ErrorActionPreference = 'Stop'
$transport = "USB $Port"
if ($Wifi) {
    Add-Type -Path (Join-Path $PSScriptRoot 'RoverWifi.cs')
    if (!$SelfTest) {
        if ($PairPort) {
            # One-time local pairing from the bridge's existing startup banner.
            $pair = [IO.Ports.SerialPort]::new($PairPort,115200)
            try {
                $pair.Open()
                $pair.RtsEnable = $true
                Start-Sleep -Milliseconds 120
                $pair.RtsEnable = $false
                $banner = ''
                $deadline = [DateTime]::UtcNow.AddSeconds(18)
                while ([DateTime]::UtcNow -lt $deadline) {
                    Start-Sleep -Milliseconds 100
                    $banner += $pair.ReadExisting()
                    if ($banner -match 'ESP32 IP: ([0-9.]+)\s') { $address = $Matches[1]; break }
                }
                if ($banner -match 'Private pairing key: ([a-f0-9]{32})') {
                    $pairKey = ConvertTo-SecureString $Matches[1] -AsPlainText -Force
                }
            } finally { $pair.Dispose(); $banner = $Matches = $null }
            if (!$pairKey -or !$address) { throw 'ESP32 pairing unavailable. Check Wi-Fi and COM4.' }
        } else {
            $address = (Read-Host 'ESP32 IPv4').Trim()
            $pairKey = Read-Host 'Private pairing key (hidden)' -AsSecureString
        }
        $transport = "Wi-Fi $address"
    }
}
$clock = [Diagnostics.Stopwatch]::StartNew()
$holdPeriod = if ($Wifi) { 30 } else { 75 }
$state = @{
    serial = $null; buffer = ''; seen = $false; ready = $false; received = -10000
    held = ''; stopHeld = $false; sent = ''; connectedAt = 0
    lastPulse = 0; running = $false
    status = 'DISCONNECTED'; info = 'Upload RoverSensors, close Serial Monitor, then press Enter.'
    distance = '--'; writes = @()
    trimKey = ''; pwm = $null; log = $null; logName = 'Logging unavailable'
    grade = @('X',0,0)
    sonar = @(0,0,'WAIT')
}
$directions = @{ Up='F'; F='F'; Left='J'; J='J'; Right='L'; L='L'; Down='B' }
$names = @{ F='FORWARD'; J='LEFT'; L='RIGHT'; B='REVERSE' }
$holdCodes = @{ F='U'; J='H'; L='K'; B='B' }

function Write-RoverLog([string]$eventName, [string]$value) {
    if (!$state.log) { return }
    try {
        $state.log.WriteLine(('{0},{1},{2},{3},{4},{5}' -f [DateTime]::UtcNow.ToString('o'),$eventName,$value,($state.pwm -join ','),($state.grade -join ','),($state.sonar -join ',')))
    } catch {
        $state.logName = 'Logging unavailable'
        $state.log = $null
    }
}

function Close-RoverPort {
    if ($state.serial) {
        try { $state.serial.Dispose() } catch {}
        $state.serial = $null
    }
    $state.ready = $state.seen = $false
    $state.sent = $state.buffer = ''
    $state.distance = '--'
    $state.pwm = $null
    $state.grade = @('X',0,0)
    $state.sonar = @(0,0,'WAIT')
    $state.status = 'DISCONNECTED'
}

function Connect-RoverPort {
    if ($SelfTest -or $state.serial) { return }
    try {
        if ($Wifi) {
            $credential = [pscredential]::new('rover',$pairKey)
            $state.serial = [RoverWifi]::new($address,$credential.GetNetworkCredential().Password)
            $state.connectedAt = $clock.ElapsedMilliseconds
            $state.status = 'CONNECTING'
            $state.info = "Waiting for signed telemetry from $address"
            return
        }
        $state.serial = [IO.Ports.SerialPort]::new($Port, 115200)
        $state.serial.WriteTimeout = 100
        $state.serial.DtrEnable = $true
        $state.serial.Open()
        $state.connectedAt = $clock.ElapsedMilliseconds
        $state.status = 'CONNECTING'
        $state.info = 'Waiting for RoverSensors on the Uno...'
    } catch {
        Close-RoverPort
        $state.info = "Cannot open $Port. Close Serial Monitor, check USB and press Enter."
        if ($Wifi) { $state.info = 'Check ESP32 IP and pairing key, then reopen the Wi-Fi launcher.' }
    }
}

function Send-RoverKey([string]$code) {
    if (!$state.seen) { return }
    if ($SelfTest) { $state.writes += $code; return }
    try {
        if ($Wifi) { $state.serial.Queue([char]$code) }
        else { $state.serial.Write($code + "`n") }
        if ($code -ne 'T') { Write-RoverLog 'command' "$code," }
    }
    catch {
        Close-RoverPort
        $state.info = 'USB write failed. Switch motor power off and check the cable.'
    }
}

function Stop-RoverMotion {
    if ($state.seen) { Send-RoverKey 'E' }
    $state.sent = ''
    $state.running = $false
    $state.ready = $false
    if ($state.seen) { $state.status = 'STOP REQUESTED' }
}

function Update-RoverHold([bool]$pressed) {
    if (!$state.sent) { return }
    $now = $clock.ElapsedMilliseconds
    if (!$pressed -or !$state.held -or $now - $state.received -gt 450 -or $now - $state.lastPulse -ge 250) {
        Stop-RoverMotion
    } elseif ($now - $state.lastPulse -ge $holdPeriod) {
        $state.lastPulse = $now
        Send-RoverKey 'T'
    }
}

function Read-RoverStatus([string]$line) {
    if ($line -match '^SONAR (\d+) (\d+) (NO_RISE|TIMEOUT|HIGH|FAR|NEAR|OK)$') {
        $state.sonar = @([int]$Matches[1],[int]$Matches[2],$Matches[3])
        return
    }
    if ($line -match '^GRADE ([XCUNRA]) (-?\d+) (-?\d+)$') {
        $state.grade = @($Matches[1],[int]$Matches[2],[int]$Matches[3])
        return
    }
    if ($line -match '^PWM (\d{1,3} \d{1,3} \d{1,3} \d{1,3} \d{1,3})$') {
        $state.pwm = $Matches[1].Split(' ')
        return
    }
    if ($line -notmatch '^Front mm=([0-9]{1,4}) (READY F/J/L|MANUAL READY|MANUAL NO ECHO|RUN [FJLB](?: NO ECHO)?|STOP .+|WAIT .+)$') { return }
    $mm = [int]$Matches[1]
    $status = $Matches[2]
    Write-RoverLog 'sample' "$status,$mm"
    $state.received = $clock.ElapsedMilliseconds
    $state.seen = $true
    $state.distance = if ($mm) { '{0:0.0} cm' -f ($mm / 10.0) } else { '--' }
    if ($status -in @('READY F/J/L','MANUAL READY') -and ($mm -lt 300 -or $mm -gt 4000)) {
        $status = 'STOP CHECK RANGE'
    }
    $state.ready = $status -in @('READY F/J/L','MANUAL READY') -or ($status -eq 'MANUAL NO ECHO' -and !$mm)
    $state.status = if ($status -eq 'READY F/J/L') { 'READY' } else { $status }
    if ($status -like 'RUN *') {
        if ($state.sent -ne $status.Substring(4,1)) { Stop-RoverMotion }
        else { $state.running = $true }
    } elseif ($state.sent -and ($state.running -or !$state.ready)) {
        $state.sent = ''
        $state.running = $false
    }
    $state.info = if ($state.ready -and $state.held -and !$state.sent) { 'Release the arrow, then press again to move.' }
        elseif ($status -eq 'WAIT CALIBRATION') { 'Keep motors switched off. Follow the slope instructions below.' }
        elseif ($status -eq 'STOP ECHO STUCK') { 'ECHO is stuck high. Check D12, 5V and common ground with power off.' }
        elseif ($status -eq 'STOP TOO CLOSE') { 'Object at 25 cm or closer. Clear the path to at least 30 cm.' }
        elseif ($status -like 'RUN B*') { 'Reversing without rear sensing. Release or press SPACE to stop.' }
        elseif ($status -eq 'MANUAL NO ECHO' -or $status -like 'RUN ? NO ECHO') { 'No distance reading. Check the path yourself. Hold to drive, release to stop.' }
        elseif ($state.ready) { 'Hold one arrow to keep moving. Release to stop.' }
        elseif ($status -like 'RUN *') { 'Release the key or press SPACE to stop.' }
        elseif ($status -like '*IMU*' -or $status -like '*TILT*') { 'Check A4/A5 and keep the motion sensor flat.' }
        else { 'Point the front sonar toward a target 30 to 400 cm away. Wait for 3 clear readings.' }
}

function Press-RoverKey([string]$key) {
    if ($key -in @('Space','E','Escape','Q')) {
        $state.stopHeld = $true
        Stop-RoverMotion
        return
    }
    if ($key -in @('Enter','Return')) { Connect-RoverPort; return }
    if ($state.stopHeld -or $state.held -or $state.trimKey) { return }
    if ($key -in @('C','N','X')) {
        $state.trimKey = $key
        if ($state.seen -and !$state.sent -and $clock.ElapsedMilliseconds - $state.received -le 450) {
            $state.ready = $false
            Send-RoverKey $key
        }
        return
    }
    if ($key -match '^(?:D|NumPad)([0-4])$') {
        $state.trimKey = $key
        if ($state.pwm -and !$state.sent -and $clock.ElapsedMilliseconds - $state.received -le 450) {
            Send-RoverKey $Matches[1]
        }
        return
    }
    if (!$directions.ContainsKey($key)) { return }
    # Latch rejected presses too. Auto-repeat must never start a later movement.
    $state.held = $key
    if (!$state.ready -or !$state.seen -or $clock.ElapsedMilliseconds - $state.received -gt 450) { return }
    $state.ready = $false
    $state.sent = $directions[$key]
    $state.status = 'REQUEST ' + $names[$state.sent]
    $state.running = $false
    $state.lastPulse = $clock.ElapsedMilliseconds
    Send-RoverKey $holdCodes[$state.sent]
}

function Release-RoverKey([string]$key) {
    if ($state.trimKey -eq $key) { $state.trimKey = '' }
    if ($key -in @('Space','E')) { $state.stopHeld = $false }
    if ($state.held -eq $key) {
        $state.held = ''
        if ($state.sent) { Stop-RoverMotion }
    }
}

function Update-RoverPort {
    if (!$state.serial) { return }
    try {
        # Opening USB resets the Uno. Ignore any pre-reset READY in the USB buffer.
        if ($Wifi) {
            $state.buffer += $state.serial.Tick()
        } elseif ($clock.ElapsedMilliseconds - $state.connectedAt -lt 1500) {
            $state.serial.DiscardInBuffer()
            return
        } else {
            $state.buffer += $state.serial.ReadExisting()
        }
        $lines = $state.buffer.Split([char]10)
        $state.buffer = $lines[-1]
        if ($state.buffer.Length -gt 256) { $state.buffer = '' }
        for ($i=0; $i -lt $lines.Length-1; $i++) { Read-RoverStatus ($lines[$i].Trim()) }
        $now = $clock.ElapsedMilliseconds
        # Give the ESP32 time to join Wi-Fi on battery startup. Keep the
        # same short loss-of-link limit once telemetry has started.
        $startupMs = if ($Wifi) { 20000 } else { 5500 }
        if (($state.seen -and $now-$state.received -gt 450) -or
            (!$state.seen -and $now-$state.connectedAt -gt $startupMs)) {
            Stop-RoverMotion
            Close-RoverPort
            $state.info = "No RoverSensors data on $Port. Check the sketch and USB, then press Enter."
            if ($Wifi) { $state.info = "No signed data from $address. Check power and Wi-Fi, then press Enter." }
        }
    } catch {
        Close-RoverPort
        $state.info = 'USB disconnected. Switch motor power off and check the cable.'
        if ($Wifi) { $state.info = 'Wireless link lost. Check power and Wi-Fi, then press Enter.' }
    }
}

if ($SelfTest) {
    Press-RoverKey 'Up'
    Read-RoverStatus 'Front mm=3000 READY F/J/L'
    Press-RoverKey 'Up'
    Release-RoverKey 'Up'
    if ($state.writes.Count) { throw 'Queued movement' }
    foreach ($key in @('Up','Left','Right')) {
        Read-RoverStatus 'Front mm=3000 READY F/J/L'
        Press-RoverKey $key
        Read-RoverStatus 'Front mm=3000 READY F/J/L'
        Press-RoverKey $key
        Release-RoverKey $key
    }
    Read-RoverStatus 'Front mm=0 STOP NO ECHO'
    Press-RoverKey 'F'
    Release-RoverKey 'F'
    Read-RoverStatus 'Front mm=250 READY F/J/L'
    Press-RoverKey 'Up'
    Release-RoverKey 'Up'
    if ($state.ready) { throw 'Unsafe distance' }
    Read-RoverStatus 'Front mm=300 READY F/J/L'
    if (!$state.ready) { throw 'Start distance rejected' }
    $state.received -= 500
    Press-RoverKey 'J'
    Release-RoverKey 'J'
    Press-RoverKey 'Space'
    if (($state.writes -join '') -ne 'UEHEKEE') { throw "Unexpected commands $($state.writes)" }
    Release-RoverKey 'Space'
    Read-RoverStatus 'PWM 160 160 200 0 0'
    Read-RoverStatus 'Front mm=600 READY F/J/L'
    foreach ($k in @('D1','D2','NumPad3','D4','D0')) {
        Press-RoverKey $k
        Press-RoverKey $k
        Release-RoverKey $k
    }
    if (($state.writes -join '') -ne 'UEHEKEE12340') { throw 'Wheel trim failed' }
    $state.writes = @()
    Press-RoverKey 'Up'
    Read-RoverStatus 'Front mm=600 RUN F'
    $state.lastPulse -= 90
    Update-RoverHold $true
    Update-RoverHold $false
    Release-RoverKey 'Up'
    Read-RoverStatus 'Front mm=600 READY F/J/L'
    Press-RoverKey 'Left'
    Read-RoverStatus 'Front mm=0 STOP NO ECHO'
    Read-RoverStatus 'Front mm=600 READY F/J/L'
    Press-RoverKey 'Left'
    $state.lastPulse -= 100
    Update-RoverHold $true
    if (($state.writes -join '') -ne 'UTEH') { throw 'Hold or restart check failed' }
    Release-RoverKey 'Left'
    Read-RoverStatus 'Front mm=0 MANUAL NO ECHO'
    Press-RoverKey 'Right'
    Read-RoverStatus 'Front mm=0 RUN L NO ECHO'
    $state.lastPulse -= 90
    Update-RoverHold $true
    Release-RoverKey 'Right'
    Read-RoverStatus 'Front mm=0 STOP CLOSE / NO ECHO'
    Press-RoverKey 'Up'
    if (($state.writes -join '') -ne 'UTEHKTE') { throw 'Manual no echo check failed' }
    Release-RoverKey 'Up'
    Read-RoverStatus 'Front mm=0 MANUAL NO ECHO'
    Press-RoverKey 'Down'
    Read-RoverStatus 'Front mm=0 RUN B NO ECHO'
    $state.lastPulse -= 90
    Update-RoverHold $true
    Press-RoverKey 'Space'
    Update-RoverHold $true
    Release-RoverKey 'Down'
    if (($state.writes -join '') -ne 'UTEHKTEBTE') { throw 'Reverse or stop failed' }
    Release-RoverKey 'Space'
    foreach ($k in @('C','N','X')) { Press-RoverKey $k; Release-RoverKey $k }
    Read-RoverStatus 'GRADE A -115 -25'
    Read-RoverStatus 'SONAR 500 2900 OK'
    if (($state.sonar -join ',') -ne '500,2900,OK') { throw 'Sonar read failed' }
    Read-RoverStatus 'SONAR 0 0 HIGH'
    if (($state.sonar -join ',') -ne '0,0,HIGH') { throw 'Stale sonar reading' }
    if (($state.writes -join '') -ne 'UTEHKTEBTECNX' -or $state.grade[2] -ne -25) { throw 'Grade controls failed' }
    Write-Output 'PASS: arrows, reverse, hold, trim, reset, stop, release, auto-repeat, missing echo, stale data'
    return
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -Namespace Rover -Name Keys -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern short GetAsyncKeyState(int key);
'@
[Windows.Forms.Application]::EnableVisualStyles()
$form = [Windows.Forms.Form]::new()
$form.Text = if ($Wifi) { "VibraRover | RoverSensors | Wi-Fi" } else { "VibraRover | RoverSensors | $Port" }
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.ClientSize = [Drawing.Size]::new(710,605)
$form.BackColor = [Drawing.Color]::FromArgb(17,24,35)
$form.KeyPreview = $true
function New-RoverLabel($x,$y,$w,$h,$size,$color,$caption) {
    $label = [Windows.Forms.Label]::new()
    $label.SetBounds($x,$y,$w,$h)
    $label.Font = [Drawing.Font]::new('Segoe UI',$size,[Drawing.FontStyle]::Bold)
    $label.ForeColor = [Drawing.Color]::FromName($color)
    $label.Text = $caption
    $label.TextAlign = 'MiddleCenter'
    $form.Controls.Add($label)
    return $label
}
$null = New-RoverLabel 15 12 680 32 12 'DeepSkyBlue' "VibraRover    /    $transport    /    WHEEL CALIBRATION"
$statusLabel = New-RoverLabel 15 46 680 51 21 'Gold' $state.status
$rangeLabel = New-RoverLabel 15 99 680 32 13 'White' 'Front  --'
$infoLabel = New-RoverLabel 14 137 682 52 11 'LightSteelBlue' $state.info
$tiles = @{}
foreach ($entry in @(@('J','Left  /  J',20),@('F','Up  /  F',190),@('B','Down',360),@('L','Right  /  L',530))) {
    $labelText = if ($entry[0] -eq 'B') { 'Reverse' } else { 'Hold to move' }
    $tiles[$entry[0]] = New-RoverLabel $entry[2] 200 160 76 12 'White' ($entry[1]+"`n"+$labelText)
}
$null = New-RoverLabel 20 284 670 42 12 'Salmon' 'STOP   /   Release, Space or E      |      No rear sensor'
$trimLabel = New-RoverLabel 20 330 670 32 13 'White' 'Waiting for wheel settings'
$null = New-RoverLabel 20 364 670 30 11 'DeepSkyBlue' 'Left wheel   1 -   2 +           Right wheel   3 -   4 +           0   Reset'
$liveLabel = New-RoverLabel 20 397 670 30 11 'White' ''
$null = New-RoverLabel 20 431 670 30 10 'LightSteelBlue' 'Adjust by 5 when stopped      /      Enter   Connect      /      Esc   Stop and quit'
$gradeLabel = New-RoverLabel 10 462 690 38 11 'DeepSkyBlue' ''
$null = New-RoverLabel 10 500 690 28 10 'LightSteelBlue' 'Slope setup (motor power OFF)     C   Flat      N   Nose up      X   Disable'
$sonarLabel = New-RoverLabel 10 530 690 30 11 'White' ''
$logLabel = New-RoverLabel 20 563 670 30 10 'LightSteelBlue' ''
$form.Add_PreviewKeyDown({ if ($_.KeyCode.ToString() -in @('Left','Up','Right','Down')) { $_.IsInputKey = $true } })
$form.Add_KeyDown({
    $key = $_.KeyCode.ToString()
    Press-RoverKey $key
    $_.Handled = $true
    if ($key -in @('Q','Escape')) { $form.Close() }
})
$form.Add_KeyUp({ Release-RoverKey $_.KeyCode.ToString() })
$form.Add_Deactivate({ Stop-RoverMotion; $state.held = ''; $state.trimKey = ''; $state.stopHeld = $false })
$timer = [Windows.Forms.Timer]::new()
$timer.Interval = if ($Wifi) { 12 } else { 25 }
$timer.Add_Tick({
    Update-RoverPort
    if ($state.sent) {
        $vk = [int]([Windows.Forms.Keys]$state.held)
        Update-RoverHold ($form.ContainsFocus -and [Rover.Keys]::GetAsyncKeyState($vk) -lt 0)
    }
    $statusLabel.Text = $state.status
    $statusLabel.ForeColor = if ($state.ready -and $state.distance -ne '--') { [Drawing.Color]::SpringGreen } else { [Drawing.Color]::Gold }
    $rangeLabel.Text = 'Front  ' + $state.distance + '      /      Stop  25 cm      /      Start  30 cm'
    $infoLabel.Text = $state.info
    if ($state.pwm) {
        $p = $state.pwm
        $trimLabel.Text = "Forward PWM     Left  $($p[0])      Right  $($p[1])"
        $liveLabel.Text = "Active PWM   $($p[3]) / $($p[4])          Right turn preset   $($p[2])"
    } else {
        $trimLabel.Text = 'Waiting for wheel settings'
        $liveLabel.Text = ''
    }
    $logLabel.Text = $state.logName
    $s = $state.sonar
    $sonarLabel.Text = switch ($s[2]) {
        'OK' { 'HC-SR04     Raw {0:0.0} cm      Echo {1} us' -f ($s[0]/10.0),$s[1] }
        'HIGH' { 'HC-SR04    Unexpected high level or pulse over 210 ms' }
        'NO_RISE' { 'HC-SR04    No pulse on D12' }
        'TIMEOUT' { 'HC-SR04    No return within 26 ms' }
        'NEAR' { 'HC-SR04    Below 2 cm or short pulse' }
        'FAR' { 'HC-SR04    Beyond 4 m' }
        default { 'HC-SR04    Waiting for data' }
    }
    $g = $state.grade
    $gradeLabel.Text = switch ($g[0]) {
        'C' { 'Measuring flat position. Hold still for 1 second.' }
        'U' { 'Lift the front 10-20 degrees, hold still and press N.' }
        'N' { 'Measuring nose up. Hold still for 1 second.' }
        'R' { 'Lower the rover onto level ground.' }
        'A' {
            $mode = if (!$state.sent) { 'IDLE' } elseif ($state.sent -in @('J','L')) { 'TURN' }
                elseif ($g[2] -gt 0) { 'UPHILL' } elseif ($g[2] -lt 0) { 'DOWNHILL' } else { 'DRIVE' }
            '{0}      Pitch {1:0.0} deg      PWM change {2:+0;-0;0}' -f $mode,($g[1]/10.0),$g[2]
        }
        default { 'Slope assist off. Set the rover on level ground and press C.' }
    }
    foreach ($code in $tiles.Keys) {
        $tiles[$code].BackColor = if ($state.sent -eq $code) { [Drawing.Color]::Teal } else { [Drawing.Color]::FromArgb(33,47,65) }
    }
})
try {
    try {
        $folder = Join-Path $PSScriptRoot '..\temps_reel\logs'
        [void][IO.Directory]::CreateDirectory($folder)
        $file = 'wheels_' + (Get-Date -Format 'yyyyMMdd_HHmmss_fff') + '.csv'
        $state.log = [IO.StreamWriter]::new((Join-Path $folder $file),$false)
        $state.log.AutoFlush = $true
        $state.log.WriteLine('utc,event,status_or_key,front_mm,left_base,right_base,right_turn,active_left,active_right,calibration,pitch_tenths_deg,pwm_delta,raw_mm,echo_us,echo_result')
        $state.logName = "Recording   temps_reel/logs/$file"
    } catch { $state.log = $null }
    if ($Connect) { Connect-RoverPort }
    $timer.Start()
    [void]$form.ShowDialog()
} finally {
    $timer.Dispose()
    Stop-RoverMotion
    Close-RoverPort
    if ($state.log) { $state.log.Dispose() }
    $form.Dispose()
}
