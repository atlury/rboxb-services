"""Build the service in a private package directory and publish only a complete binary."""
from pathlib import Path
import argparse, functools, hashlib, io, os, shutil, subprocess, tarfile, tempfile

NETWORK=("rbd-iwarp","rbd-rist","rbd-quic","rbd-homa","rbd-time")
PCM='"snd_pcm_open","snd_pcm_set_params","snd_pcm_wait","snd_pcm_writei","snd_pcm_state","snd_pcm_start","snd_pcm_prepare","snd_pcm_delay","snd_pcm_drop","snd_pcm_close"'

CLI=Path(__file__).resolve().parents[1]/"rboxb"

BLOOD_REV="8abc57c9e886230a9b51d842e0117a946288b55a"
SOURCE_SHA="f7f1af91c356b5bbcb1ab5c679307bf83d4ede8bb2def73650f967621f725a96"

# The seed and the development compiler may report the same version.
COMPILERS={
    "dc3d87d4c299889f9618ca7358df2afedc4e2dfb3fe5d35881ff922387148b8b":
        "4cbe98cbcf8774e513855b7f5bb0bc193c5888ca51485f5e54039c16ff8231e9",
    "740c1fcccf076254f9855937ff9e5d4fd08d522d4f4e0f42c31ad60a23c52afa":
        "a98eca2d267c410a4ed5c37b3f4dc4f6174de70f6d6932fc3c363aab31720555",
}

@functools.lru_cache(None)
def check_compiler(exe):
    expected=COMPILERS.get(hashlib.sha256(exe.read_bytes()).hexdigest())
    if not expected:raise ValueError(f"expected Blood development compiler at {BLOOD_REV}")
    store=exe.parent/"std-store"
    rows=[]
    for f in store.rglob("*"):
        if f.is_symlink():raise ValueError("unexpected standard store link")
        if f.is_file():rows.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(exe.parent)}\n")
    if store.is_symlink() or hashlib.sha256("".join(sorted(rows)).encode()).hexdigest()!=expected:
        raise ValueError("unexpected Blood standard store")
    return store

def toolchain():
    path=shutil.which("blood")
    if not path:raise ValueError(f"Blood development compiler {BLOOD_REV} required")
    store=check_compiler(Path(path).resolve())
    os.environ.update(BLOOD_TOOLCHAIN="local", BLOOD_TOOLCHAIN_AUTO="0", BLOOD_CALLS="off", BLOOD_STD_STORE=str(store))
    for key in ("BLOOD_DB","BLOOD_STD_SNAPSHOT","BLOOD_PKG_CACHE"):os.environ.pop(key,None)
    return str(store.parent/"blood")

def identity_sources(p,cli):
    for name in ("signature","mlcommon","kem","identity"):
        path=f"linux/{name}.blood"
        (p/f"{name}.blood").write_bytes(subprocess.check_output(
            ["git","--no-replace-objects","-C",cli,"show","b2ad6c561f1c06a240896b4111ed1967b31d1ef9:"+path],timeout=20))

def quic_sources(p):
    blob=Path(os.environ["RBD_BLOOD_SOURCE"]).read_bytes()
    if hashlib.sha256(blob).hexdigest()!=SOURCE_SHA:
        raise ValueError("unexpected Blood source archive")
    with tarfile.open(fileobj=io.BytesIO(blob),mode="r:gz") as src:
        code=src.extractfile(f"blood-{BLOOD_REV}/std/crypto/aes.blood").read()
        if code.count(b"namespace std.crypto")!=1:raise ValueError("AES namespace")
        (p/"aes.blood").write_bytes(code.replace(b"namespace std.crypto",b"namespace rb"))
    for name in ("types","varint","packet"):
        shutil.copyfile(Path(__file__).parent/f"src/net/quic/{name}.blood",p/f"{name}.blood")

def package(p,name,arm=False,cli=CLI):
    compiler=toolchain()
    if name in NETWORK:
        namespace="rb"
        symbols='"prctl","geteuid","clock_gettime","poll","recv","send","shutdown","getentropy"'
        caps='.Env'
        modules=[name[4:]]
        extra=""
        if name=="rbd-time":extra=",Clock";symbols+=',"clock_settime","adjtime"'
        if name=="rbd-homa":
            symbols+=',"mmap","munmap","memcpy","memmove","sendmsg","recvmsg","setsockopt","close"'
            extra=",Homa"
        entry=(Path(__file__).parent/"src/net/wire.blood").read_text()
        providers="provide { Io,KeyOS }"
        if entry.count(providers)!=1:raise ValueError("review service wiring")
        (p/"wire.blood").write_text(entry.replace(providers,"provide { Io,KeyOS"+extra+" }"))
        if name in ("rbd-time","rbd-quic"):
            identity_sources(p,cli)
        if name=="rbd-quic":
            quic_sources(p)
            modules.extend(["protection","tls"])
        for module in modules:
            shutil.copyfile(Path(__file__).parent/f"src/net/{module}.blood",p/f"{module}.blood")
    elif name=="rbd-audio":
        namespace="rb"
        symbols=PCM+',"prctl","geteuid"'
        caps='.Env,.Stdio'
        shutil.copyfile(Path(__file__).parent/"src/pcm.blood",p/"pcm.blood")
    elif name=="rbd-seat":
        namespace="seat"
        symbols='"getuid","geteuid","prctl","close_range","dup3","fexecve","getentropy"'
        caps='.Env,.Fs'
        (p/"flags.blood").write_text(f"namespace seat\nconst NOFOLLOW:i32={32768 if arm else 131072}\n")
    elif name=="rbd-services":
        namespace="actions"
        symbols='"getuid","geteuid","prctl","close_range","fcntl"'
        caps='.Env,.Fs,.Stdio,.Process'
    else:
        raise ValueError(name)
    if name not in NETWORK:
        symbols+=',"clock_gettime","recv","send"'
        ipc=(Path(__file__).parent/"src/ipc.blood").read_text()
        (p/"ipc.blood").write_text(ipc.replace("namespace rb","namespace "+namespace))
        shutil.copyfile(Path(__file__).parent/("src/audio.blood" if namespace=="rb" else f"src/{namespace}.blood"),p/"main.blood")
    (p/"package.blood").write_text(f'Package {{ name:"{namespace}",entry:"{namespace}.main",caps:[{caps}],ffi:Ffi {{ symbols:[{symbols}] }} }}\n')
    result=subprocess.run([compiler,"test"],cwd=p,timeout=120,text=True,stdout=subprocess.PIPE,check=True)
    if "failed=0 skipped=0 refused=0" not in result.stdout: raise RuntimeError(result.stdout)
    print(result.stdout.strip())
    return compiler

def linux(out,name="rbd-services",cli=CLI):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        p=Path(tmp)
        compiler=package(p,name,cli=cli)
        subprocess.run([compiler,"build","--target","x86_64-unknown-linux-gnu","--release","--opt","z","-o",name],
                       cwd=p,timeout=420,check=True) # Also runs under single-job x86 emulation.
        (p/name).chmod(0o755)
        (p/name).replace(out/name)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("--network",action="store_true",help="build transports and the signed time worker")
    args=parser.parse_args()
    out=args.out.resolve()
    for name in NETWORK if args.network else ("rbd-services","rbd-seat"):
        linux(out,name)
