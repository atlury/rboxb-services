"""Build the service in a private package directory and publish only a complete binary."""
from pathlib import Path
import argparse, hashlib, io, os, shutil, subprocess, tarfile, tempfile

NETWORK=("rbd-iwarp","rbd-rist","rbd-quic","rbd-homa","rbd-time")
PCM='"snd_pcm_open","snd_pcm_set_params","snd_pcm_wait","snd_pcm_writei","snd_pcm_state","snd_pcm_start","snd_pcm_prepare","snd_pcm_delay","snd_pcm_drop","snd_pcm_close"'

CLI=Path(__file__).resolve().parents[1]/"rboxb"

def identity_sources(p,cli):
    for name in ("signature","mlcommon","kem","identity"):
        path=f"linux/{name}.blood"
        (p/f"{name}.blood").write_bytes(subprocess.check_output(
            ["git","--no-replace-objects","-C",cli,"show","b1792859e9a660383ebff212717296084564f1d2:"+path],timeout=20))

def quic_sources(p):
    rev="3118b9b4f3b4dc653c4e80c7a56d32129265ff2d"
    blob=Path(os.environ["RBD_BLOOD_SOURCE"]).read_bytes()
    if hashlib.sha256(blob).hexdigest()!="526ef35d9f42c56af92f65cf743e35917ba4d8dab344aa6dcf4efeffd35bfcd8":
        raise ValueError("unexpected Blood source archive")
    with tarfile.open(fileobj=io.BytesIO(blob),mode="r:gz") as src:
        for mod in ("std/crypto/aes","pkg/quic/types","pkg/quic/varint","pkg/quic/packet"):
            code=src.extractfile(f"blood-{rev}/{mod}.blood").read()
            dest=p/(Path(mod).name+".blood")
            original=b"namespace std.crypto" if mod.startswith("std/") else b"namespace quic"
            if code.count(original)!=1:raise ValueError(mod)
            dest.write_bytes(code.replace(original,b"namespace rb"))

def package(p,name,arm=False,cli=CLI):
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
    result=subprocess.run(["blood","test"],cwd=p,timeout=120,text=True,stdout=subprocess.PIPE,check=True)
    if "failed=0 skipped=0 refused=0" not in result.stdout: raise RuntimeError(result.stdout)
    print(result.stdout.strip())

def linux(out,name="rbd-services",cli=CLI):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        p=Path(tmp)
        package(p,name,cli=cli)
        subprocess.run(["blood","build","--target","x86_64-unknown-linux-gnu","--release","--opt","z","-o",name],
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
