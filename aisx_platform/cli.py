import argparse,json,os,tempfile
from pathlib import Path
import yaml
from .model import Workload
from .compiler import compile_workload
def load(path):
    f=Path(path)
    if f.stat().st_size>32000: raise ValueError("workload spec exceeds 32 KB")
    return Workload.model_validate_json(f.read_text())
def render(w):
    t,a,r=compile_workload(w)
    return {"tenant.yaml":yaml.safe_dump_all(t,sort_keys=False),"gitops.yaml":yaml.safe_dump_all(a,sort_keys=False),"values.yaml":yaml.safe_dump({"objects":r},sort_keys=False)}
def write(w,root):
    dest=Path(root)/w.namespace;dest.mkdir(parents=True,exist_ok=True)
    for name,body in render(w).items():
        fd,tmp=tempfile.mkstemp(dir=dest)
        try:
            with os.fdopen(fd,"w") as f:f.write(body)
            os.replace(tmp,dest/name)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return dest
def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ["compile","check","plan"]:
        s=sub.add_parser(cmd);s.add_argument("spec")
        if cmd!="plan":s.add_argument("--output",default="gitops/generated")
    a=p.parse_args();w=load(a.spec)
    if a.cmd=="compile": print(write(w,a.output))
    elif a.cmd=="plan": print(json.dumps({"namespace":w.namespace,"release":w.release,"strategy":w.strategy,"max_replicas":w.max_replicas,"conservative_peak_pods":w.peak,"gpu_peak":w.peak*w.gpu,"secret_mount":bool(w.secret_arn)},indent=2))
    else:
        for name,body in render(w).items():
            file=Path(a.output)/w.namespace/name
            if not file.exists() or file.read_text()!=body: raise SystemExit(f"generated drift: {file}")
        print("generated manifests match")
if __name__=="__main__":main()
