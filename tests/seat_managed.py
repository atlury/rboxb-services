"""Device-free tests for managed input. Pass the rbd-seat binary and the desktop source root."""
from pathlib import Path
import os
import select
import socket
import struct
import subprocess as sp
import sys
import tempfile


# Real input thread, private sockets and poll. Only device metadata and ioctls
# are synthesized. The fake event0 is an unprivileged FIFO in a temporary tree.
FIXTURE = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <linux/input.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int fake_stat(int fd,struct stat *s) {
    if (fstat(fd,s)) return -1;
    if (fd==9) s->st_uid=0;
    if (fd==10 || S_ISFIFO(s->st_mode)) {
        s->st_mode=S_IFCHR|0600;
        s->st_rdev=fd==10?makedev(226,0):makedev(13,64);
    }
    return 0;
}
static int fake_at(int fd,const char *name,struct stat *s,int flags) {
    assert(fd==9 && flags==AT_SYMLINK_NOFOLLOW);
    if (fstatat(fd,name,s,flags)) return -1;
    if (S_ISFIFO(s->st_mode)) { s->st_mode=S_IFCHR|0600; s->st_rdev=makedev(13,64); }
    return 0;
}
static int fake_control(int fd,unsigned long op,...) {
    assert((fcntl(fd,F_GETFL)&(O_NONBLOCK|O_ACCMODE))==O_NONBLOCK);
    assert(fcntl(fd,F_GETFD)&FD_CLOEXEC);
    va_list args;
    va_start(args,op);
    if (op==EVIOCREVOKE) {
        assert(va_arg(args,unsigned long)==0);
        assert(write(1,"r",1)==1);
        if (getenv("FAIL_REVOKE")) { va_end(args);errno=EIO;return -1; }
    } else {
        assert(op==EVIOCGBIT(0,sizeof(unsigned long)));
        *va_arg(args,unsigned long *)=1UL<<EV_KEY;
        assert(write(1,"a",1)==1);
    }
    va_end(args);
    return 0;
}
#define ioctl fake_control
#define fstat fake_stat
#define fstatat fake_at
#include "platform/input.c"
int main(int argc,char **argv) {
    assert(argc==3);
    int queue=fcntl(atoi(argv[1]),F_DUPFD_CLOEXEC,32);
    int control=fcntl(atoi(argv[2]),F_DUPFD_CLOEXEC,32);
    assert(queue>=32 && control>=32);
    assert(!close_range(3,31,0));
    assert(dup2(control,CONTROL)==CONTROL);
    close(control);
    assert(dup2(open(".",O_PATH|O_DIRECTORY),INPUT_DIR)==INPUT_DIR);
    assert(dup2(open("card",O_CREAT|O_RDWR,0600),SEAT_CARD)==SEAT_CARD);
    assert(!setenv("RBD_MANAGED_SEAT","1",1));
    assert(!seat_inherit() && managed && !active);
    for (int i=4;i<11;i++) if (i==4 || i==9 || i==10) assert(fcntl(i,F_GETFD)&FD_CLOEXEC);
    rbd_seat(queue,1,640,480);
    rbd_read_input(NULL);
}
'''


def pair():
    left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    left.settimeout(4)
    right.settimeout(4)
    return left, right


def command(app, control, op, wait=True):
    run = "import os,sys;os.dup2(int(sys.argv[1]),3,inheritable=True);os.set_inheritable(3,True);os.execv(sys.argv[2],sys.argv[2:])"
    p = sp.Popen([sys.executable, "-I", "-c", run, str(control.fileno()), app, op], pass_fds=(control.fileno(),))
    if not wait:
        return p
    assert p.wait(6) == 0, op


def check_session(app, harness, root, failure):
    with tempfile.TemporaryDirectory(dir=root) as work:
        tree = Path(work)
        output, sink = pair()
        controller, peer = pair()
        env = dict(os.environ)
        if failure == "revoke":
            env["FAIL_REVOKE"] = "1"
        args = [harness, str(sink.fileno()), str(peer.fileno())]
        with sp.Popen(args, cwd=tree, pass_fds=(sink.fileno(), peer.fileno()), env=env,
                      stdin=sp.PIPE, stdout=sp.PIPE) as proc:
            sink.close()
            peer.close()
            def expect(mark):
                assert select.select([proc.stdout], [], [], 4)[0] and os.read(proc.stdout.fileno(), 1) == mark
            try:
                command(app, controller, "activate")
                os.mkfifo(tree/"event0")
                with open(tree/"event0", "r+b", buffering=0) as keys:
                    expect(b"a")
                    keys.write(struct.pack("llHHi", 0, 0, 1, 42, 1) + struct.pack("llHHi", 0, 0, 1, 30, 1))
                    assert output.recv(96) == b"key A"
                    if failure:
                        if failure == "lost":
                            controller.close()
                        elif failure == "watch":
                            tree.rename(tree.with_name(tree.name + "-moved"))
                        elif failure == "revoke":
                            assert command(app, controller, "suspend", False).wait(6) == 1
                        else:
                            controller.send(failure)
                        expect(b"r")
                        assert output.recv(96) == b"cancel"
                        assert proc.wait(5) == 0
                        return
                    command(app, controller, "suspend")
                    expect(b"r")
                    assert output.recv(96) == b"cancel"
                    command(app, controller, "activate")
                    expect(b"a")
                    keys.write(struct.pack("llHHi", 0, 0, 1, 30, 1))
                    assert output.recv(96) == b"key a"
                    (tree/"event0").chmod(0)
                    expect(b"r")
                    assert output.recv(96) == b"cancel"
                    (tree/"event0").chmod(0o600)
                    expect(b"a")
                    (tree/"event0").unlink()
                    expect(b"r")
                    assert output.recv(96) == b"cancel"
                    os.mkfifo(tree/"event1")  # wrong minor
                    (tree/"event0").symlink_to("event1")
                    command(app, controller, "activate")
                    command(app, controller, "release")
                    assert output.recv(96) == b"cancel" and controller.recv(32) == b""
                    proc.stdin.write(b"tree\n")
                    proc.stdin.flush()
                    assert output.recv(96) == b"tree"
                    proc.stdin.close()
                    assert proc.wait(5) == 0 and proc.stdout.read() == b""
            finally:
                controller.close()
                output.close()
                if proc.poll() is None:
                    proc.kill()


def exercise(binary, desktop):
    app = Path(binary).resolve()
    assert os.geteuid() != 0
    for mode in ("physical", "managed", "activate", "suspend", "release"):
        assert sp.run([app, mode], close_fds=True, timeout=5).returncode == 1
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        a, b = socket.socketpair(socket.AF_UNIX, kind)
        with a, b:
            assert command(app, a, "activate", False).wait(5) == 1
    for extra in (False, True):
        a, b = pair()
        with a, b:
            proc = command(app, a, "activate", False)
            packet = b.recv(20)
            assert len(packet) == 9 and packet[:1] == b"A"
            b.send(packet+b"x" if extra else packet[:1] + bytes(v ^ 255 for v in packet[1:]))
            assert proc.wait(6) == 1
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp)/"seat"
        sp.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", desktop, "-x", "c", "-", "-o", harness],
               input=FIXTURE.encode(), check=True)
        for case in (None, "lost", "watch", "revoke", b"A12345678x", b"?", b"X12345678"):
            check_session(app, harness, tmp, case)
    print("Managed seat hotplug, switching, release, disconnect and malformed controls passed")


if __name__ == "__main__":
    exercise(*sys.argv[1:])
