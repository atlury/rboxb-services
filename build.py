"""Build the service in a private package directory and publish only a complete binary."""
from pathlib import Path
import argparse, shutil, subprocess, tempfile

PCM='"snd_pcm_open","snd_pcm_set_params","snd_pcm_wait","snd_pcm_writei","snd_pcm_state","snd_pcm_start","snd_pcm_prepare","snd_pcm_delay","snd_pcm_drop","snd_pcm_close"'

def package(p,name,arm=False):
    if name=="rbd-audio":
        namespace="rb"
        symbols=PCM+',"recv","send","clock_gettime","geteuid"'
        caps='.Env,.Stdio'
        shutil.copyfile(Path(__file__).parent/"src/pcm.blood",p/"pcm.blood")
    elif name=="rbd-seat":
        namespace="seat"
        symbols='"getuid","geteuid","prctl","close_range","dup3","fexecve"'
        caps='.Env,.Fs'
        (p/"flags.blood").write_text(f"namespace seat\nconst NOFOLLOW:i32={32768 if arm else 131072}\n")
    elif name=="rbd-services":
        namespace="actions"
        symbols='"recv","send","geteuid","fcntl"'
        caps='.Env,.Fs,.Stdio,.Process'
    else:
        raise ValueError(name)
    shutil.copyfile(Path(__file__).parent/("src/audio.blood" if namespace=="rb" else f"src/{namespace}.blood"),p/"main.blood")
    (p/"package.blood").write_text(f'Package {{ name:"{namespace}",entry:"{namespace}.main",caps:[{caps}],ffi:Ffi {{ symbols:[{symbols}] }} }}\n')
    result=subprocess.run(["blood","test"],cwd=p,timeout=120,text=True,stdout=subprocess.PIPE,check=True)
    if "failed=0 skipped=0 refused=0" not in result.stdout: raise RuntimeError(result.stdout)
    print(result.stdout.strip())

def linux(out,name="rbd-services"):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        p=Path(tmp)
        package(p,name)
        subprocess.run(["blood","build","--target","x86_64-unknown-linux-gnu","--release","--opt","z","-o",name],
                       cwd=p,timeout=180,check=True)
        (p/name).chmod(0o755)
        (p/name).replace(out/name)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    out=parser.parse_args().out.resolve()
    for name in ("rbd-services","rbd-seat"):linux(out,name)
