"""Build the service in a private package directory and publish only a complete binary."""
from pathlib import Path
import argparse, shutil, subprocess, tempfile

def package(p,name):
    shutil.copyfile(Path(__file__).parent/"src/actions.blood",p/"main.blood")
    (p/"package.blood").write_text('Package { name:"actions",entry:"actions.main",caps:[.Env,.Fs,.Stdio,.Process],ffi:Ffi { symbols:["recv","send","geteuid","fcntl"] } }\n')
    result=subprocess.run(["blood","test"],cwd=p,timeout=120,text=True,stdout=subprocess.PIPE,check=True)
    if "failed=0 skipped=0 refused=0" not in result.stdout: raise RuntimeError(result.stdout)
    print(result.stdout.strip())

def linux(out):
    name="rbd-services"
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
    linux(parser.parse_args().out.resolve())
