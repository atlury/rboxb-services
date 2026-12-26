"""Bounded loopback tests for the private stop-and-wait QUIC profile."""
import os, runpy, select, socket, sys, time
from pathlib import Path


def setup_loss(net):
    left, x = net['udp']()
    y, right = net['udp']()
    pins = net['pins'](net['provision']())
    with left, x, y, right, net['pair']('quic', (left, right), pins) as (a, b, workers):
        a.sendall(b'after loss')
        end = time.monotonic()+14
        initials = 0
        while True:
            ready, _, _ = select.select([x, y, b], [], [], max(0, end-time.monotonic()))
            assert ready and time.monotonic() < end, (initials, [p.poll() for p in workers])
            if b in ready:
                assert b.recv(10, socket.MSG_WAITALL) == b'after loss'
                assert initials >= 6
                break
            for src in ready:
                packet = src.recv(2048)
                if src is y and packet[0] & 0xf0 == 0xc0:
                    initials += 1
                    if 3 <= initials <= 5:
                        continue
                (y if src is x else x).send(packet)
    print('quic setup recovers after losing three consecutive server Initials')


def delivery(net):
    left, x = net['udp']()
    y, right = net['udp']()
    pins = net['pins'](net['provision']())
    with left, x, y, right, net['pair']('quic', (left, right), pins) as (a, b, workers):
        x.settimeout(3)
        y.settimeout(3)
        payload = bytes(range(256))*4
        a.sendall(payload)

        # Relay setup normally until the first large short-header packet.
        end = time.monotonic()+6
        while True:
            ready, _, _ = select.select([x,y], [], [], max(0, end-time.monotonic()))
            assert ready and time.monotonic()<end
            src = ready[0]
            data = src.recv(2048)
            (y if src is x else x).send(data)
            if src is x and not data[0]&128 and len(data)>900:
                break

        # Delay the first ACK until the retry, then lose the retry.
        # Only the original ACK can release the second write.
        assert b.recv(len(payload), socket.MSG_WAITALL)==payload
        reply = y.recv(2048)
        a.sendall(b'tail')
        assert len(x.recv(2048))>900
        x.send(reply)
        for _ in range(10):
            data = x.recv(2048)
            if len(data)<900:
                break
        else:
            raise AssertionError('no progress on delayed ACK')
        y.send(data)
        assert b.recv(4, socket.MSG_WAITALL)==b'tail'
        x.send(y.recv(2048))

        # Finish the server first. Lose the ACK of the client's FIN
        # and require a second reply during the server's bounded linger.
        b.shutdown(socket.SHUT_WR)
        x.send(y.recv(2048))
        assert a.recv(1)==b''
        y.send(x.recv(2048))
        a.shutdown(socket.SHUT_WR)
        y.send(x.recv(2048))
        assert b.recv(1)==b''
        y.recv(2048)
        y.send(x.recv(2048))
        x.send(y.recv(2048))
        assert [p.wait(5) for p in workers]==[0,0]
    print('quic delayed ACK, lost retry, byte order and final ACK recovery OK')


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=2 or os.geteuid()==0:
        raise SystemExit('run python3 -IBu tests/quic_test.py BIN as an ordinary user')
    net = runpy.run_path(str(Path(__file__).with_name('net_test.py')))
    setup_loss(net)
    delivery(net)
