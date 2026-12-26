"""Run on Linux with a private home, no physical hardware and no root privileges."""
import os, socket, subprocess, sys, tempfile
from pathlib import Path
assert __debug__ and os.geteuid()!=0
base=Path(sys.argv[1]).resolve()

def worker(audio,packets,good,kind=socket.SOCK_SEQPACKET):
    a,b=socket.socketpair(type=kind)
    with a,b:
        a.settimeout(12)
        def attach():
            os.dup2(b.fileno(),3)
            os.set_inheritable(3,True)
        with subprocess.Popen([base/"rbd-audio","null"],pass_fds=(a.fileno(),b.fileno()),preexec_fn=attach,
                              env=audio,stdin=subprocess.DEVNULL,stderr=None) as p:
            b.close()
            try:
                for raw,expected in packets:
                    a.sendall(raw)
                    got=a.recv(8)
                    if expected is None:assert not got
                    else:assert got==expected.to_bytes(4,"little"),got
                a.close()
                assert p.wait(timeout=12)==(0 if good else 1)
            finally:
                if p.poll() is None:p.kill()

with tempfile.TemporaryDirectory() as tmp:
    config=Path(tmp)/"test.conf"
    config.write_text("pcm.null { type null }\n")
    env=dict(os.environ,ALSA_CONFIG_PATH=str(config))
    play=[(bytes(19200),0),(b"\x01",0),(b"\x02",4800),(b"\x03",0)]
    worker(env,play*2,True)
    for bad in [b"\x01",b"\x02",b"\x03",b"\x00",bytes(956),bytes(961),bytes(19204)]:
        worker(env,[(bad,None)],False)
    worker(env,[],False,socket.SOCK_STREAM)
    assert subprocess.run([base/"rbd-seat","physical"],timeout=12,close_fds=True).returncode==1
    print("Two ALSA null cycles, invalid sequencing and sizes, stream refusal and missing seat grant passed")
