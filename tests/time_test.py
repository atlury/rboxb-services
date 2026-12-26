"""Disposable, distinct clock keys. No system clock is changed."""
import socket,struct,time
from net_test import provision,spawn,tcp
assert __debug__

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

old=exchange()
exchange(wrong=True)
exchange(replay=old)
exchange(grant=b"ADVANCE1") # system clock is already ahead of the signed lower bound
print('Signed time, private supervisor report, wrong pin and replay refusal passed')
