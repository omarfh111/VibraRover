"""Exercise the Windows Wi-Fi driver against a loopback-only ESP32/Uno."""
import hashlib
import hmac
import os
from pathlib import Path
import socket
import subprocess
import time


def crc(data):
    value = 0
    for b in data:
        value ^= b
        for _ in range(8):
            value = ((value << 1) ^ (7 if value & 128 else 0)) & 255
    return value


def test_keyboard():
    root = Path(__file__).resolve().parents[2]
    key = bytes(16)  # Only used by this mock, never sent to a physical rover.
    script = """
$ErrorActionPreference='Stop'
Add-Type -Path .\\uno\\RoverWifi.cs
$w=[RoverWifi]::new('127.0.0.1', ('0'*32))
try {
    $clock=[Diagnostics.Stopwatch]::StartNew()
    do {Start-Sleep -Milliseconds 10; $data=$w.Tick()} until ($data -match 'READY' -or $clock.ElapsedMilliseconds -gt 3000)
    if($data -notmatch 'READY'){throw 'No handshake'}
    $w.Queue('U')
    $clock.Restart()
    while($clock.ElapsedMilliseconds -lt 1300){
        Start-Sleep -Milliseconds 23
        $w.Queue('T')
        [void]$w.Tick()
    }
    $w.Queue('E')
    Start-Sleep -Milliseconds 340
    [void]$w.Tick()
    $w.Queue('H')
    for($i=0;$i -lt 12;$i++){ Start-Sleep -Milliseconds 23; $w.Queue('T'); [void]$w.Tick() }
    # Simulate a frozen UI. The network worker must not keep the wheels running.
    Start-Sleep -Milliseconds 510
    [void]$w.Tick()
    $w.Queue('K')
    for($i=0;$i -lt 25;$i++){ Start-Sleep -Milliseconds 23; $w.Queue('T'); [void]$w.Tick() }
    $w.Queue('E')
    Start-Sleep -Milliseconds 220
} finally { $w.Dispose() }
"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 4210))
        sock.settimeout(.003)
        proc = subprocess.Popen(['powershell.exe', '-NoProfile', '-Command', script], cwd=root)
        check = seq = polls = 0
        token = 8
        step = time.monotonic()
        deadline = step + 12
        last_hold = started = 0
        state = 12
        actions = []
        dropped = set()
        challenge = os.urandom(8)
        pending = None
        try:
            while proc.poll() is None:
                now = time.monotonic()
                assert now < deadline, 'test timeout'
                if now >= step:
                    step += .053
                    seq = (seq + 1) % 256
                    if state == 11 and now-started > .15:
                        state = 2
                        actions.append('tilt')
                    elif state == 2:
                        state = 12
                    frame = bytearray([165, seq, 88, 2 + 16*token, 88, 0, 0, 192+state, 0, check if seq%3 == 1 else 5])
                    frame.append(crc(frame))
                    challenge = os.urandom(8)
                    if pending:
                        tag, code = pending
                        if code == '?':
                            check = (check + 1) % 256
                        elif code in 'UBHK' and tag == token and state == 12:
                            token += 1
                            started = last_hold = now
                            state = 8 + 'UBHK'.index(code)
                            actions.append(code)
                        elif code == 'T' and 8 <= state <= 11:
                            last_hold = now
                        elif code == 'E' and 8 <= state <= 11:
                            actions.append(('stop', round(now-started, 3)))
                            state = 12
                    pending = None
                    if 8 <= state <= 11:
                        assert now-last_hold < .25, ('unintended timeout', actions)
                try:
                    packet, addr = sock.recvfrom(100)
                except socket.timeout:
                    continue
                if len(packet) == 8:
                    polls += 1
                    if polls % 5 == 0:
                        continue
                    response = packet + challenge + frame
                    sock.sendto(response + hmac.digest(key, response, hashlib.sha256), addr)
                elif len(packet) == 42 and packet[:8] == challenge:
                    assert packet[10:] == hmac.digest(key, packet[:10], hashlib.sha256)
                    code = chr(packet[9])
                    if code in 'UE' and code not in dropped:
                        dropped.add(code)
                        continue
                    pending = packet[8], code
                    challenge = os.urandom(8)
            assert proc.returncode == 0
            assert len(actions) == 6 and actions[::2] == ['U', 'H', 'K'], actions
            assert actions[1][0] == actions[3][0] == 'stop' and actions[5] == 'tilt', actions
            assert 1.1 < actions[1][1] < 1.55 and actions[3][1] < .6, actions
            print('PASS dropped start, dropped stop, 20% poll loss, UI stall and tilt interlock', actions)
        finally:
            if proc.poll() is None:
                proc.kill()


if __name__ == '__main__':
    test_keyboard()
