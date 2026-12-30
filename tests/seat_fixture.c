#define _GNU_SOURCE
#ifdef NDEBUG
#error "Worker fixtures require active assertions"
#endif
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

_Static_assert(sizeof(struct input_event)==24 && O_NONBLOCK==2048 &&
               AT_SYMLINK_NOFOLLOW==256, "Linux LP64 seat ABI");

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
    int directory=open(".",O_PATH|O_DIRECTORY);
    assert(directory>=0 && dup2(directory,INPUT_DIR)==INPUT_DIR);
    close(directory);
    int card=open("card",O_CREAT|O_RDWR,0600);
    assert(card>=0 && dup2(card,SEAT_CARD)==SEAT_CARD);
    close(card);
    assert(!setenv("RBD_MANAGED_SEAT","1",1));
    assert(!seat_inherit() && managed && !active);
    for (int i=4;i<11;i++) if (i==4 || i==9 || i==10) assert(fcntl(i,F_GETFD)&FD_CLOEXEC);
    rbd_seat(queue,1,640,480);
    rbd_read_input(NULL);
}
