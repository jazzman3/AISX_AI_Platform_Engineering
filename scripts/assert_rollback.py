"""Read-only blue-green rollback assertion for a target cluster, after an unhealthy Git update."""
import argparse,json,subprocess
def check(active,rollout,expected):
    selector=active["spec"]["selector"].get("rollouts-pod-template-hash")
    # Abort flag is controller status; verify active stable replica set too.
    return bool(expected and selector==expected and rollout.get("status",{}).get("abort") is True)
def main():
    p=argparse.ArgumentParser()
    for name in ["context","namespace","app","stable-hash"]:p.add_argument("--"+name,required=True)
    a=p.parse_args()
    def get(kind):
        return json.loads(subprocess.check_output(["kubectl","--context",a.context,"-n",a.namespace,"get",kind,a.app,"-o","json"],text=True,timeout=20))
    if not check(get("service"),get("rollout"),a.stable_hash):raise SystemExit("rollback not confirmed: review service selector and rollout status")
    print("active selector equals previous stable hash; abort status confirmed")
if __name__=="__main__":main()
