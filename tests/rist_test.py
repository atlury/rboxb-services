"""Loopback wire checks for the private RBD1 stream profile, without a second Blood worker."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import os
from pathlib import Path
import runpy
import select
import socket
import struct
import sys
import time

PEER = 0xffff0010  # The second RTP packet crosses sequence zero.
def rtp(serial, body, retry=False):
    return struct.pack('!BBHIII', 128, 96 if body else 224, (65535+serial)%65536,
                       90_000+serial*3000, PEER+retry, serial) + body

def report(source, sent, target, credit, nack=None):
    rr = struct.pack('!BBHI', 128, 201, 1, source)
    name = f'{source:08x}'.encode()
    sdes = struct.pack('!BBHIBB8s2x', 129, 202, 4, source, 1, 8, name)
    app = struct.pack('!BBHI4sIII', 128, 204, 5, source, b'RBD1', sent, target, credit)
    feedback = b'' if nack is None else struct.pack('!BBHIIHH', 129, 205, 3, source, target, *nack)
    return rr + sdes + app + feedback

def ports(stack):
    for _ in range(32):
        data, ctrl = [stack.enter_context(socket.socket(type=socket.SOCK_DGRAM)) for _ in range(2)]
        data.bind(('127.0.0.1',0))
        host, port = data.getsockname()
        if port%2 == 0:
            try:
                ctrl.bind((host,port+1))
                return data, ctrl
            except OSError:
                pass
        data.close()
        ctrl.close()
    raise RuntimeError('no adjacent loopback ports available')

@contextlib.contextmanager
def session(spawn):
    with contextlib.ExitStack() as stack:
        app, local = [stack.enter_context(s) for s in socket.socketpair()]
        data, ctrl = ports(stack)
        remote = ports(stack)
        for a, b in zip((data,ctrl),remote):
            a.connect(b.getsockname())
            b.connect(a.getsockname())
        for s in (app,data,ctrl):
            s.settimeout(3)
        proc = spawn('rist','client',[local,*remote])
        try:
            hello = ctrl.recv(2048)
            worker = struct.unpack_from('!I',hello,4)[0]
            assert worker%4 == 2 and hello == report(worker,0,0,0)
            yield app, data, ctrl, worker, proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)

def next_report(ctrl, want):
    # Periodic RR packets can precede a state transition in either UDP queue.
    for _ in range(12):
        got = ctrl.recv(2048)
        if got == want:
            return
    raise AssertionError((got.hex(),want.hex()))

def original(data, worker, serial, body):
    packet = data.recv(2048)
    v, pt, seq, _, ssrc, n = struct.unpack_from('!BBHIII',packet)
    assert (v,pt,ssrc,n) == (128,96 if body else 224,worker,serial)
    assert seq == ((worker>>16)+serial)%65536 and packet[16:] == body
    return packet

def interop(spawn):
    with session(spawn) as (app,data,ctrl,worker,proc):
        originals = []
        for serial in range(32):
            body = bytes([serial]) * (1184 if serial == 0 else 9)
            app.sendall(body)
            originals.append(original(data,worker,serial,body))
        app.shutdown(socket.SHUT_WR)
        next_report(ctrl, report(worker,32,0,0))
        assert not select.select([data],[],[],0.04)[0]  # FIN waits for credit.

        # Generic NACK selects PID, PID+2 and PID+16. The retransmit flag is
        # the only byte change, including for the original RTP timestamp.
        ctrl.send(report(PEER,0,worker,0,((worker>>16),0x8002)))
        for i in (0,2,16):
            packet = originals[i]
            assert data.recv(2048) == packet[:11] + bytes([packet[11]|1]) + packet[12:]
        ctrl.send(report(PEER,0,worker,32))
        original(data,worker,32,b'')
        ctrl.send(report(PEER,6,worker,33))

        # Queue the final marker out of order. Three holes remain. Credit
        # may advance only after the serials before each hole reach fd 3.
        chunks = [b'one',b'two',b'three',b'four',b'five',b'']
        for serial in (2,5,4,2):
            data.send(rtp(serial,chunks[serial]))
        next_report(ctrl,report(worker,33,PEER,0,(65535,5)))
        assert not select.select([app],[],[],0)[0]
        for serial in (0,1):
            data.send(rtp(serial,chunks[serial],True))
        next_report(ctrl,report(worker,33,PEER,3,(2,0)))
        assert app.recv(11,socket.MSG_WAITALL) == b'onetwothree'
        data.send(rtp(3,chunks[3],True))
        next_report(ctrl,report(worker,33,PEER,6))
        assert b''.join(iter(lambda:app.recv(128),b'')) == b'fourfive'
        assert proc.wait(timeout=3) == 0
    print('rist independent RBD1 peer, 32-slot credit, NACK, sequence wrap and ordered FIN passed')

def pacing(spawn):
    # Aggregate several gaps so scheduler noise in a single interval
    # cannot make an early repeated report look on time.
    with session(spawn) as (app,data,ctrl,worker,proc):
        data.send(rtp(1,b'x'))
        wanted=report(worker,0,PEER,0,(65535,0))
        next_report(ctrl,wanted)
        start=time.monotonic()
        for _ in range(6):
            until=time.monotonic()+1
            while time.monotonic()<until:
                ctrl.send(report(PEER,2,worker,0))
                if select.select([ctrl],[],[],0.004)[0] and ctrl.recv(2048)==wanted:
                    break
            else:
                raise AssertionError('missing repeated gap report')
        assert time.monotonic()-start>=0.16
        assert proc.poll() is None

def timeout_case(spawn,mode):
    with session(spawn) as (app,data,ctrl,worker,proc):
        start = time.monotonic()
        if mode == 'credit':
            app.sendall(b'x')
            original(data,worker,0,b'x')
        # Stop driving sockets before the worker exits. Without independent
        # deadlines, the last event would extend the session to about 27 s.
        for i in range(7):
            if mode == 'gap':
                app.sendall(b'y')
                original(data,worker,i,b'y')
                ctrl.send(report(PEER,1,worker,i+1))
            elif mode == 'credit':
                data.send(rtp(i,b'z'))
                assert app.recv(1) == b'z'
            else:
                ctrl.send(report(PEER,0,worker,0))
            if i < 6:
                time.sleep(2)
        status = proc.wait(timeout=8)
        elapsed = time.monotonic()-start
        assert status == 1 and 14 < elapsed < 20, (mode,status,elapsed)

if __name__ == '__main__':
    if not __debug__ or os.geteuid()==0:
        raise SystemExit('use assertions and an ordinary account')
    if len(sys.argv)!=2 and not (len(sys.argv)==3 and sys.argv[2]=='--deadline'):
        raise SystemExit('usage: rist_test.py BIN [--deadline]')
    spawn = runpy.run_path(str(Path(__file__).with_name('net_test.py')))['spawn']
    interop(spawn)
    pacing(spawn)
    if '--deadline' in sys.argv:
        with ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(timeout_case,spawn,mode) for mode in ('idle','gap','credit')]
            for job in jobs:
                job.result(timeout=25)
        print('rist progress cutoffs with heartbeats and with opposite-direction traffic passed')
