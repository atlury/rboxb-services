// Test-only Linux ABI doubles. The harness runs each worker in a new process.
// No real ALSA, Homa or wall-clock adjustment calls are issued.
#define _GNU_SOURCE
#ifdef NDEBUG
#error "Worker fixtures require active assertions"
#endif
#include <assert.h>
#include <stdarg.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdint.h>
#include <stddef.h>
#include <signal.h>
#include <sys/timex.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <sys/uio.h>
#include <sys/mman.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

// Check the literal constants and layouts used by the workers and test driver
// against the headers of the Linux host that will run them.
_Static_assert(O_NOCTTY==256 && O_PATH==2097152 && (O_TMPFILE&~O_DIRECTORY)==4194304 &&
               AT_SYMLINK_FOLLOW==1024 && F_SETFD==2 && F_GETFL==3 && FD_CLOEXEC==1 &&
               F_SETFL==4 && O_NONBLOCK==2048 && O_CREAT==64 && O_TRUNC==512 && O_CLOEXEC==524288 &&
               F_DUPFD_CLOEXEC==1030 && F_SETPIPE_SZ==1031, "Linux file flags");
_Static_assert(AF_UNIX==1 && AF_INET==2 && AF_INET6==10 && SOCK_STREAM==1 && SOCK_DGRAM==2 &&
               SOCK_SEQPACKET==5 && SOL_SOCKET==1 && SO_TYPE==3 && SO_PROTOCOL==38 && SO_DOMAIN==39 &&
               MSG_TRUNC==32 && MSG_DONTWAIT==64 && MSG_NOSIGNAL==16384, "Linux socket constants");
_Static_assert(SO_SNDBUF==7 && SIGPIPE==13 && WNOHANG==1 && SHUT_WR==1, "Linux worker shutdown ABI");
_Static_assert(sizeof(struct seccomp_data)==64 && offsetof(struct seccomp_data,nr)==0 &&
               offsetof(struct seccomp_data,arch)==4 && offsetof(struct seccomp_data,args)==16,
               "Linux seccomp data layout");
_Static_assert(sizeof(struct sockaddr_in6)==28 && offsetof(struct sockaddr_in6,sin6_addr)==8 &&
               sizeof(struct sockaddr_un)==110, "Linux IPv6 and local socket layouts");
_Static_assert(sizeof(socklen_t)==4 && sizeof(struct sockaddr_storage)==128 &&
               offsetof(struct sockaddr_un,sun_path)==2 && sizeof(struct sockaddr_in)==16 &&
               offsetof(struct sockaddr_in,sin_addr)==4, "Linux socket layouts");
_Static_assert(POLLIN==1 && POLLOUT==4 && POLLERR==8 && POLLHUP==16 && POLLNVAL==32 &&
               sizeof(nfds_t)==8 && sizeof(struct pollfd)==8 && offsetof(struct pollfd,revents)==6 &&
               sizeof(struct timespec)==16, "Linux LP64 poll and time ABI");
_Static_assert(ESTRPIPE==86 && ECONNREFUSED==111, "Linux worker error numbers");
_Static_assert(PR_SET_PDEATHSIG==1 && PR_SET_DUMPABLE==4 && PR_SET_SECCOMP==22 &&
               PR_SET_NO_NEW_PRIVS==38 && PR_GET_NO_NEW_PRIVS==39 && PR_GET_DUMPABLE==3 &&
               PR_GET_SECCOMP==21 && PR_SET_NAME==15 && SIGKILL==9 &&
               SECCOMP_MODE_FILTER==2 && sizeof(struct sock_filter)==8 &&
               offsetof(struct sock_filter,k)==4 && sizeof(struct sock_fprog)==16 &&
               offsetof(struct sock_fprog,filter)==8, "Linux LP64 process controls");
_Static_assert(SECCOMP_RET_KILL_PROCESS==0x80000000U && SECCOMP_RET_ALLOW==0x7fff0000U &&
               BPF_ABS==0x20 && BPF_JMP==0x05 && BPF_JEQ==0x10 && BPF_RET==0x06 &&
               BPF_K==0, "Linux seccomp filter constants");

_Static_assert(sizeof(struct msghdr)==56 && offsetof(struct msghdr,msg_iov)==16 &&
               offsetof(struct msghdr,msg_namelen)==8 && offsetof(struct msghdr,msg_iovlen)==24 &&
               offsetof(struct msghdr,msg_control)==32 && offsetof(struct msghdr,msg_controllen)==40 &&
               CMSG_SPACE(sizeof(int))==24 && offsetof(struct msghdr,msg_flags)==48 && sizeof(struct iovec)==16 &&
               offsetof(struct iovec,iov_len)==8, "Linux LP64 message layout");
_Static_assert(PROT_READ==1 && PROT_WRITE==2 && MAP_SHARED==1 && MAP_PRIVATE==2 &&
               MAP_ANONYMOUS==32, "Linux memory mapping flags");
_Static_assert(CLOCK_REALTIME==0 && CLOCK_MONOTONIC==1 && CLOCK_BOOTTIME==7 && sizeof(struct timeval)==16 &&
               offsetof(struct timeval,tv_usec)==8, "Linux LP64 clock ABI");
_Static_assert(S_IFMT==0170000 && S_IFCHR==0020000 && S_IFREG==0100000 &&
               S_IFDIR==0040000 && S_IFSOCK==0140000, "Linux file types");
// glibc implements makedev with a function rather than a constant expression.
__attribute__((constructor)) static void check_seat_devices(void) {
    assert(makedev(226,0)==226*256);
    for (unsigned i=64;i<80;i++) assert(makedev(13,i)==13*256+i);
}

#define real(fn) ((__typeof__(fn)*)dlsym(RTLD_NEXT,#fn))
static int test(const char *s) { const char *mode=getenv("FIXTURE");return mode && !strcmp(mode,s); }
static int packet(void) { return test("ipc") || test("seat") || test("audio"); }
static void mark(char c) { assert(write(2,&c,1)==1); }
static int again(int e) { errno=e;return -1; }
static int polls,reads,writes,changed,late;
static int boot_reads,half,linger,credited;
static int dropped,late_report,refusal,quic_end,delay_send;
int shutdown(int fd,int how) {
    if (test("quic-end") && fd==3 && how==SHUT_WR) quic_end=1;
    return real(shutdown)(fd,how);
}
static struct timespec drained;
// First local input at 14.950 s, first retry at 15.050 s. Ordinary
// monotonic time resumes on retry so shutdown timers still run.
static int idle_phase;
static int incoming_quic(void) { return test("quic-rx") || test("quic-ack"); }
static int near_idle(void) { return incoming_quic() || test("homa") || test("rist") || test("iwarp") || test("quic"); }
static struct timespec retry_time;
static int wait_write[6];
// Only simulate the device and test target ownership. The handoff and all
// subsequent launches use the actual kernel operations.
static int card=-1;
static int fixture_path(int dir,const char *name,int flags,va_list args) {
    if (test("handoff")) {
        if (!strcmp(name,"/dev/dri/card0")) return card=real(openat)(dir,"/dev/null",flags);
        if (!strncmp(name,"/dev/input/event",16)) return again(ENOENT);
    }
    mode_t mode=(flags&O_CREAT)||(flags&O_TMPFILE)==O_TMPFILE ? va_arg(args,mode_t) : 0;
    return real(openat)(dir,name,flags,mode);
}
int openat(int dir,const char *name,int flags,...) {
    va_list args;
    va_start(args,flags);
    int fd=fixture_path(dir,name,flags,args);
    va_end(args);
    return fd;
}
int open(const char *name,int flags,...) {
    va_list args;
    va_start(args,flags);
    int fd=fixture_path(AT_FDCWD,name,flags,args);
    va_end(args);
    return fd;
}
// A one-byte source grows between two observations. The second fstat must
// be the post-copy check, after the single approved byte has been consumed.
int fstat(int fd,struct stat *st) {
    static int snapshots;
    int rc=real(fstat)(fd,st);
    if (!rc && test("handoff")) {
        if (fd==3) st->st_uid=0;
        if (fd==card) st->st_rdev=makedev(226,0);
    }
    if (!rc && test("grow") && fd>=4 && S_ISREG(st->st_mode) && st->st_size==1 && snapshots++) {
        mark(lseek(fd,0,SEEK_CUR)==1?'C':'B');
        st->st_size=67108865;
    }
    return rc;
}
// Some glibc headers mark poll's array write-only. The fixture also
// inspects the requested events, so give its definition an independent
// declaration while keeping the interposed ELF symbol and exact ABI.
int fixture_poll(struct pollfd *,nfds_t,int) __asm__("poll");
int fixture_poll(struct pollfd *f,nfds_t n,int ms) {
    // A pending asynchronous UDP error wakes poll even without data.
    if (n==3 && f[2].fd==5 && (test("early-refusal") ||
        (test("late-refusal") && refusal==1))) {
        f[0].revents=f[1].revents=0;
        f[2].revents=POLLERR;
        return 1;
    }
    if (packet() && polls++<2) return again(polls==1?EINTR:EAGAIN);
    for (size_t i=0;i<n;i++) if ((f[i].events&POLLOUT) && f[i].fd>=3 && f[i].fd<=5) {
        int fd=f[i].fd;
        if (wait_write[fd]==1) wait_write[fd]=2;
        if (fd==3 && changed==1) {
            assert(real(poll)(f,n,0)==0);
            mark('B');changed++;
        }
    }
    if (test("quic-end") && quic_end==3 && n==3 && (f[1].events&POLLOUT)) {
        assert(ms>0 && ms<=1400);mark('B');quic_end=4;
    }
    if (test("queue-time") && delay_send==2) {
        // A 500 ms wait for local writability must leave a future probe.
        assert(n==3 && f[1].fd==4 && (f[1].events&POLLIN) && ms>0);
        delay_send=3;mark('P');
    }
    int rc=real(poll)(f,n,ms);
    if (rc>0 && n==3 && test("half")) {
        if (!half && (f[0].events&POLLIN)) half=1;
        else if (half==2) { half=3;mark('D'); }
    }
    if (test("linger") && linger==1 && n==3 && (f[2].revents&POLLOUT)) {
        assert(!real(clock_gettime)(CLOCK_MONOTONIC,&drained));
        linger=2;mark('D');
    }
    if (rc>0 && idle_phase==2) {
        int i=test("quic-rx")?0:1;
        assert(n==3 && f[i].fd==3+i && (f[i].events&POLLOUT));
        assert(real(clock_gettime)(CLOCK_MONOTONIC,&retry_time)==0);
        idle_phase=3;mark('J');
    }
    if (rc>0 && n==3 && f[0].fd==3 && (f[0].revents&POLLIN) && near_idle() && !incoming_quic() && !idle_phase)
        idle_phase=1;
    if (rc>0 && !late && ((test("late-seat") && n==1 && (f[0].revents&POLLIN)) ||
                          (test("late-iwarp") && n==3 && (f[1].revents&POLLIN)))) {
        late=6;mark('L');
    }
    return rc;
}
ssize_t recv(int fd,void *p,size_t n,int flags) {
    if (packet() && fd==3 && !reads++) {
        assert(prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0)==1 && !prctl(PR_GET_DUMPABLE));
        assert(prctl(PR_GET_SECCOMP)==SECCOMP_MODE_FILTER);
        if (test("ipc")) assert(fcntl(3,F_GETFD)==FD_CLOEXEC && fcntl(15,F_GETFD)<0 && errno==EBADF);
        mark('I');return again(EINTR);
    }
    // The peer can close before the other recv in this same iteration.
    // Force the reverse EOF through the next poll, across the old deadline.
    if (test("half") && half==2) return again(EAGAIN);
    if (fd==3 && near_idle() && !idle_phase) return again(EAGAIN);
    if (fd==5 && test("early-refusal")) { mark('E');return again(ECONNREFUSED); }
    if (fd==5 && test("late-refusal") && refusal==1) {
        refusal=2;mark('R');return again(ECONNREFUSED);
    }
    ssize_t rc=real(recv)(fd,p,n,flags);
    if (test("late-refusal") && fd==5 && rc==52 && ((unsigned char *)p)[51]==1) credited=1;
    if (test("closed-time") && fd==4 && rc>0 && (size_t)rc==n) {
        assert(!real(shutdown)(4,SHUT_RDWR));mark('C');
    }
    // Only the three-byte stream data packet exceeds 34 bytes with a
    // short header. Advance after receiving it, before accepting its bytes.
    if (incoming_quic() && !idle_phase && fd==4 && rc>34 && !(((unsigned char *)p)[0]&128))
        idle_phase=1;
    if (test("half") && !rc && half==1) { half=2;mark('H'); }
    if (test("linger") && fd==5 && rc==52 && ((unsigned char *)p)[51]==1) credited=1;
    if (test("revoke") && fd==4 && rc>0 && (size_t)rc==n) {
        // Simulate controller EOF during the final network read.
        assert(shutdown(3,SHUT_RD)==0);mark('X');
    }
    return rc;
}
ssize_t send(int fd,const void *p,size_t n,int flags) {
    if (fd==3 && (packet() || test("time"))) {
        if (++writes==1) return again(EINTR);
        if (writes==2) { wait_write[fd]=1;return again(EAGAIN); }
        if (writes==3) {
            assert(wait_write[fd]==2);
            if (test("time")) { assert(changed==2 && n==24);n=5; }
            mark('W');
        }
        if (writes==4 && test("time")) { assert(n==19);mark('S'); }
    }
    if (test("linger") && fd==5 && n==52 && ((const unsigned char *)p)[51]==1 && !linger) {
        // Hold our FIN credit until the opposite FIN has itself been acknowledged.
        if (credited) { linger=1;mark('B'); }
        return again(EAGAIN);
    }
    if (fd==5 && n==52 && ((const unsigned char *)p)[51]==1) {
        if (test("lose-report") && !dropped++) { mark('D');return (ssize_t)n; }
        // Both FINs have been credited. Force the two Linux reporting
        // paths, independent of when loopback delivers ICMP.
        if (test("late-refusal") && credited && ++late_report==2) {
            refusal=1;mark('S');return again(ECONNREFUSED);
        }
    }
    if (test("quic-end") && fd==4 && quic_end) {
        if (quic_end==1) { mark('D');quic_end=2;return (ssize_t)n; }
        if (quic_end==2) { quic_end=3;return again(EAGAIN); }
        if (quic_end==4) { mark('R');quic_end=5;return again(ECONNREFUSED); }
    }
    if (test("queue-time") && fd==4 && n>900 && !(((const unsigned char *)p)[0]&128)) {
        if (!delay_send) { delay_send=1;mark('Q');return again(EAGAIN); }
        assert(delay_send!=2);
        if (delay_send==1) delay_send=2;
    }
    if (test("quic-rx") && fd==3 && idle_phase==1) {
        assert(n==3);idle_phase=2;
        return real(send)(fd,p,1,flags);
    }
    if (fd==4 && idle_phase==1) {
        idle_phase=2;
        if (test("iwarp") || test("quic") || test("quic-ack")) return again(EAGAIN);
    }
    if ((fd==4 || fd==5) && (test("rist") || test("quic"))) {
        static unsigned char first[2][1200];
        static size_t len[2];
        int i=fd-4;
        if (!wait_write[fd]) {
            assert(n<=1200);
            memcpy(first[i],p,n);len[i]=n;
            wait_write[fd]=1;return again(EAGAIN);
        }
        if (wait_write[fd]!=3) {
            assert(wait_write[fd]==2);
            if (!i) assert(n==len[i] && !memcmp(p,first[i],n));
            mark(i?'R':'D');wait_write[fd]=3;
        }
    }
    return real(send)(fd,p,n,flags);
}
int clock_gettime(clockid_t c,struct timespec *ts) {
    int r=real(clock_gettime)(c,ts);
    if ((test("time") || test("closed-time") || test("revoke") || test("suspend") || test("slew")) && c==CLOCK_REALTIME) ts->tv_sec-=20;
    if (c==CLOCK_BOOTTIME && (test("suspend") || test("slew"))) {
        // Step has start and finish. Slew also samples local offset on three rounds.
        if (++boot_reads==(test("suspend")?3:10)) { ts->tv_sec+=5;mark('B'); }
    }
    if (c==CLOCK_MONOTONIC && test("half")) {
        ts->tv_sec=1000+(half==3?15:half?14:0);
        ts->tv_nsec=half==3?50000000:half?950000000:0;
    }
    if (c==CLOCK_MONOTONIC && test("linger")) {
        int64_t ns=linger==2?14850000000LL+(ts->tv_sec-drained.tv_sec)*1000000000LL+ts->tv_nsec-drained.tv_nsec:0;
        ts->tv_sec=1000+ns/1000000000;ts->tv_nsec=ns%1000000000;
    }
    if (c==CLOCK_MONOTONIC && near_idle()) {
        int64_t ns=idle_phase==0?0:14950000000LL;
        if (idle_phase==3) ns+=100000000LL+(ts->tv_sec-retry_time.tv_sec)*1000000000LL+ts->tv_nsec-retry_time.tv_nsec;
        ts->tv_sec=1000+ns/1000000000;ts->tv_nsec=ns%1000000000;
    }
    if (c==CLOCK_MONOTONIC && delay_send) {
        ts->tv_nsec+=500000000;
        if (ts->tv_nsec>=1000000000) { ts->tv_nsec-=1000000000;ts->tv_sec++; }
    }
    if (c==CLOCK_MONOTONIC) ts->tv_sec+=late;
    if (test("nsec") && c==CLOCK_MONOTONIC) ts->tv_nsec=1000000000;
    return r;
}
_Static_assert(sizeof(struct timex)==208 && offsetof(struct timex,time)==72 &&
               (ADJ_SETOFFSET|ADJ_NANO)==0x2100, "Linux LP64 clock ABI");
int clock_adjtime(clockid_t c,struct timex *ts) {
    if (test("revoke") || test("suspend")) { mark('T');return again(ECANCELED); }
    assert((test("time") || test("closed-time")) && !changed && c==CLOCK_REALTIME);
    assert(ts->modes==(ADJ_SETOFFSET|ADJ_NANO) && ts->time.tv_sec>=17 && ts->time.tv_sec<=20);
    assert(ts->time.tv_usec>=0 && ts->time.tv_usec<1000000000);
    if (test("closed-time")) { mark('A');return 0; }
    changed=1;return 0;
}

int adjtime(const struct timeval *d,struct timeval *old) {
    (void)d;(void)old;mark('T');return again(ECANCELED);
}

// Script a partial PCM write, XRUN, suspended wait, prepare and restart.
static int pcm,state,prepared,started;
int snd_pcm_open(void **p,const char *name,int dir,int flags) {
    assert(name && !dir && flags==1);*p=&pcm;state=2;return 0;
}
int snd_pcm_set_params(void *p,int fmt,int mode,unsigned channels,unsigned rate,int soft,unsigned us) {
    assert(p==&pcm && fmt==2 && mode==3 && channels==2 && rate==48000 && !soft && us==60000);
    return 0;
}
long snd_pcm_writei(void *p,const void *data,unsigned long frames) {
    assert(p==&pcm && data);
    if (test("auto-xrun")) {
        if (!pcm++) { assert(frames==4800);state=3;return frames; }
        if (state==4) return -EPIPE;
        assert(frames==240 && prepared==1 && !started);return frames;
    }
    if (test("late-pcm")) { late=1;mark('L');return frames; }
    switch (pcm++) {
    case 0: return frames;
    case 1: assert(frames==240);return 10;
    case 2: assert(frames==230);return -EPIPE;
    case 3: assert(prepared==1);return -EAGAIN;
    case 4: assert(prepared==2 && frames==230);return -ESTRPIPE;
    default: assert(prepared==3 && frames==230);return frames;
    }
}
int snd_pcm_wait(void *p,int ms) { assert(p==&pcm && ms==10);return -ESTRPIPE; }
int snd_pcm_state(void *p) {
    assert(p==&pcm);
    if (test("auto-xrun") && state==3 && !started) { state=4;mark('X'); }
    return state;
}
int snd_pcm_prepare(void *p) { assert(p==&pcm);prepared++;state=2;return 0; }
int snd_pcm_start(void *p) { assert(p==&pcm && state==2);started++;state=3;return 0; }
int snd_pcm_delay(void *p,long *n) {
    if (test("auto-xrun")) {
        if (state==4) return -EPIPE;
        assert(state==3 && started==1 && prepared==1);
        *n=60;mark('R');return 0;
    }
    assert(p==&pcm && n && state==3 && started==2 && prepared==3);
    mark('A');return -ESTRPIPE;
}
int snd_pcm_drop(void *p) { assert(p==&pcm);return -ESTRPIPE; }
int snd_pcm_close(void *p) { assert(p==&pcm);return 0; }

// Carry the small test RPCs in ordinary loopback UDP packets. Each direction
// must consume one queued completion before the first request can be sent.
struct pool { unsigned char *base;size_t size; };
struct tx { uint64_t id,cookie,*out; };
struct rx { uint64_t id,cookie;uint32_t count,reserved,offset[16]; };
struct record { uint64_t id,cookie;unsigned char data[128]; };
static struct pool pool;
static int ready,returned,reply;
int getsockopt(int fd,int level,int key,void *val,socklen_t *len) {
    int rc=real(getsockopt)(fd,level,key,val,len);
    if (!rc && test("homa") && fd==4 && level==SOL_SOCKET && key==SO_PROTOCOL) *(int*)val=146;
    return rc;
}
int setsockopt(int fd,int level,int key,const void *val,socklen_t len) {
    if (level!=146) return real(setsockopt)(fd,level,key,val,len);
    assert(test("homa") && fd==4 && key==10 && len==sizeof(pool));
    memcpy(&pool,val,len);assert(pool.base && pool.size>=65536);
    mark('H');return 0;
}
ssize_t sendmsg(int fd,const struct msghdr *m,int flags) {
    if (fd==3 && test("homa")) {
        assert(m->msg_iovlen==1 && !m->msg_name && !m->msg_control && (flags&MSG_DONTWAIT));
        return send(fd,m->msg_iov[0].iov_base,m->msg_iov[0].iov_len,flags);
    }
    assert(test("homa") && fd==4 && m->msg_iovlen==1 && flags&MSG_DONTWAIT);
    if (!ready) { assert(idle_phase==1);idle_phase=2;mark('E');return again(EAGAIN); }
    // Returning the unrelated RPC's pages can cause an immediate retry
    // before poll. Keep the socket busy until POLLOUT advances the clock.
    if (idle_phase==2) return again(EAGAIN);
    const struct tx *a=m->msg_control;
    if (a->id && !reply++) { mark('F');return again(EAGAIN); }
    size_t n=m->msg_iov[0].iov_len;
    assert(n>=8 && n<=128);
    struct record r={0};
    if (a->id) { r.id=a->id-1;r.cookie=r.id/2; }
    else { *a->out=a->cookie*2;r.id=*a->out+1; }
    memcpy(r.data,m->msg_iov[0].iov_base,n);
    assert(sendto(fd,&r,16+n,flags,m->msg_name,m->msg_namelen)==(ssize_t)(16+n));
    return n;
}
ssize_t recvmsg(int fd,struct msghdr *m,int flags) {
    if (fd==3 && test("homa")) {
        assert(m->msg_iovlen==1 && !m->msg_name && !m->msg_control && (flags&MSG_DONTWAIT));
        return recv(fd,m->msg_iov[0].iov_base,m->msg_iov[0].iov_len,flags);
    }
    assert(test("homa") && fd==4 && flags&MSG_DONTWAIT);
    struct rx *a=m->msg_control;
    assert(m->msg_controllen==sizeof(*a) && a->count==(unsigned)returned && !a->id && !a->cookie);
    if (returned==2) assert(a->offset[0]==0 && a->offset[1]==65536);
    if (returned==1) assert(a->offset[0]==32);
    // Interruption before entry leaves ownership unchanged. A retry after
    // the kernel has accepted the pages must observe the cleared count.
    static int interrupted;
    if (returned==2 && !interrupted++) return again(EINTR);
    int released=returned;
    returned=0;
    a->count=0;
    if (released==2) return again(EINTR);
    // Accept the returned page list even on EAGAIN. Neither peer should
    // receive a new request before its own simulated writable event.
    if (ready && idle_phase==2) return again(EAGAIN);
    struct record r;
    ssize_t n=recvfrom(fd,&r,sizeof(r),flags,m->msg_name,&m->msg_namelen);
    if (n<0) return n;
    if (!ready) {
        // An unrelated two-page RPC precedes the regular exchanges.
        assert(n==1);ready=1;
        ((struct sockaddr_in*)m->msg_name)->sin_port=htons(30000);
        a->id=7;a->count=2;a->offset[0]=0;a->offset[1]=65536;returned=2;
        return 65537;
    }
    assert(n>=24);
    memcpy(pool.base+32,r.data,n-16);
    a->id=r.id;a->cookie=r.cookie;a->count=1;a->offset[0]=32;returned=1;
    return n-16;
}
