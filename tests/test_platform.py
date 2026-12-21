import json,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
import yaml
from pydantic import ValidationError
from fastapi.testclient import TestClient
from aisx_platform.model import Workload
from aisx_platform.compiler import compile_workload
from aisx_platform.cli import render,write
from aisx_platform.service import app
ROOT=Path(__file__).resolve().parents[1]
def raw(name="evaliq"):return json.loads((ROOT/"examples"/(name+".json")).read_text())
def model(name="evaliq",**kw):return Workload.model_validate({**raw(name),**kw})
def resource(rows,kind,name=None):return next(x for x in rows if x["kind"]==kind and (not name or x["metadata"]["name"]==name))
class PlatformTests(unittest.TestCase):
    def test_namespace(self):self.assertEqual(model().namespace,"aisx-research-evaliq")
    def test_digest_required(self):
        with self.assertRaises(ValidationError):model(image="repo:latest")
    def test_invalid_namespace(self):
        with self.assertRaises(ValidationError):model(tenant="../prod")
    def test_group(self):
        with self.assertRaises(ValidationError):model(read_group="aisx:other:readers")
    def test_reject_extra(self):
        with self.assertRaises(ValidationError):model(privileged=True)
    def test_quota_surge(self):
        with self.assertRaises(ValidationError):model(quota_cpu_m=4000)
    def test_gpu_budget(self):
        with self.assertRaises(ValidationError):model(gpu=1)
    def test_replica_range(self):
        with self.assertRaises(ValidationError):model(min_replicas=8,max_replicas=4)
    def test_canary_minimum(self):
        with self.assertRaises(ValidationError):model(min_replicas=2)
    def test_requests_limits(self):
        with self.assertRaises(ValidationError):model(cpu_request_m=2000)
    def test_repo(self):
        with self.assertRaises(ValidationError):model(repo_url="http://evil.invalid/repo")
    def test_unapproved_secret(self):
        with self.assertRaises(ValidationError):model(secret_arn="arn:aws:secretsmanager:us-east-1:111111111111:secret:aisx/other/key-abcdef",secret_region="us-east-1")
    def test_namespace_restricted(self):
        t,_,_=compile_workload(model());self.assertEqual(resource(t,"Namespace")["metadata"]["labels"]["pod-security.kubernetes.io/enforce"],"restricted")
    def test_deny_network(self):
        t,_,_=compile_workload(model());n=resource(t,"NetworkPolicy","default-deny");self.assertEqual(n["spec"]["policyTypes"],["Ingress","Egress"]);self.assertNotIn("ingress",n["spec"])
    def test_reader_no_secret_or_mutate(self):
        t,_,_=compile_workload(model());rules=resource(t,"Role")["rules"]
        for r in rules:self.assertFalse(set(r["verbs"])-{"get","list","watch"});self.assertNotIn("secrets",r["resources"])
    def test_gpu_scheduling(self):
        _,_,r=compile_workload(model("inferenceiq"));p=resource(r,"Rollout")["spec"]["template"]["spec"];self.assertEqual(p["nodeSelector"]["aisx.io/pool"],"gpu");self.assertEqual(p["containers"][0]["resources"]["limits"]["nvidia.com/gpu"],"1");self.assertEqual(p["tolerations"][0]["effect"],"NoSchedule")
    def test_cpu_scheduling(self):
        _,_,r=compile_workload(model());p=resource(r,"Rollout")["spec"]["template"]["spec"];self.assertEqual(p["nodeSelector"]["aisx.io/pool"],"cpu");self.assertNotIn("tolerations",p)
    def test_pod_security(self):
        _,_,r=compile_workload(model());p=resource(r,"Rollout")["spec"]["template"]["spec"];c=p["containers"][0]["securityContext"];self.assertFalse(p["automountServiceAccountToken"]);self.assertTrue(p["securityContext"]["runAsNonRoot"]);self.assertFalse(c["allowPrivilegeEscalation"]);self.assertTrue(c["readOnlyRootFilesystem"]);self.assertEqual(c["capabilities"]["drop"],["ALL"])
    def test_hpa(self):
        _,_,r=compile_workload(model());h=resource(r,"HorizontalPodAutoscaler")["spec"];self.assertEqual(h["scaleTargetRef"]["kind"],"Rollout");self.assertEqual(h["maxReplicas"],8)
    def test_canary(self):
        _,_,r=compile_workload(model());s=resource(r,"Rollout")["spec"];self.assertTrue(s["progressDeadlineAbort"]);steps=s["strategy"]["canary"]["steps"];self.assertEqual([x["setWeight"] for x in steps if "setWeight" in x],[25,50,100]);self.assertEqual(sum("analysis" in x for x in steps),2)
    def test_bluegreen(self):
        _,_,r=compile_workload(model("inferenceiq"));b=resource(r,"Rollout")["spec"]["strategy"]["blueGreen"];self.assertIn("prePromotionAnalysis",b);self.assertIn("postPromotionAnalysis",b)
    def test_analysis_condition(self):
        _,_,r=compile_workload(model());m=resource(r,"AnalysisTemplate")["spec"]["metrics"][0];self.assertEqual(m["failureLimit"],0);self.assertEqual(m["successCondition"],"result == true")
    def test_secrets_mount(self):
        w=model(secret_arn="arn:aws:secretsmanager:us-east-1:111111111111:secret:aisx/aisx-research-evaliq/key-abcdef",secret_region="us-east-1")
        _,_,r=compile_workload(w);s=resource(r,"SecretProviderClass");self.assertEqual(s["spec"]["parameters"]["usePodIdentity"],"true");p=resource(r,"Rollout")["spec"]["template"]["spec"];self.assertTrue(p["volumes"][-1]["csi"]["readOnly"])
    def test_project_scoped(self):
        _,a,r=compile_workload(model());p=resource(a,"AppProject")["spec"];self.assertEqual(p["clusterResourceWhitelist"],[]);self.assertEqual(p["destinations"][0]["namespace"],model().namespace);self.assertNotIn("Secret",[i["kind"] for i in p["namespaceResourceWhitelist"]])
    def test_gitops_drift(self):
        _,a,_=compile_workload(model());s=resource(a,"Application")["spec"];self.assertTrue(s["syncPolicy"]["automated"]["selfHeal"]);self.assertFalse(s["syncPolicy"]["automated"]["prune"]);self.assertIn("RespectIgnoreDifferences=true",s["syncPolicy"]["syncOptions"])
    def test_determinism(self):
        self.assertEqual(render(model()),render(model()))
        with tempfile.TemporaryDirectory() as d:
            dest=write(model(),d);self.assertEqual((dest/"values.yaml").read_text(),render(model())["values.yaml"])
    def test_generated_match(self):
        for name in ["evaliq","inferenceiq"]:
            w=model(name)
            for f,body in render(w).items():self.assertEqual((ROOT/"gitops/generated"/w.namespace/f).read_text(),body)
    def test_service(self):
        with TestClient(app) as c:
            self.assertTrue(c.get("/health").json()["ok"]);self.assertTrue(c.get("/ready").json()["ok"])
            with patch.dict(os.environ,{"AISX_FAIL_ANALYSIS":"true","AISX_RELEASE":"test"}):
                self.assertFalse(c.get("/analysis").json()["ok"]);self.assertEqual(c.get("/").json()["release"],"test")
            with patch.dict(os.environ,{"AISX_FAIL_ANALYSIS":"false"}):self.assertTrue(c.get("/analysis").json()["ok"])
if __name__=="__main__":unittest.main()
