// Test-only Linux ABI doubles. The harness runs each worker in a new process.
// No real ALSA, Homa or wall-clock adjustment calls are issued.
#define _GNU_SOURCE
#include <assert.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define real(fn) ((__typeof__(fn)*)dlsym(RTLD_NEXT,#fn))
static int test(const char *s) { const char *mode=getenv("FIXTURE");return mode && !strcmp(mode,s); }
static int packet(void) { return test("ipc") || test("seat") || test("audio"); }
static void mark(char c) { assert(write(2,&c,1)==1); }
static int again(int e) { errno=e;return -1; }
static int polls,reads,writes,changed,late;
static int wait_write[6];
// A one-byte source grows between two observations. The second fstat must
// be the post-copy check, after the single approved byte has been consumed.
int fstat(int fd,struct stat *st) {
    static int snapshots;
    int rc=real(fstat)(fd,st);
    if (!rc && test("grow") && fd>=4 && S_ISREG(st->st_mode) && st->st_size==1 && snapshots++) {
        mark(lseek(fd,0,SEEK_CUR)==1?'C':'B');
        st->st_size=67108865;
    }
    return rc;
}
int poll(struct pollfd *f,nfds_t n,int ms) {
    if (packet() && polls++<2) return again(polls==1?EINTR:EAGAIN);
    for (size_t i=0;i<n;i++) if ((f[i].events&POLLOUT) && f[i].fd>=3 && f[i].fd<=5) {
        int fd=f[i].fd;
        if (wait_write[fd]==1) wait_write[fd]=2;
        if (fd==3 && changed==1) {
            assert(real(poll)(f,n,0)==0);
            mark('B');changed++;
        }
    }
    int rc=real(poll)(f,n,ms);
    if (rc>0 && !late && ((test("late-seat") && n==1 && (f[0].revents&POLLIN)) ||
                          (test("late-iwarp") && n==3 && (f[1].revents&POLLIN)))) {
        late=6;mark('L');
    }
    return rc;
}
ssize_t recv(int fd,void *p,size_t n,int flags) {
    if (packet() && fd==3 && !reads++) {
        assert(prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0)==1 && !prctl(PR_GET_DUMPABLE));
        if (test("ipc")) assert(fcntl(3,F_GETFD)==FD_CLOEXEC && fcntl(15,F_GETFD)<0 && errno==EBADF);
        mark('I');return again(EINTR);
    }
    ssize_t rc=real(recv)(fd,p,n,flags);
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
    if ((test("time") || test("revoke")) && c==CLOCK_REALTIME) ts->tv_sec-=20;
    if (c==CLOCK_MONOTONIC) ts->tv_sec+=late;
    if (test("nsec") && c==CLOCK_MONOTONIC) ts->tv_nsec=1000000000;
    return r;
}
int clock_settime(clockid_t c,const struct timespec *ts) {
    if (test("revoke")) { mark('T');return again(ECANCELED); }
    assert(test("time") && !changed && c==CLOCK_REALTIME && ts->tv_sec>0);
    changed=1;return 0;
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
int snd_pcm_state(void *p) { assert(p==&pcm);return state; }
int snd_pcm_prepare(void *p) { assert(p==&pcm);prepared++;state=2;return 0; }
int snd_pcm_start(void *p) { assert(p==&pcm && state==2);started++;state=3;return 0; }
int snd_pcm_delay(void *p,long *n) {
    assert(p==&pcm && n && state==3 && started==2 && prepared==3);
    mark('A');return -ESTRPIPE;
}
int snd_pcm_drop(void *p) { assert(p==&pcm);return -ESTRPIPE; }
int snd_pcm_close(void *p) { assert(p==&pcm);return 0; }

// Carry the small test RPCs in ordinary loopback UDP packets. Each direction
// must consume one queued completion before the first request can be sent.
struct pool { unsigned char *base;size_t size; };
struct tx { uint64_t id,cookie,*out; };
struct rx { uint64_t id,cookie;uint32_t count,reserved,offset; };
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
    assert(test("homa") && fd==4 && m->msg_iovlen==1 && flags&MSG_DONTWAIT);
    if (!ready) { mark('E');return again(EAGAIN); }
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
    assert(test("homa") && fd==4 && flags&MSG_DONTWAIT);
    struct rx *a=m->msg_control;
    assert(a->count==(unsigned)returned && (!returned || a->offset==32));returned=0;
    struct record r;
    ssize_t n=recvfrom(fd,&r,sizeof(r),flags,m->msg_name,&m->msg_namelen);
    if (n<0) return n;
    if (!ready) { assert(n==1);ready=1;return again(EAGAIN); }
    assert(n>=24);
    memcpy(pool.base+32,r.data,n-16);
    a->id=r.id;a->cookie=r.cookie;a->count=1;a->offset=32;returned=1;
    return n-16;
}
