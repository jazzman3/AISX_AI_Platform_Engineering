"""Compare a Helm render with canonical approved object set."""
import sys,yaml
from pathlib import Path
expected=yaml.safe_load(Path(sys.argv[1]).read_text())["objects"]
actual=[d for d in yaml.safe_load_all(Path(sys.argv[2]).read_text()) if d]
def bykey(ds):
    out={}
    for d in ds:
        key=(d["apiVersion"],d["kind"],d["metadata"].get("namespace"),d["metadata"]["name"])
        if key in out: raise SystemExit("duplicate render object")
        out[key]=d
    return out
if bykey(expected)!=bykey(actual): raise SystemExit("render does not match compiler")
print("Helm rendered objects match compiler")
