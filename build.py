"""Build the service in a private package directory and publish only a complete binary."""
from pathlib import Path
import argparse, functools, hashlib, io, os, shutil, subprocess, tarfile, tempfile

NETWORK=("rbd-iwarp","rbd-rist","rbd-quic","rbd-homa","rbd-time")
PCM='"snd_pcm_open","snd_pcm_set_params","snd_pcm_wait","snd_pcm_writei","snd_pcm_state","snd_pcm_start","snd_pcm_prepare","snd_pcm_delay","snd_pcm_drop","snd_pcm_close"'

CLI=Path(__file__).resolve().parents[1]/"rboxb"

BLOOD_REV="e68d4a12fc598949a414bc51624950a70c409520"
SOURCE_SHA="ce63c951e8b4b7283fe6e7e5c725c215fe445d778f52c89b819dc0060bc20841"

# The seed and the development compiler may report the same version.
COMPILERS={
    "080d838acdbb85d363180e7bc3a126c56c540d308bcb4cef0b19f0864fb95478":
        "09a78e3a68ef18ddef78ef0b0d71ab15dc3c1dae920b45c03fd0413ad347466e",
    "ca8e8457beeb3189516e5a8c33eed8cc46b2beaecb7120795fc3794d3bcb182b":
        "3ca290956350c4e3a3328f45033f96d136a75f3510b8c6af28e9c9ec71ae593c",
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
            ["git","--no-replace-objects","-C",cli,"show","b1792859e9a660383ebff212717296084564f1d2:"+path],timeout=20))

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
        symbols=PCM+',"prctl","recv","send","clock_gettime","geteuid"'
        caps='.Env,.Stdio'
        shutil.copyfile(Path(__file__).parent/"src/pcm.blood",p/"pcm.blood")
    elif name=="rbd-seat":
        namespace="seat"
        symbols='"getuid","geteuid","prctl","close_range","dup3","fexecve","getentropy","recv","send"'
        caps='.Env,.Fs'
        (p/"flags.blood").write_text(f"namespace seat\nconst NOFOLLOW:i32={32768 if arm else 131072}\n")
    elif name=="rbd-services":
        namespace="actions"
        symbols='"recv","send","geteuid","fcntl"'
        caps='.Env,.Fs,.Stdio,.Process'
    else:
        raise ValueError(name)
    if name not in NETWORK:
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
                       cwd=p,timeout=180,check=True)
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
