"""Linux loopback only. Give each child exactly its private and transport descriptors."""
import contextlib, os, socket, subprocess, sys, threading, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

root=Path(sys.argv[1]).resolve()

def tcp():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        s.listen(1)
        client=socket.create_connection(s.getsockname(),timeout=4)
        return client,s.accept()[0]

def udp():
    a,b=[socket.socket(type=socket.SOCK_DGRAM) for _ in range(2)]
    for fd in (a,b):fd.bind(('127.0.0.1',0))
    a.connect(b.getsockname())
    b.connect(a.getsockname())
    return a,b

def spawn(kind,role,socks):
    # Remap after exec so no Python runs between fork and exec in the parent.
    code="""import os,sys,fcntl
fds=[fcntl.fcntl(int(arg),fcntl.F_DUPFD_CLOEXEC,20) for arg in sys.argv[3:]]
for arg in sys.argv[3:]: os.close(int(arg))
for i,fd in enumerate(fds,3):os.dup2(fd,i)
os.execv(sys.argv[1],sys.argv[1:3])"""
    fds=[s.fileno() for s in socks]
    p=subprocess.Popen([sys.executable,'-ISc',code,root/('rbd-'+kind),role,*map(str,fds)],pass_fds=fds)
    for s in socks:s.close()
    return p

@contextlib.contextmanager
def pair(kind,*links):
    a,x=socket.socketpair()
    b,y=socket.socketpair()
    procs=[]
    try:
        for i,(s,role) in enumerate(((x,'client'),(y,'server'))):
            procs.append(spawn(kind,role,[s]+[link[i] for link in links]))
        for s in (a,b):s.settimeout(8)
        yield a,b,procs
    finally:
        for s in (a,b,x,y):s.close()
        for p in procs:
            if p.poll() is None:p.kill()
            p.wait()

def transfer(kind,*links):
    def push(fd,data):
        fd.sendall(data)
        fd.shutdown(socket.SHUT_WR)
    def read(fd):
        return b''.join(iter(lambda:fd.recv(16384),b''))
    with pair(kind,*links) as (a,b,procs):
        x,y=os.urandom(360829),os.urandom(202003)
        with ThreadPoolExecutor(4) as pool:
            jobs=[pool.submit(push,a,x),pool.submit(push,b,y),pool.submit(read,a),pool.submit(read,b)]
            assert [job.result(12) for job in jobs]==[None,None,y,x]
        assert [p.wait(5) for p in procs]==[0,0]
    print(kind,'duplex, byte equality and half-close OK')

def benchmark(kind,*links):
    # Measure established loopback streams with one in-flight request.
    import json, statistics
    def receive(fd,size):
        data=bytearray()
        while len(data)<size:
            part=fd.recv(size-len(data))
            if not part:raise EOFError(kind)
            data.extend(part)
        return data
    with pair(kind,*links) as (a,b,_),ThreadPoolExecutor(1) as pool:
        rtt=[]
        for i in range(51):
            message=bytes([i])*128
            start=time.perf_counter_ns()
            a.sendall(message)
            b.sendall(receive(b,len(message)))
            echo=receive(a,len(message))
            if echo!=message:raise ValueError(kind)
            rtt.append((time.perf_counter_ns()-start)/1000)
        payload=bytes(range(256))*1024
        bulk=[]
        for _ in range(6):
            start=time.perf_counter_ns()
            sent=pool.submit(a.sendall,payload)
            data=receive(b,len(payload))
            sent.result()
            elapsed=time.perf_counter_ns()-start
            if data!=payload:raise ValueError(kind)
            bulk.append(len(payload)*1e9/elapsed/1048576)
    # Exclude the handshake and first bulk transfer.
    print(json.dumps(dict(transport=kind,rtt_128B_median_us=round(statistics.median(rtt[1:]),1),
        rtt_128B_p95_us=round(sorted(rtt[1:])[47],1),bulk_256KiB_MiB_s=round(statistics.median(bulk[1:]),2))))

def iwarp():
    transfer('iwarp',tcp())
    for reply in (b'bad', b'MPA ID Rep Frame\x40\1\0\0'+b'\x00\x12\x41\x43'+bytes(20)):
        a,b=socket.socketpair()
        x,y=tcp()
        p=spawn('iwarp','client',[b,x])
        with a,y:
            y.settimeout(3)
            assert y.makefile("rb").read(20)==b'MPA ID Req Frame\x40\1\0\0'
            y.sendall(reply)
            y.shutdown(socket.SHUT_WR)
            assert p.wait(4)==1 and a.recv(1)==b''
    for length in (17,8211):
        a,b=socket.socketpair()
        x,y=tcp()
        with a,y,spawn('iwarp','client',[b,x]) as p:
            try:
                y.settimeout(3)
                assert y.recv(20,socket.MSG_WAITALL)==b'MPA ID Req Frame\x40\1\0\0'
                y.sendall(b'MPA ID Rep Frame\x40\1\0\0'+length.to_bytes(2,'big'))
                # Do not signal EOF or provide any payload.
                assert p.wait(3)==1
            finally:
                if p.poll() is None:p.kill()
    print('iwarp invalid lengths, incomplete reply and CRC failure refused')
@contextlib.contextmanager
def loss():
    import select
    left,x=udp()
    y,right=udp()
    stop=threading.Event()
    stats=set()
    def relay():
        held=None
        count=0
        while not stop.is_set():
            for src in select.select([x,y],[],[],.05)[0]:
                data=src.recv(2048)
                if src is y:
                    x.send(data)
                    continue
                if data[11]&1:
                    stats.add('retry')
                else:
                    count+=1
                    if count in (1,7,8,34) or data[1]&128:
                        stats.add('lost')
                        continue
                    if count==3:
                        held=data
                        continue
                y.send(data)
                if held:
                    y.send(held)
                    y.send(held)
                    held=None
                    stats.add('reorder')
    worker=threading.Thread(target=relay)
    worker.start()
    try:
        yield left,right
    finally:
        stop.set()
        worker.join(2)
        for s in (left,x,y,right):s.close()
    assert stats=={'retry','reorder','lost'},stats
    print('rist lost first, burst, duplicate, reorder and lost FIN recovered')

def desktop(kind,links):
    import tempfile,struct
    stream=root/'rbd-stream'
    with tempfile.TemporaryDirectory() as tmp:
        def launch(cmd,**kw):
            return subprocess.Popen(['sh','-ec',cmd,'sh',stream],cwd=tmp,**kw)
        for name in ('host','view'):
            assert launch(f'umask 077; exec "$1" identity 3>{name}.seed >{name}.pub').wait(5)==0
        pic=b'RBA1'+struct.pack('<HH',64,32)+bytes([5,33,51,255])*(64*32)
        data=(struct.pack('<I',len(pic))+pic)*3
        for fail in (False,True):
            with pair(kind,*links()) as (a,b,procs):
                children=[]
                try:
                    for fd,role,peer,mode in [(a,'view','view' if fail else 'host','exact'),(b,'host','view','private')]:
                        cmd=f'exec "$1" {role} fd 7 {mode} 7<&{fd.fileno()} 3<{role}.seed 4<{peer}.pub'
                        children.append(launch(cmd,pass_fds=(fd.fileno(),),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE))
                        fd.close()
                    view,host=children
                    _,log=host.communicate(data,timeout=10)
                    out,err=view.communicate(timeout=10)
                    assert host.returncode==view.returncode==int(fail),(log,err)
                    assert out==(b'' if fail else data)
                finally:
                    for p in children:
                        if p.poll() is None:p.kill()
                        p.wait()
    print(kind,'rbd-stream encrypted frames and wrong peer refusal OK')

def provision():
    import tempfile
    stream=root/'rbd-stream'
    with tempfile.TemporaryDirectory() as tmp:
        for name in ('client','server','other'):
            subprocess.run(['sh','-ec','umask 077; exec "$1" identity 3>"$2.seed" >"$2.pub"','sh',stream,name],
                           cwd=tmp,check=True,timeout=5)
        return {p.name:p.read_bytes() for p in Path(tmp).iterdir()}

def pins(keys,wrong=False):
    result=[]
    for name,peer in [('client','other' if wrong else 'server'),('server','client')]:
        p,q=socket.socketpair(type=socket.SOCK_SEQPACKET)
        with p:p.sendall(keys[name+'.seed']+keys[peer+'.pub'])
        result.append(q)
    return result

def homa():
    import struct
    ports=(25172,25173)
    links=[]
    configs=[]
    for i in range(2):
        fd=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,146)
        fd.bind(('127.0.0.1',ports[i]))
        p,q=socket.socketpair(type=socket.SOCK_SEQPACKET)
        with p:p.sendall(b'\x02\0'+struct.pack('!H',ports[1-i])+socket.inet_aton('127.0.0.1')+bytes(8))
        links.append(fd)
        configs.append(q)
    return links,configs

@contextlib.contextmanager
def quic_loss():
    # Discard the first Initial. Simulate a wire error on the first Handshake
    # and on one short-header packet. Deliver a later packet twice.
    import select
    left,x=udp()
    y,right=udp()
    stop=threading.Event()
    seen=set()
    def relay():
        while not stop.is_set():
            for src in select.select([x,y],[],[],.04)[0]:
                data=src.recv(2048)
                dst=y if src is x else x
                if data[0]&0xf0==0xc0 and 'initial' not in seen:
                    assert len(data)==1200
                    seen.add('initial')
                    continue
                level='handshake' if data[0]&0xf0==0xe0 else 'application' if data[0]&128==0 else ''
                if level and level not in seen:
                    data=data[:-1]+bytes([data[-1]^1])
                    seen.add(level)
                elif level=='application' and len(data)>900 and 'duplicate' not in seen:
                    seen.add('duplicate')
                    dst.send(data)
                dst.send(data)
    worker=threading.Thread(target=relay)
    worker.start()
    try:
        yield left,right
    finally:
        stop.set()
        worker.join(2)
        for s in (left,x,y,right):s.close()
    assert seen=={'initial','handshake','application','duplicate'},seen
    print('quic lost Initial, damaged Handshake and application packets, duplicate delivery OK')

def partial_record(coalesced=False):
    # One byte of an inbound length has arrived. Traffic sent by the
    # local desktop must not renew that partial record's deadline.
    ctl,app=socket.socketpair()
    client,peer=tcp()
    with ctl,peer,spawn('iwarp','client',[app,client]) as p:
        try:
            peer.settimeout(3)
            assert peer.recv(20,socket.MSG_WAITALL)==b'MPA ID Req Frame\x40\1\0\0'
            peer.sendall(b'MPA ID Rep Frame\x40\1\0\0')
            prefix=b''
            if coalesced:
                # Collect valid serials and return two frames plus part
                # of the third in one write. Keep the reverse lane busy.
                for word in (b'aa',b'bb',b'cc'):
                    ctl.sendall(word)
                    prefix+=peer.recv(28,socket.MSG_WAITALL)
                assert len(prefix)==84
                prefix=prefix[:-1]
            start=time.monotonic()
            peer.sendall(prefix or bytes(1))
            if coalesced:
                ctl.settimeout(3)
                assert ctl.recv(4,socket.MSG_WAITALL)==b'aabb'
            for i in range(4):
                ctl.sendall(b'ok')
                assert len(peer.recv(28,socket.MSG_WAITALL))==28
                time.sleep(3)
            assert p.wait(6)==1 and 14<=time.monotonic()-start<=18 and ctl.recv(1)==b''
        finally:
            if p.poll() is None:p.kill()
    print('iwarp partial record timed out during opposite-direction progress')

def refuse():
    for kind,link in [('homa',udp()),('quic',tcp()),('rist',tcp()),('iwarp',udp())]:
        a,b=socket.socketpair()
        x,y=link
        with a,y:
            p=spawn(kind,'client',[b,x])
            assert p.wait(3)==1
            assert a.recv(1)==b''
    print('four wrong transport descriptors refused')

def server_first(keys):
    with pair('quic',udp(),pins(keys)) as (a,b,procs):
        b.sendall(b'first')
        assert a.recv(5,socket.MSG_WAITALL)==b'first'
    print('quic server-first application OK')

if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    if os.geteuid()==0:raise SystemExit('run as an ordinary user')
    if len(sys.argv)==3 and sys.argv[2]=='--homa':
        transfer('homa',*homa())
        desktop('homa',homa)
    elif sys.argv[2:]==['--bench']:
        benchmark('iwarp',tcp())
        benchmark('rist',udp(),udp())
        benchmark('quic',udp(),pins(provision()))
    elif sys.argv[2:]==['--deadline']:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(partial_record,(False,True)))
    elif len(sys.argv)==2:
        refuse()
        iwarp()
        transfer('rist',udp(),udp())
        with loss() as data:transfer('rist',data,udp())
        desktop('iwarp',lambda:[tcp()])
        desktop('rist',lambda:[udp(),udp()])
        keys=provision()
        transfer('quic',udp(),pins(keys))
        with quic_loss() as data:transfer('quic',data,pins(keys))
        server_first(keys)
        desktop('quic',lambda:[udp(),pins(keys)])
        with pair('quic',udp(),pins(keys,True)) as (a,b,ps):
            assert ps[0].wait(4)==1 and a.recv(1)==b''
        print('quic wrong TLS pin refused')
    else:raise SystemExit('usage: net_test.py BIN [--homa|--deadline|--bench]')
