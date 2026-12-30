// The real seat worker fexecves this target. Run both session launch
// patterns with its inherited policy and without access to physical devices.
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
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
    assert(argc==2);
    if (!strcmp(argv[1],"--panel") || !strcmp(argv[1],"--provider")) {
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
        pid_t tool;
        char *args[]={"provider","--provider",NULL};
        assert(!posix_spawnp(&tool,"/proc/self/exe",NULL,NULL,args,environ));
        await(tool,0);
        return 0;
    }
    run(argv[1],0);
    run(argv[1],SOCK_SEQPACKET);
    run(argv[1],SOCK_STREAM);
    return 0;
}
