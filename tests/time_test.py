"""Disposable, distinct clock keys. No system clock is changed."""
import os,runpy,socket,struct,time
from pathlib import Path
if not __debug__ or os.geteuid()==0: raise SystemExit("Run unprivileged with assertions enabled")
net=runpy.run_path(str(Path(__file__).with_name('net_test.py')))
provision,spawn,tcp,pair=(net[k] for k in ('provision','spawn','tcp','pair'))

def config(data):
    a,b=socket.socketpair(type=socket.SOCK_SEQPACKET)
    with a:a.sendall(data)
    return b

keys=provision()
def exchange(wrong=False,replay=None,grant=b""):
    read,client=socket.socketpair()
    tx,left=tcp()
    right,rx=tcp()
    local,server=socket.socketpair()
    before=time.time_ns()
    with read,left,right,local:
        for s in [left,right,read]:s.settimeout(4)
        c=spawn('time','client',[client,tx,config(keys['other.pub' if wrong else 'server.pub']+grant)])
        h=spawn('time','server',[server,rx,config(keys['server.seed'])])
        try:
            nonce=left.recv(40,socket.MSG_WAITALL)
            assert len(nonce)==40 and nonce[:8]==b'RBTIME01'
            right.sendall(nonce)
            raw=right.recv(3357,socket.MSG_WAITALL)
            assert len(raw)==3357 and raw[:40]==nonce and h.wait(4)==0
            left.sendall(replay or raw)
            report=read.recv(24,socket.MSG_WAITALL)
            if wrong or replay or grant:
                assert c.wait(4)==1 and not report
            else:
                utc,start,end=struct.unpack('>QQQ',report)
                assert c.wait(4)==0 and before<=utc<=time.time_ns()
                assert 0<=end-start<=2000000000
            return raw
        finally:
            for p in [c,h]:
                if p.poll() is None:p.kill()
                p.wait(4)

for grant in (b"",b"ADVANCE1",b"SLEW0001",b"WATCH001"):
    read,client=socket.socketpair()
    tx,left=tcp()
    with read,left:
        left.settimeout(4)
        c=spawn('time','client',[client,tx,config(bytes(1952)+grant)])
        try:
            assert c.wait(4)==1 and not left.recv(1) and not read.recv(1)
        finally:
            if c.poll() is None:c.kill()
            c.wait(4)

old=exchange()
exchange(wrong=True)
exchange(replay=old)
exchange(grant=b"ADVANCE1") # system clock is already ahead of the signed lower bound
print('Signed time, private supervisor report, wrong pin and replay refusal passed')

# Watch uses a fresh nonce per exchange. Revocation interrupts the long
# cadence wait at both endpoints without a signal or a network request.
with pair('time',tcp(),(config(keys['server.pub']+b'WATCH001'),config(keys['server.seed']+b'WATCH001'))) as (read,ctl,procs):
    previous=0
    last=0
    for i in range(3):
        utc,start,end=struct.unpack('>QQQ',read.recv(24,socket.MSG_WAITALL))
        assert previous<utc<=time.time_ns() and 0<=end-start<=2000000000
        assert not i or start-last>=1990000000
        previous,last=utc,end
    assert all(p.poll() is None for p in procs)
    read.close()
    assert all(p.wait(3)==1 for p in procs)
print('Three signed time samples, cadence and controller revocation passed')
