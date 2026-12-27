"""Exercise actual Linux worker processes with isolated, scripted system calls."""
from contextlib import contextmanager
import os, runpy, select, socket, struct, subprocess as sp, sys, tempfile
from pathlib import Path

if not __debug__ or not os.getuid() or os.getuid()!=os.geteuid():
    raise SystemExit("Run unprivileged with assertions enabled")
root=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
net=runpy.run_path(str(here/'net_test.py'))

@contextmanager
def worker(name,role,socks,fixture,cwd=None):
    remap="""import os,sys,fcntl
fds=[fcntl.fcntl(int(a),fcntl.F_DUPFD_CLOEXEC,20) for a in sys.argv[5:]]
for a in sys.argv[5:]:os.close(int(a))
for n,f in enumerate(fds,3):os.dup2(f,n)
os.dup2(0,15)
os.execve(sys.argv[1],sys.argv[1:3],dict(FIXTURE=sys.argv[3],LD_PRELOAD=sys.argv[4],ALSA_CONFIG_PATH="/dev/null"))"""
    fds=[s.fileno() for s in socks]
    exe=audio_exe if name=='audio' else root/('rbd-'+name)
    p=sp.Popen([sys.executable,'-ISc',remap,exe,role,fixture,shim,*map(str,fds)],
               pass_fds=fds,cwd=cwd,stdin=sp.DEVNULL,stderr=sp.PIPE)
    for s in socks:s.close()
    try:
        yield p
    finally:
        if p.poll() is None:p.kill()
        p.wait(5)
        p.stderr.close()

def finished(proc,code,events=b''):
    rc=proc.wait(6)
    log=proc.stderr.read()
    assert (rc,log)==(code,events),(rc,log,code,events)

def pair(kind=socket.SOCK_SEQPACKET):
    a,b=socket.socketpair(type=kind)
    a.settimeout(6)
    return a,b

def config(data):
    a,b=pair()
    with a:a.sendall(data)
    return b

def startup():
    for role,count in [('drives',0),('devices',0),('updates',1),('archives',3),('archives',4)]:
        a,b=pair()
        with a,worker('services',role,[b]+[open('/bin/true','rb') for i in range(count)],'ipc') as p:
            a.sendall(b'unknown')
            assert a.recv(4096).startswith(b'Error')
            a.close()
            finished(p,0,b'IW')
    a,b=pair()
    with a,worker('services','devices',[b],'ids') as p:
        for ident,expected in [(2147483647,b'Refresh'),(2147483648,b'Check')]:
            a.sendall(f'allow {ident}'.encode())
            assert a.recv(4096).startswith(b'Error  '+expected)
        a.close()
        finished(p,0)
    a,b=pair()
    path=os.fdopen(os.open('/bin/true',os.O_PATH),'rb',buffering=0)
    with a,worker('services','updates',[b,path],'path') as p:
        a.close()
        finished(p,1)
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/'Volume.img'
        src.write_bytes(b'x')
        src.chmod(0o600)
        a,b=pair()
        with a,worker('services','drives',[b],'grow',cwd=d) as p:
            a.sendall(b'repair')
            assert a.recv(4096).startswith(b'Error') and list(Path(d).iterdir())==[src]
            a.close()
            finished(p,0,b'C')
    for mode in (socket.SOCK_STREAM,socket.SOCK_DGRAM):
        a,b=pair(mode)
        with a,worker('services','drives',[b],'ipc') as p:
            a.close()
            finished(p,1)
    for role,slot in [('devices',4),('updates',4),*[('archives',n) for n in range(4,8)]]:
        a,b=pair()
        applets=[open('/bin/true','rb') for i in range(slot-4)]+[open('/dev/null','rb')]
        with a,worker('services',role,[b,*applets],'ipc') as p:
            a.close()
            finished(p,1)
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'applet'
        f.write_bytes(b'fixture')
        for mode in (0o600,0o722):
            f.chmod(mode)
            a,b=pair()
            with a,worker('services','updates',[b,f.open('rb')],'ipc') as p:
                a.close()
                finished(p,1)
    a,b=pair()
    with a,worker('services','drives',[b],'ipc') as p:
        a.sendall(b'x'*161)
        finished(p,1,b'I')
    a,b=pair()
    a.sendall(b"A00000000")
    with a,worker('seat','activate',[b],'seat') as p:
        packet=a.recv(10)
        assert len(packet)==9 and packet[0]==65
        a.sendall(packet)
        finished(p,0,b'IW')
    a,b=pair()
    with a,worker('seat','suspend',[b],'late-seat') as p:
        packet=a.recv(10)
        assert len(packet)==9 and packet[0]==83
        a.sendall(packet)
        finished(p,1,b'L')
    print('Repair snapshot, USB identifier range, late seat reply, private channels, process controls, applet descriptors, truncation and interrupted packet IPC passed')

def auto_xrun():
    a,b=pair()
    with a,worker('audio','local',[b],'auto-xrun') as p:
        for record,heard in [(4,0),(bytes(19200),0),(1,0),(2,4800),(bytes(960),0),(2,4980),(3,0)]:
            a.sendall(bytes([record]) if isinstance(record,int) else record)
            assert a.recv(8)==struct.pack('<I',heard)
        a.close()
        finished(p,0,b'XR')
    print('ALSA auto-start, drain before START and recovery on next PCM passed')

def audio():
    auto_xrun()
    a,b=pair()
    with a,worker('audio','local',[b],'audio') as p:
        for data in [3,4,3,4,bytes(960),1,bytes(960),2,3,3]:
            a.sendall(bytes([data]) if isinstance(data,int) else data)
            assert a.recv(8)==struct.pack('<I',0)
        a.close()
        finished(p,0,b'IWA')
    a,b=pair()
    with a,worker('audio','local',[b],'nsec') as p:
        a.sendall(bytes([4]))
        finished(p,1)
    a,b=pair()
    with a,worker('audio','local',[b],'late-pcm') as p:
        a.sendall(bytes([4]))
        assert a.recv(8)==bytes(4)
        a.sendall(bytes(960))
        finished(p,1,b'L')
    print('Late PCM write, PCM reset before data, partial write, XRUN, suspension, restart and invalid timestamps passed')

def clock(keys):
    if any(int(line.split()[1],16) & (1<<25) for line in Path('/proc/self/status').read_text().splitlines()
           if line.startswith(('CapPrm:','CapEff:'))):
        raise SystemExit('Refusing CAP_SYS_TIME')
    a,b=pair(socket.SOCK_STREAM)
    b.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,4096)
    b.setblocking(False)
    count=0
    try:
        while True:count+=b.send(bytes(1024))
    except BlockingIOError:pass
    assert count
    left,right=net['tcp']()
    ctl,host=pair(socket.SOCK_STREAM)
    with a,ctl,worker('time','server',[host,right,config(keys['server.seed'])],'server') as server, \
         worker('time','client',[b,left,config(keys['server.pub']+b'ADVANCE1')],'time') as client:
        assert select.select([client.stderr],[],[],5)[0] and client.stderr.read(1)==b'B'
        data=b''.join(iter(lambda:a.recv(4096),b''))
        assert len(data)==count+24 and data[:count]==bytes(count)
        utc,start,end=struct.unpack('>QQQ',data[count:])
        assert utc and 0<start<=end
        finished(client,0,b'WS')
        finished(server,0)
    a,b=pair(socket.SOCK_STREAM)
    left,right=net['tcp']()
    ctl,host=pair(socket.SOCK_STREAM)
    with a,ctl,worker('time','server',[host,right,config(keys['server.seed'])],'server') as server, \
         worker('time','client',[b,left,config(keys['server.pub']+b'ADVANCE1')],'revoke') as client:
        finished(client,1,b'X')
        finished(server,0)
    a,b=pair(socket.SOCK_STREAM)
    left,right=net['tcp']()
    ctl,host=pair(socket.SOCK_STREAM)
    with a,ctl,worker('time','server',[host,right,config(keys['server.seed'])],'server') as server, \
         worker('time','client',[b,left,config(keys['server.pub']+b'ADVANCE1')],'closed-time') as client:
        assert len(a.recv(24,socket.MSG_WAITALL))==24
        finished(client,0,b'CA')
        finished(server,0)
    print('Controller revocation before simulated clock change, one approved change, full report socket, interrupted and short writes passed')

def suspend(keys,slew):
    a,b=pair(socket.SOCK_STREAM)
    left,right=net['tcp']()
    ctl,host=pair(socket.SOCK_STREAM)
    grant=b'SLEW0001' if slew else b'ADVANCE1'
    watch=b'WATCH001' if slew else b''
    with a,ctl,worker('time','server',[host,right,config(keys['server.seed']+watch)],'server') as server, \
         worker('time','client',[b,left,config(keys['server.pub']+grant)],'slew' if slew else 'suspend') as client:
        if slew:
            with a.makefile('rb') as reports:assert len(reports.read(48))==48
        finished(client,1,b'B')
        if not slew:finished(server,0)
    print('Suspended time sample refused before',grant)

def half_close(local):
    a,b=pair(socket.SOCK_STREAM)
    left,right=net['tcp']()
    with a,right,worker('iwarp','client',[b,left],'half') as p:
        assert right.recv(20,socket.MSG_WAITALL)==b'MPA ID Req Frame\x40\1\0\0'
        right.sendall(b'MPA ID Rep Frame\x40\1\0\0')
        first,second=(a,right) if local else (right,a)
        first.shutdown(socket.SHUT_WR)
        assert not second.recv(1)
        second.shutdown(socket.SHUT_WR)
        finished(p,0,b'HD')
    print('iWARP clean half-close across previous idle cutoff passed',local)

def linger():
    left,right=net['udp']()
    control,peer=net['udp']()
    a,b=pair(socket.SOCK_STREAM);c,d=pair(socket.SOCK_STREAM)
    a.shutdown(socket.SHUT_WR);c.shutdown(socket.SHUT_WR)
    with a,c,worker('rist','client',[b,left,control],'linger') as p,worker('rist','server',[d,right,peer],'server') as q:
        assert not a.recv(1) and not c.recv(1)
        finished(p,0,b'BD')
        finished(q,0)
    print('RIST late final report retained all four linger intervals')

def udp_shutdown(keys):
    left,right=net['udp']()
    control,peer=net['udp']()
    a,b=pair(socket.SOCK_STREAM)
    with a,right,peer,worker('rist','client',[b,left,control],'early-refusal') as p:
        finished(p,1,b'E')
    left,right=net['udp']()
    control,peer=net['udp']()
    a,b=pair(socket.SOCK_STREAM);c,d=pair(socket.SOCK_STREAM)
    for s in (a,c):s.shutdown(socket.SHUT_WR)
    with a,c,worker('rist','client',[b,left,control],'lose-report') as p, \
         worker('rist','server',[d,right,peer],'late-refusal') as q:
        assert not a.recv(1) and not c.recv(1)
        finished(p,0,b'D')
        finished(q,0,b'SR')
    left,right=net['udp']()
    client,server=net['pins'](keys)
    a,b=pair(socket.SOCK_STREAM);c,d=pair(socket.SOCK_STREAM)
    with a,c,worker('quic','client',[b,left,client],'queue-time') as p, \
         worker('quic','server',[d,right,server],'quic-end') as q:
        payload=bytes(1024)
        a.sendall(payload)
        assert c.recv(len(payload),socket.MSG_WAITALL)==payload
        c.shutdown(socket.SHUT_WR)
        assert not a.recv(1)
        a.shutdown(socket.SHUT_WR)
        assert not c.recv(1)
        finished(p,0,b'QP')
        finished(q,0,b'DBR')
    print('Direct UDP early refusal, lost final report, late refusal, queued data and final ACK pressure passed')

def negotiation():
    a,b=pair(socket.SOCK_STREAM)
    left,right=net['tcp']()
    right.settimeout(5)
    with a,right,worker('iwarp','client',[b,left],'late-iwarp') as p:
        assert right.makefile("rb").read(20)==b'MPA ID Req Frame\x40\1\0\0'
        right.sendall(b'MPA ID Rep Frame\x40\1\0\0')
        finished(p,1,b'L')
    print('Late iWARP negotiation reply refused')

def homa():
    def port(first):
        s=socket.socket(type=socket.SOCK_DGRAM)
        for p in range(first,first+64):
            try:s.bind(('127.0.0.1',p))
            except OSError:continue
            return s
        raise AssertionError('no test ports')
    def peer(p):return config(struct.pack('=H',2)+struct.pack('!H',p)+socket.inet_aton('127.0.0.1')+bytes(8))
    for invalid in [socket.socket(type=socket.SOCK_DGRAM),port(39000)]:
        a,b=pair(socket.SOCK_STREAM)
        with a,worker('homa','client',[b,invalid,peer(21000)],'homa') as p:finished(p,1)
    left,right=port(21000),port(21000)
    x,y=left.getsockname(),right.getsockname()
    left.sendto(b'.',y);right.sendto(b'.',x)
    a,b=pair(socket.SOCK_STREAM);c,d=pair(socket.SOCK_STREAM)
    a.sendall(b'left');c.sendall(b'right')
    for s in (a,c):s.shutdown(socket.SHUT_WR)
    with a,c,worker('homa','client',[b,left,peer(y[1])],'homa') as p, \
         worker('homa','server',[d,right,peer(x[1])],'homa') as q:
        assert a.recv(16,socket.MSG_WAITALL)==b'right' and c.recv(16,socket.MSG_WAITALL)==b'left'
        for proc in p,q:finished(proc,0,b'HEJF')
    print('Simulated Homa mutual request and reply pressure, unrelated two-page RPC, page return and bound port checks passed')

def inbound_quic(keys,mode):
    left,right=net['udp']()
    client,server=net['pins'](keys)
    a,b=pair(socket.SOCK_STREAM)
    c,d=pair(socket.SOCK_STREAM)
    with a,c,worker('quic','client',[b,left,client],'normal') as p,worker('quic','server',[d,right,server],mode) as q:
        a.sendall(b'one')
        assert c.recv(3,socket.MSG_WAITALL)==b'one'
        for s in (a,c):s.shutdown(socket.SHUT_WR)
        for s in (a,c):assert s.recv(1)==b''
        finished(p,0)
        finished(q,0,b'J')
    print(mode,'delivery across previous idle cutoff passed')

def pressure(kind,aux):
    left,right=net['tcp' if kind=='iwarp' else 'udp']()
    a,b=pair(socket.SOCK_STREAM);c,d=pair(socket.SOCK_STREAM)
    for s in (a,c):s.sendall(b'one');s.shutdown(socket.SHUT_WR)
    with a,c,worker(kind,'client',[b,left,*aux[:1]],kind) as p,worker(kind,'server',[d,right,*aux[1:]],kind) as q:
        for s in (a,c):assert s.recv(32,socket.MSG_WAITALL)==b'one'
        for proc in p,q:
            rc=proc.wait(6)
            events=proc.stderr.read()
            assert rc==0 and sorted(events)==sorted({'quic':b'DJ','rist':b'DRJ','iwarp':b'J'}[kind]),(rc,events)
    print(kind,'data and control send pressure passed')

with tempfile.TemporaryDirectory() as tmp:
    shim=Path(tmp)/'libasound.so.2'
    # Match the PCM imports of a worker linked against the system ALSA library.
    versions=Path(tmp)/'pcm.map'
    versions.write_text("ALSA_0.9 { global: snd_pcm_*; };\n")
    sp.run(['gcc','-shared','-fPIC','-Wall','-Wextra','-Werror','-Wl,-soname,libasound.so.2',
            '-Wl,--version-script='+str(versions),here/'worker_fixture.c','-o',shim,'-ldl'],check=True)
    startup()
    if '--audio' in sys.argv:
        audio_exe=root/'rbd-audio'
        if not audio_exe.exists():
            # On the x86 test image, link the temporary worker against the
            # same test-only shared object without installing an ALSA stack.
            cc=Path(tmp)/'clang'
            cc.write_text("""#!/bin/sh
case "$1" in @*) set -- "$@" "$AUDIO_FIXTURE/libasound.so.2" "-Wl,-rpath,$AUDIO_FIXTURE";; esac
exec /usr/bin/clang "$@"
""")
            cc.chmod(0o700)
            os.environ.update(BLOOD_CC=str(cc),BLOOD_DIRECT_LD="0",AUDIO_FIXTURE=tmp)
            runpy.run_path(str(here.parent/'build.py'))['linux'](Path(tmp),'rbd-audio')
            audio_exe=Path(tmp)/'rbd-audio'
        audio()
    if '--network' in sys.argv:
        negotiation()
        homa()
        keys=net['provision']()
        clock(keys)
        suspend(keys,False)
        suspend(keys,True)
        half_close(True)
        half_close(False)
        linger()
        udp_shutdown(keys)
        pressure('iwarp',())
        pressure('rist',net['udp']())
        pressure('quic',net['pins'](keys))
        for mode in ('quic-rx','quic-ack'):inbound_quic(keys,mode)
        print('Homa, iWARP, RIST and QUIC started at 14.95 s and retried after 15 s')
