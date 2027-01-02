using System;
using System.Net;
using System.Net.Sockets;
using System.Diagnostics;
using System.Threading;
using System.Security.Cryptography;

// Replies are handled on arrival. Only fresh UI input can renew the short hold lease.
public sealed class RoverWifi : IDisposable {
    readonly UdpClient udp = new UdpClient(AddressFamily.InterNetwork);
    readonly RandomNumberGenerator random = RandomNumberGenerator.Create();
    readonly HMACSHA256 mac;
    readonly Stopwatch time = Stopwatch.StartNew();
    readonly byte[] nonce = new byte[8];
    readonly object gate = new object();
    readonly AutoResetEvent wake = new AutoResetEvent(false);
    readonly Thread worker;
    volatile bool closing;
    long queued, lastFrame = -1000, holdAt = -1000;
    int token, startToken, state = -1;
    string inbox = "";
    char held;
    int sequence = -1;
    char pending;
    int check = -1;
    bool confirmed;
    public RoverWifi(string ip, string hex) {
        IPAddress address = IPAddress.Parse(ip);
        if (address.AddressFamily != AddressFamily.InterNetwork || hex.Length != 32)
            throw new ArgumentException("Check IPv4 address and pairing key.");
        byte[] secret = new byte[16];
        for(int i=0;i<16;i++) secret[i] = Convert.ToByte(hex.Substring(2*i,2),16);
        mac = new HMACSHA256(secret);
        Array.Clear(secret,0,secret.Length);
        udp.Connect(address,4210);
        worker = new Thread(Pump) { IsBackground = true, Name = "Rover telemetry" };
        worker.Start();
    }
    public void Queue(char code) {
        lock(gate) {
            long now = time.ElapsedMilliseconds;
            if(code=='T') {
                if(held!=0 && now-holdAt<100) holdAt=now;
                return;
            }
            if("UHKB".IndexOf(code)>=0) {
                if(!confirmed || now-lastFrame>120 || state<12 || held!=0) return;
                startToken=token;
                held=code;
                holdAt=now;
            } else if(code=='E') held='\0';
            pending=code;
            queued=now;
            wake.Set();
        }
    }
    static bool Same(byte[] a, int offset, byte[] b) {
        int diff=0;
        for(int i=0;i<b.Length;i++) diff |= a[offset+i]^b[i];
        return diff==0;
    }
    public static string Decode(byte[] p) {
        if(p.Length!=59 || p[16]!=165 || (p[23]&240)!=192) return null;
        int crc=0;
        for(int i=16;i<26;i++) {
            crc ^= p[i];
            for(int j=0;j<8;j++) crc=((crc<<1)^((crc&128)!=0?7:0))&255;
        }
        int distance=p[18]+256*(p[19]&15), status=p[23]&15;
        if(crc!=p[26] || distance>4000 || status>14) return null;
        string[] states={"WAIT NO ECHO","STOP IMU","STOP TILT / CHECK Z","WAIT CALIBRATION",
            "STOP ECHO STUCK","STOP CLOSE / NO ECHO","STOP TOO CLOSE","WAIT CLEARANCE",
            "RUN F","RUN B","RUN J","RUN L","READY F/J/L","MANUAL READY","MANUAL NO ECHO"};
        string extra;
        if(p[17]%3==0) extra=String.Format("PWM {0} {1} {2} {3} {4}",p[20],p[21],p[22],p[24],p[25]);
        else if(p[17]%3==1) extra=String.Format("GRADE {0} {1} {2}",(char)p[20],
            unchecked((short)(p[21]+256*p[22])),unchecked((sbyte)p[24]));
        else {
            string[] echo={"NO_RISE","TIMEOUT","HIGH","FAR","NEAR","OK"};
            if(p[25]>=echo.Length) return null;
            extra=String.Format("SONAR {0} {1} {2}",p[20]+256*p[21],p[22]+256*p[24],echo[p[25]]);
        }
        string suffix=status>=8 && status<=11 && distance==0 ? " NO ECHO" : "";
        return extra+"\nFront mm="+distance+" "+states[status]+suffix+"\n";
    }
    public string Tick() {
        lock(gate) {
            string batch=inbox;
            inbox="";
            return time.ElapsedMilliseconds-lastFrame<120 ? batch : "";
        }
    }

    // Never renew movement from the network thread alone. A released key,
    // stale UI, or safety stop cancels both the start request and the hold.
    void Stop(long now) {
        pending='E';
        queued=now;
        held='\0';
    }

    void Reply(byte[] p, long now, bool fresh) {
        if(held!=0 && (now-holdAt>=100 || state<8)) Stop(now);
        if(held!=0 && state>=8 && state<=11) {
            if(held!="UBHK"[state-8]) Stop(now);
            else pending='\0';
        }
        char code=pending;
        byte type=1;
        if(code=='E') {
            if(now-queued>200) { pending='\0'; return; }
        } else if(held!=0 && state>=12) {
            // Older boards do not carry a token. Send once on those builds.
            if(code==0) return;
            if(now-queued>165 || token!=startToken) { Stop(now); code='E'; }
            else if(startToken>=8) type=(byte)startToken;
            else pending='\0';
        } else if(held!=0) {
            if(!fresh) return;
            code='T';
        } else if(code!=0) {
            pending='\0';
            if(now-queued>100) return;
        } else if(!confirmed && check>=0 && fresh) code='?';
        else return;

        byte[] cmd=new byte[42];
        Array.Copy(p,8,cmd,0,8);
        cmd[8]=type; cmd[9]=(byte)code;
        mac.ComputeHash(cmd,0,10).CopyTo(cmd,10);
        udp.Send(cmd,cmd.Length);
    }

    void Poll() {
        random.GetBytes(nonce);
        long sent=time.ElapsedMilliseconds;
        udp.Send(nonce,nonce.Length);
        // A late datagram from the previous poll must not consume this
        // request's receive slot. Keep waiting for its own nonce until deadline.
        for(int i=0;i<8;i++) {
            int remaining=40-(int)(time.ElapsedMilliseconds-sent);
            if(remaining<=0 || !udp.Client.Poll(remaining*1000, SelectMode.SelectRead)) return;
            IPEndPoint source=null;
            byte[] p=udp.Receive(ref source);
            if(p.Length!=59 || !Same(p,0,nonce) || !Same(p,27,mac.ComputeHash(p,0,27))) continue;
            string lines=Decode(p);
            if(lines==null) continue;
            lock(gate) {
                long now=time.ElapsedMilliseconds;
                if(closing || now-sent>40) return;
                bool fresh=sequence!=p[17];
                if(fresh) {
                    if(now-lastFrame>170 && held!=0) Stop(now);
                    sequence=p[17];
                    token=p[19]>>4;
                    state=p[23]&15;
                    lastFrame=now;
                    if(!confirmed && sequence%3==1) {
                        if(check<0) check=p[25];
                        else if(check!=p[25]) confirmed=true;
                    }
                    if(confirmed) inbox=(inbox.Length>768 ? "" : inbox)+lines;
                }
                if(now-lastFrame<=90) Reply(p,now,fresh);
            }
            return;
        }
    }

    void Pump() {
        while(!closing) {
            try { Poll(); }
            catch(SocketException) { if(closing) break; }
            catch(ObjectDisposedException) { break; }
            // Wake immediately on press/release. Keep polling during loss.
            wake.WaitOne(9);
        }
    }

    public void Dispose() {
        closing=true;
        wake.Set();
        worker.Join();
        udp.Close(); mac.Dispose(); random.Dispose(); wake.Dispose();
    }
}
