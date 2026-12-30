// The real seat worker fexecves this target. Run both session launch
// patterns with its inherited policy and without access to physical devices.
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

static void await(pid_t p,int expected) {
    int status;
    assert(waitpid(p,&status,0)==p && WIFEXITED(status) && WEXITSTATUS(status)==expected);
}
static void run(const char *seat,int kind) {
    pid_t p=fork();
    assert(p>=0);
    if (!p) {
        int fd=open("/proc/self/exe",O_RDONLY);
        assert(fd>=0 && dup2(fd,3)==3);
        if (kind) {
            int s[2];
            assert(!socketpair(AF_UNIX,kind,0,s) && dup2(s[0],8)==8);
            assert(write(s[1],"t",1)==1);
        } else assert(dup2(fd,8)==8);
        assert(!setenv("FIXTURE","handoff",1) && !setenv("LD_PRELOAD","./libasound.so.2",1));
        assert(!setenv("RBD_SERVICES","1",1) && !setenv("RBD_FILE_KEYS","1",1) &&
               !setenv("RBD_TIME_REPORT","8",1));
        execl(seat,"rbd-seat","physical",NULL);
        _exit(126);
    }
    await(p,kind==SOCK_STREAM?0:1);
}
int main(int argc,char **argv) {
    if (argc==4 && !strcmp(argv[1],"-r")) {
        assert(!strcmp(argv[2],"Outbox.zip") && !strcmp(argv[3],"Source"));
        assert(prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0)==1);
        assert(write(1,"provider",8)==8);
        return 0;
    }
    assert(argc==2);
    if (!strcmp(argv[1],"--panel")) {
        assert(prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0)==1);
        return 0;
    }
    if (!strcmp(argv[1],"--seat")) {
        assert(!getenv("FIXTURE") && !getenv("LD_PRELOAD"));
        assert(!strcmp(getenv("RBD_SERVICES"),"1") && !strcmp(getenv("RBD_FILE_KEYS"),"1"));
        assert(!strcmp(getenv("RBD_TIME_REPORT"),"8"));
        char report;
        assert(read(8,&report,1)==1 && report=='t');
        assert(!prctl(PR_SET_DUMPABLE,0) && !prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0));
        assert(!setpriority(PRIO_PROCESS,0,19));
        pid_t panel=fork();
        assert(panel>=0);
        if (!panel) {
            assert(!prctl(PR_SET_PDEATHSIG,SIGKILL));
            execl("/proc/self/exe","rbd-session","--panel",NULL);
            _exit(127);
        }
        await(panel,0);
        // The real service must be able to install a second filter and
        // run a descriptor-pinned provider under both filters.
        int pair[2];
        assert(!socketpair(AF_UNIX,SOCK_SEQPACKET,0,pair));
        pid_t worker=fork();
        assert(worker>=0);
        if (!worker) {
            close(pair[0]);
            assert(dup2(pair[1],3)==3);
            int provider=open("/proc/self/exe",O_RDONLY);
            assert(provider>=0);
            for (int i=4;i<=6;i++) assert(dup2(provider,i)==i);
            int service=open("./service",O_RDONLY|O_CLOEXEC);
            assert(service>=0);
            fexecve(service,(char *[]){"rbd-services","archives",NULL},environ);
            _exit(127);
        }
        close(pair[1]);
        char reply[64];
        assert(write(pair[0],"packzip",7)==7);
        assert(read(pair[0],reply,sizeof reply)==8 && !memcmp(reply,"provider",8));
        close(pair[0]);
        await(worker,0);
        return 0;
    }
    run(argv[1],0);
    run(argv[1],SOCK_SEQPACKET);
    run(argv[1],SOCK_STREAM);
    return 0;
}
