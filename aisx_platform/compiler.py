"""Deterministic compiler: approved JSON -> tenant controls and GitOps workload."""
from .model import Workload
from copy import deepcopy

def obj(api,kind,name,ns=None,**fields):
    x={"apiVersion":api,"kind":kind,"metadata":{"name":name},**fields}
    if ns: x["metadata"]["namespace"]=ns
    return x
def compile_workload(w:Workload):
    ns=w.namespace; app=w.app
    labels={"app.kubernetes.io/name":app,"app.kubernetes.io/instance":ns}
    role="workload-reader"
    quota={"pods":str(w.peak),"requests.cpu":f"{w.quota_cpu_m}m","limits.cpu":f"{w.quota_cpu_m}m","requests.memory":f"{w.quota_memory_mib}Mi","limits.memory":f"{w.quota_memory_mib}Mi","requests.nvidia.com/gpu":str(w.quota_gpu),"services":"5","count/secrets":"4","count/rollouts.argoproj.io":"1"}
    n=obj("v1","Namespace",ns)
    n["metadata"]["labels"]={"aisx.io/tenant":w.tenant,"pod-security.kubernetes.io/enforce":"restricted","pod-security.kubernetes.io/audit":"restricted","pod-security.kubernetes.io/warn":"restricted"}
    tenant=[n,obj("v1","ResourceQuota","workload-budget",ns,spec={"hard":quota}),
      obj("v1","LimitRange","default-bounds",ns,spec={"limits":[{"type":"Container","default":{"cpu":f"{w.cpu_limit_m}m","memory":f"{w.memory_limit_mib}Mi"},"defaultRequest":{"cpu":f"{w.cpu_request_m}m","memory":f"{w.memory_request_mib}Mi"}}]}),
      obj("networking.k8s.io/v1","NetworkPolicy","default-deny",ns,spec={"podSelector":{},"policyTypes":["Ingress","Egress"]}),
      obj("networking.k8s.io/v1","NetworkPolicy","allow-workload",ns,spec={"podSelector":{"matchLabels":labels},"policyTypes":["Ingress","Egress"],"ingress":[{"from":[{"podSelector":{}},{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":"argo-rollouts"}}}],"ports":[{"port":8080,"protocol":"TCP"}]}],"egress":[{"to":[{"podSelector":{}}]},{"to":[{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":"kube-system"}},"podSelector":{"matchLabels":{"k8s-app":"kube-dns"}}}],"ports":[{"port":53,"protocol":"UDP"},{"port":53,"protocol":"TCP"}]}]}),
      obj("rbac.authorization.k8s.io/v1","Role",role,ns,rules=[{"apiGroups":[""],"resources":["pods","pods/log","services","events","resourcequotas","limitranges"],"verbs":["get","list","watch"]},{"apiGroups":["argoproj.io"],"resources":["rollouts","analysisruns"],"verbs":["get","list","watch"]},{"apiGroups":["apps"],"resources":["replicasets"],"verbs":["get","list","watch"]}]),
      obj("rbac.authorization.k8s.io/v1","RoleBinding",role,ns,subjects=[{"kind":"Group","name":w.read_group,"apiGroup":"rbac.authorization.k8s.io"}],roleRef={"kind":"Role","name":role,"apiGroup":"rbac.authorization.k8s.io"})]
    sa=obj("v1","ServiceAccount","workload",ns,automountServiceAccountToken=False)
    req={"cpu":f"{w.cpu_request_m}m","memory":f"{w.memory_request_mib}Mi"}
    lim={"cpu":f"{w.cpu_limit_m}m","memory":f"{w.memory_limit_mib}Mi"}
    if w.gpu: req["nvidia.com/gpu"]=lim["nvidia.com/gpu"]=str(w.gpu)
    container={"name":"app","image":w.image,"imagePullPolicy":"IfNotPresent","ports":[{"name":"http","containerPort":8080}],"env":[{"name":"AISX_RELEASE","value":w.release},{"name":"AISX_FAIL_ANALYSIS","value":str(w.demo_fail_analysis).lower()}],"resources":{"requests":req,"limits":lim},"securityContext":{"allowPrivilegeEscalation":False,"readOnlyRootFilesystem":True,"capabilities":{"drop":["ALL"]}},"startupProbe":{"httpGet":{"path":"/health","port":"http"},"periodSeconds":5,"failureThreshold":60},"readinessProbe":{"httpGet":{"path":"/ready","port":"http"},"periodSeconds":5,"failureThreshold":3},"livenessProbe":{"httpGet":{"path":"/health","port":"http"},"periodSeconds":15},"volumeMounts":[{"name":"tmp","mountPath":"/tmp"}]}
    pod={"serviceAccountName":"workload","automountServiceAccountToken":False,"securityContext":{"runAsNonRoot":True,"runAsUser":10001,"runAsGroup":10001,"fsGroup":10001,"seccompProfile":{"type":"RuntimeDefault"}},"containers":[container],"volumes":[{"name":"tmp","emptyDir":{"sizeLimit":"256Mi"}}],"nodeSelector":{"aisx.io/pool":"cpu"},"topologySpreadConstraints":[{"maxSkew":1,"topologyKey":"topology.kubernetes.io/zone","whenUnsatisfiable":"ScheduleAnyway","labelSelector":{"matchLabels":labels}}]}
    if w.gpu:
        pod["nodeSelector"]={"aisx.io/pool":"gpu"}
        pod["tolerations"]=[{"key":"nvidia.com/gpu","operator":"Exists","effect":"NoSchedule"}]
    resources=[sa]
    if w.secret_arn:
        spc=obj("secrets-store.csi.x-k8s.io/v1","SecretProviderClass","workload-secret",ns,spec={"provider":"aws","parameters":{"region":w.secret_region,"usePodIdentity":"true","objects":f'- objectName: "{w.secret_arn}"\n  objectType: "secretsmanager"\n  objectAlias: "app-secret"\n'}})
        resources.append(spc)
        pod["volumes"].append({"name":"secret","csi":{"driver":"secrets-store.csi.k8s.io","readOnly":True,"volumeAttributes":{"secretProviderClass":"workload-secret"}}})
        container["volumeMounts"].append({"name":"secret","mountPath":"/mnt/secrets-store","readOnly":True})
    def service(name):
        return obj("v1","Service",name,ns,spec={"type":"ClusterIP","selector":deepcopy(labels),"ports":[{"name":"http","port":8080,"targetPort":"http"}]})
    resources.extend([service(app),service(app+"-preview")])
    # web provider resolves the service argument at runtime; no arbitrary user URL.
    analysis=obj("argoproj.io/v1alpha1","AnalysisTemplate","release-health",ns,spec={"args":[{"name":"endpoint"}],"metrics":[{"name":"synthetic-health","count":3,"interval":"10s","failureLimit":0,"consecutiveErrorLimit":1,"successCondition":"result == true","failureCondition":"result == false","provider":{"web":{"url":"http://{{args.endpoint}}/analysis","jsonPath":"{$.ok}","timeoutSeconds":5}}}]})
    resources.append(analysis)
    def gate(svc):
        return {"templates":[{"templateName":"release-health"}],"args":[{"name":"endpoint","value":f"{svc}.{ns}.svc.cluster.local:8080"}]}
    if w.strategy=="bluegreen":
        strategy={"blueGreen":{"activeService":app,"previewService":app+"-preview","autoPromotionEnabled":True,"prePromotionAnalysis":gate(app+"-preview"),"postPromotionAnalysis":gate(app)}}
    else:
        strategy={"canary":{"canaryService":app+"-preview","maxSurge":"25%","maxUnavailable":0,"steps":[{"setWeight":25},{"pause":{"duration":"20s"}},{"analysis":gate(app+"-preview")},{"setWeight":50},{"pause":{"duration":"20s"}},{"analysis":gate(app+"-preview")},{"setWeight":100}]}}
    rollout=obj("argoproj.io/v1alpha1","Rollout",app,ns,spec={"replicas":w.min_replicas,"revisionHistoryLimit":3,"progressDeadlineSeconds":900,"progressDeadlineAbort":True,"selector":{"matchLabels":deepcopy(labels)},"template":{"metadata":{"labels":deepcopy(labels)},"spec":pod},"strategy":strategy})
    resources.append(rollout)
    resources.append(obj("autoscaling/v2","HorizontalPodAutoscaler",app,ns,spec={"scaleTargetRef":{"apiVersion":"argoproj.io/v1alpha1","kind":"Rollout","name":app},"minReplicas":w.min_replicas,"maxReplicas":w.max_replicas,"metrics":[{"type":"Resource","resource":{"name":"cpu","target":{"type":"Utilization","averageUtilization":65}}}],"behavior":{"scaleDown":{"stabilizationWindowSeconds":300}}}))
    resources.append(obj("policy/v1","PodDisruptionBudget",app,ns,spec={"maxUnavailable":1,"selector":{"matchLabels":deepcopy(labels)}}))
    for resource in resources:
        wave=0 if resource["kind"] in ("Rollout","HorizontalPodAutoscaler","PodDisruptionBudget") else -1
        resource["metadata"]["annotations"]={"argocd.argoproj.io/sync-wave":str(wave)}
    allowed=[{"group":g,"kind":k} for g,k in [("","Service"),("","ServiceAccount"),("argoproj.io","Rollout"),("argoproj.io","AnalysisTemplate"),("autoscaling","HorizontalPodAutoscaler"),("policy","PodDisruptionBudget"),("secrets-store.csi.x-k8s.io","SecretProviderClass")]]
    project=obj("argoproj.io/v1alpha1","AppProject",ns,"argocd",spec={"sourceRepos":[w.repo_url],"destinations":[{"namespace":ns,"server":"https://kubernetes.default.svc"}],"clusterResourceWhitelist":[],"namespaceResourceWhitelist":allowed,"orphanedResources":{"warn":True}})
    app_spec=obj("argoproj.io/v1alpha1","Application",ns,"argocd",spec={"project":ns,"source":{"repoURL":w.repo_url,"targetRevision":w.revision,"path":"charts/aisx-workload","helm":{"releaseName":app,"valueFiles":[f"../../gitops/generated/{ns}/values.yaml"]}},"destination":{"server":"https://kubernetes.default.svc","namespace":ns},"syncPolicy":{"automated":{"prune":False,"selfHeal":True},"syncOptions":["RespectIgnoreDifferences=true"]},"ignoreDifferences":[{"group":"argoproj.io","kind":"Rollout","name":app,"jsonPointers":["/spec/replicas"]},{"group":"","kind":"Service","jsonPointers":["/spec/selector/rollouts-pod-template-hash"]}]})
    return tenant,[project,app_spec],resources
