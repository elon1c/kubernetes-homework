# Multi-component cloud native application – Kubernetes homework

**Student / namespace:** `c3c9rd` · **Cluster:** Docker Desktop Kubernetes (macOS, Apple Silicon)

| Placeholder in the assignment | Value used |
|---|---|
| `YourNeptunCode` (namespace) | `c3c9rd` |
| `RandomPort-1` (Python ClusterIP Service port) | `8642` |
| `RandomPort-2` (Nginx NodePort) | `31642` |
| Helm chart name (`YourNeptunCodeHW`) | `c3c9rdhw` (Helm chart names must be lower-case), located in `helm/webapp` |
| Helm release name | `webapp` |

> The assignment mentions the namespace `webapp` in a few places (3.3, 4.3, 9.4). Following the
> constraints in 10.3, **every** resource is deployed into the Neptun-code namespace `c3c9rd`.

## Repository layout

```
kubernetes-homework/
├── python-app/            app.py, Dockerfile, requirements.txt   (one image, two modes)
├── nginx/                 index.html, nginx.conf                 (frontend sources)
├── k8s/                   plain Kubernetes manifests (step before Helm), incl. python-hpa.yaml
├── helm/webapp/           Helm chart (Chart.yaml, values.yaml, templates/, README.md)
├── experiments/           values overrides for the low / medium / high load experiments
├── scripts/               install-metrics-server.sh
├── docs/screenshots/      test evidence
├── deploy.sh              one-command install / upgrade with Helm
└── README.md
```

---

## 1. Application overview

| Component | Kind | Replicas | Role |
|---|---|---|---|
| `nginx-frontend` | Deployment + NodePort Service + ConfigMap | 1 | Serves the HTML page and reverse-proxies `/api/*` and `/health` to the backend |
| `python-backend` | Deployment + ClusterIP Service + HPA | 2–5 | Flask API (gunicorn): `/api/message`, `/api/info`, `/api/compute`, `/health` |
| `python-load-generator` | Deployment + ConfigMap | 1 | Same image as the backend (`APP_MODE=load-generator`); sends batches of `/api/compute` requests to the backend Service |

Backend endpoints:

| Endpoint | Response |
|---|---|
| `GET /api/message` | `{"message": "Hello from Python!", "application": "Kubernetes homework"}` |
| `GET /api/info` | `{"hostname": "<pod name>", "version": "1.0"}` – hostname read from the container at runtime |
| `GET /api/compute?seconds=N` | Counts prime numbers for N seconds (default 5, capped at 15) and returns `hostname`, `execution_time`, `calculation`, `result` |
| `GET /health` | HTTP 200 `{"status": "ok"}` – used by readiness and liveness probes |

## 2. Architecture

```
                 Browser / curl
                       │  http://localhost:31642  (NodePort)
                       ▼
        ┌──────────────────────────────┐
        │ Service nginx-frontend       │ NodePort 80 → 80
        └──────────────┬───────────────┘
                       ▼
        ┌──────────────────────────────┐      ConfigMap nginx-config
        │ Deployment nginx-frontend    │◄──── (nginx.conf + index.html)
        │ nginx:1.27-alpine, 1 replica │
        └──────────────┬───────────────┘
                       │ http://python-backend:8642  (Service DNS)
                       ▼
        ┌──────────────────────────────┐
        │ Service python-backend       │ ClusterIP 8642 → 5000
        └──────────────┬───────────────┘
                       ▼                         HPA python-hpa
        ┌──────────────────────────────┐      (CPU 50 %, 2–5 replicas)
        │ Deployment python-backend    │◄────────────┘
        │ python-homework:1.0          │
        │ APP_MODE=server, 2–5 Pods    │
        └──────────────▲───────────────┘
                       │ http://python-backend:8642/api/compute
        ┌──────────────┴───────────────┐      ConfigMap load-generator-config
        │ Deployment                   │◄──── (BACKEND_URL, REQUEST_INTERVAL,
        │ python-load-generator        │       COMPUTE_DURATION, CONCURRENT_REQUESTS)
        │ python-homework:1.0          │
        │ APP_MODE=load-generator      │
        └──────────────────────────────┘
                 namespace: c3c9rd
```

The load generator talks to the backend **Service**, not to individual Pods, independently of Nginx.

## 3. Docker image creation

Prerequisites (macOS): Docker Desktop with *Settings → Kubernetes → Enable Kubernetes*, plus
`brew install kubectl helm`. Then install metrics-server once (required by `kubectl top` and the HPA):

```bash
kubectl config use-context docker-desktop
./scripts/install-metrics-server.sh
```

Build the image (Docker Desktop's Kubernetes uses the local Docker image store, so no registry
push is needed; `imagePullPolicy: IfNotPresent`):

```bash
docker build -t python-homework:1.0 ./python-app
```

Test both modes locally:

```bash
docker run --rm -p 5000:5000 python-homework:1.0                 # APP_MODE=server (default)
curl localhost:5000/api/info
docker run --rm -e APP_MODE=load-generator \
  -e BACKEND_URL=http://host.docker.internal:5000 -e REQUEST_INTERVAL=1 \
  -e COMPUTE_DURATION=2 -e CONCURRENT_REQUESTS=2 python-homework:1.0
```

The mode is selected only by the `APP_MODE` environment variable – the backend and the load
generator use the **same** image. In server mode the app is started with gunicorn
(2 workers × 8 threads) so that concurrent `/api/compute` calls are processed in parallel.
The container runs as an unprivileged user (UID 10001); the source files are copied with
`COPY --chmod=0644` so that user can read them regardless of the file mode on the build host
(without it the Pods crashed with `Permission denied` on `/app/app.py`).

Two image tags exist: `1.0` (initial) and `2.0` (built for the rolling-update experiment, see 8.2).
The repository is in its final state, so `app.py` and `values.yaml` hold version **2.0**.

> Using a remote (amd64) cluster instead? Build for that platform and push to a registry:
> `docker buildx build --platform linux/amd64 -t <user>/python-homework:1.0 --push ./python-app`
> and set `python.image.repository` in `values.yaml`.

## 4. Kubernetes deployment (plain manifests)

```bash
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/
kubectl get all,hpa,cm -n c3c9rd
open http://localhost:31642          # frontend
```

Quick checks:

```bash
curl localhost:31642/api/message
for i in $(seq 1 6); do curl -s localhost:31642/api/info; echo; done   # different hostnames
curl "localhost:31642/api/compute?seconds=5"
```

`k8s/nginx-configmap.yaml` is generated from `nginx/nginx.conf` and `nginx/index.html`; the files
are mounted into the stock `nginx` image with `subPath`, so changing them never requires an image
rebuild. (Remove this deployment with `kubectl delete ns c3c9rd` before switching to Helm.)

## 5. Load generation

The load generator reads all parameters from the `load-generator-config` ConfigMap (`envFrom`):

| Parameter | Meaning | Initial |
|---|---|---|
| `BACKEND_URL` | Backend Service URL | `http://python-backend:8642` |
| `REQUEST_INTERVAL` | Pause between batches (s) | `1` |
| `COMPUTE_DURATION` | `seconds` parameter of each `/api/compute` call | `5` |
| `CONCURRENT_REQUESTS` | Parallel requests per batch (`ThreadPoolExecutor`) | `3` |

It loops forever: send a batch → wait for all responses → log hostname / execution time / errors
→ sleep `REQUEST_INTERVAL`. Nothing is hard-coded: a missing variable stops the container with an
error.

Experiments (`experiments/*.yaml` with Helm, or edit the ConfigMap with kubectl):

| Experiment | interval / duration / concurrency | Measured (HPA target / replicas) | Evidence |
|---|---|---|---|
| Low | 5 s / 1 s / 1 | 15–18 % → scaled **5 → 2** | `07a-load-low-top.txt` |
| Medium | 2 s / 5 s / 3 | up to 359 % → **2 → 4 → 5** | `07b-load-medium-top.txt` |
| High | 1 s / 10 s / 10 | 355–415 %, stays at **5** (max) | `07-load-high-top.txt` |

On Docker Desktop even the medium (and the initial 1 s / 5 s / 3) profile scales the backend to 5:
the CPU request is only 100m, so the 50 % target means ~50m per Pod, while a single running
`/api/compute` call already uses up to 500m (the CPU limit). The low profile is the one that keeps
the backend at 2 replicas.

```bash
# Helm way (the checksum annotation restarts the load generator automatically)
./deploy.sh -f experiments/load-high.yaml

# kubectl way – env vars from a ConfigMap are only read at container start, so restart:
kubectl edit configmap load-generator-config -n c3c9rd
kubectl rollout restart deployment/python-load-generator -n c3c9rd
kubectl logs -f deployment/python-load-generator -n c3c9rd
```

## 6. Resource management

| Component | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|
| Python backend | 100m | 500m | 128Mi | 256Mi |
| Nginx frontend | 50m | 250m | 64Mi | 128Mi |
| Load generator | 50m | 200m | 64Mi | 128Mi |

```bash
kubectl top pods -n c3c9rd
kubectl top nodes
```

1. **Request vs. limit.** The *request* is the amount the scheduler reserves for the container: a Pod
   is placed only on a node with that much unreserved capacity, and under contention the container
   is guaranteed at least that share. The *limit* is the hard upper bound the container may use.
2. **Exceeding the CPU limit.** CPU is compressible: the container is not killed, it is
   **throttled** by the CFS quota (it gets at most 0.5 core per 100 ms period for a 500m limit), so
   it just runs slower – `/api/compute` returns the same duration but finds fewer primes.
3. **Exceeding the memory limit.** Memory is not compressible: the kernel's cgroup OOM killer kills
   the process (`OOMKilled`, exit code 137) and the kubelet restarts the container according to the
   restart policy (`CrashLoopBackOff` if it keeps happening).
4. **Why requests matter for the HPA.** Utilization is computed *relative to the request*:
   `utilization = actual CPU usage / CPU request`. Without a CPU request the HPA cannot compute a
   percentage and shows `<unknown>`. With request 100m and target 50 %, the HPA aims for ~50m per Pod.
5. **Who uses the CPU under high load?** The **Python backend** Pods – they run the prime
   calculation. The load generator only waits on HTTP responses and Nginx is not even in the path of
   the generated traffic.

## 7. HPA

`k8s/python-hpa.yaml` / `templates/python-hpa.yaml`: `autoscaling/v2`, target `python-backend`,
min 2, max 5, CPU `averageUtilization: 50`.

**Relationship between requests, utilization and scaling.** The HPA controller (every 15 s) reads the
Pods' CPU usage from metrics-server, divides it by the CPU request and averages it, then computes
`desired = ceil(current × currentUtilization / 50)`, clamped to 2…5. Example: 2 Pods at 450 % of
the request → ceil(2 × 450/50) = 18 → capped to **5**. Scale-up happens within seconds; scale-down
waits for the default 300 s stabilization window, so the return to 2 replicas takes ~5 minutes.
Since one backend Pod may use up to 500m (= 500 % of its request), the utilization can go far above
100 %.

```bash
kubectl get hpa -n c3c9rd -w                 # terminal 1
watch kubectl top pods -n c3c9rd             # terminal 2
kubectl describe hpa python-hpa -n c3c9rd    # events: "New size: N; reason: cpu resource utilization..."
```

* **A – minimum:** `./deploy.sh -f experiments/load-low.yaml` → 2 replicas.
* **B – scale up:** `./deploy.sh -f experiments/load-high.yaml` → replicas grow, never above 5.
* **C – scale down:** `./deploy.sh --set loadGenerator.replicas=0` → after ~5 min back to 2.

**Results** (full log: `docs/screenshots/hpa-watch.txt`, details in `08-hpa-scale-up.txt` and
`09-hpa-scale-down.txt`):

| HPA age | Event | CPU / target | Replicas |
|---|---|---|---|
| 15–20 m | initial load (1 s / 5 s / 3) | 170–238 % / 50 % | 5 |
| 21 m | low load applied | 18 % | 5 |
| 26 m | **A:** scale-down after the 5-min stabilization window | 37 % | **2** |
| 28–30 m | medium load | 359 % → 121 % | 2 → 4 → **5** |
| 31–34 m | **B:** high load | 355–415 % | **5** (never above max) |
| 35 m | **C:** load generator stopped (`replicas=0`) | 2 % | 5 |
| 40 m | scale-down after ~5 min | 2 % | **2** |

## 8. Fault tolerance

```bash
kubectl get pods -n c3c9rd -l app=python-backend
kubectl delete pod <python-pod> -n c3c9rd
kubectl get pods -n c3c9rd -w           # a new Pod is created immediately
curl localhost:31642/api/info            # still answers (the other replica serves meanwhile)

kubectl delete pod -l app=nginx-frontend -n c3c9rd
kubectl get pods -n c3c9rd -w
curl -I localhost:31642/                 # back after the new Pod is Ready
```

* **Deployment** – declarative description of the desired state (image, replicas, template,
  update strategy). It manages ReplicaSets and performs rolling updates and rollbacks.
* **ReplicaSet** – keeps exactly *N* Pods matching its selector running; when one disappears it
  creates a new one. Each Deployment revision has its own ReplicaSet.
* **Service** – a stable virtual IP + DNS name (`python-backend`) that load-balances across all
  *Ready* Pods selected by its labels, so clients never need Pod IPs.
* **Why deleting a Pod does not break the app** – the ReplicaSet controller sees fewer Pods than
  desired and recreates one; meanwhile the Service routes only to the remaining Ready replicas.
  (Nginx has a single replica, so the frontend is briefly unavailable until its replacement is Ready.)
* **HPA replica count after deleting a Pod** – it does not change. The HPA sets
  `spec.replicas` on the Deployment; deleting a Pod does not modify that number, the ReplicaSet just
  restores it. The HPA may only change it later based on the CPU metrics.

**Results:**

* Python Pod (`10-python-pod-recovery.txt`): `python-backend-…-t6wlt` was deleted; 2 s later the
  ReplicaSet had already created `…-gzpjh` (0/1 → 1/1 Ready after ~17 s). During that time all
  `/api/info` requests were answered by the remaining replica through the Service; the HPA stayed
  at 2 replicas.
* Nginx Pod (`11-nginx-pod-recovery.txt`): the replacement Pod was Running within 1 s and the
  frontend returned `HTTP 200` immediately and 10 s later.

## 9. Helm

```bash
helm lint ./helm/webapp                                   # A. validate
helm template webapp ./helm/webapp --namespace c3c9rd     # B. render
./deploy.sh                                               # C. install (or upgrade)
helm list -n c3c9rd                                       # D. inspect
helm status webapp -n c3c9rd
helm get values webapp -n c3c9rd --all
# E. change e.g. loadGenerator.config.requestInterval in values.yaml, then
./deploy.sh
kubectl logs deployment/python-load-generator -n c3c9rd | head -1   # shows the new interval
helm history webapp -n c3c9rd
helm uninstall webapp -n c3c9rd                           # F. uninstall
./deploy.sh                                               # deployable again
```

All settings live in `helm/webapp/values.yaml` (image, replicas, resources, HPA, NodePort, Service
port, load-generator parameters). Notes on the chart:

* The namespace is **not** a chart resource; `deploy.sh` creates it with `--create-namespace`.
* ConfigMap changes roll the Pods automatically thanks to `checksum/config` annotations.
* After installation the HPA owns the backend replica count; on upgrade the chart keeps the live
  value (`lookup`) instead of resetting it to `python.replicas`.
* `deploy.sh` upgrades with `--reset-values`, so `values.yaml` is always the single source of truth.
  Without it, Helm reuses the values of the previous release when no new values are given – e.g. an
  earlier `--set loadGenerator.replicas=0` silently stayed in effect.
* **Uninstall** deletes every resource of the release (3 Deployments → their ReplicaSets and Pods,
  2 Services, HPA, 2 ConfigMaps) and the release history secrets. The **namespace `c3c9rd` is kept**,
  because Helm did not create it as a release resource (`kubectl delete ns c3c9rd` removes it).

**Results:**

| Step | Outcome | Evidence |
|---|---|---|
| A. `helm lint` | 1 chart linted, 0 failed (only the optional *icon* info) | `14a-helm-lint-template.txt` |
| B. `helm template` | renders all 8 resources (2 ConfigMaps, 2 Services, 3 Deployments, HPA) | `14a-…`, `14b-helm-template-full.yaml` |
| C. `./deploy.sh` | release not found → **installing**, `STATUS: deployed`, REVISION 1 | `14-helm-install.txt` |
| D. `helm list / status / get values` | release `webapp`, chart `c3c9rdhw-0.1.0`, computed values shown | `14-helm-install.txt` |
| E. `requestInterval: 1 → 2` + `./deploy.sh` | **upgrading**, REVISION 2; ConfigMap `REQUEST_INTERVAL: "2"`; new load-generator Pod logs `interval=2.0s` | `15-helm-upgrade.txt` |
| F. `helm uninstall` | all release resources removed, only `kube-root-ca.crt` left; namespace still `Active`; `./deploy.sh` installs again | `16-helm-uninstall.txt` |

## 10. Test results

Screenshots / terminal outputs are in `docs/screenshots/`.

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Frontend page | HTML page served through the NodePort | `01-frontend.png` |
| 2 | `/api/message` | `{"message": "Hello from Python!", ...}` | `02-message.txt` |
| 3 | `/api/info` repeatedly | 3 different hostnames (`…v4t9x`, `…t6wlt`, `…bnnh4`) | `03-info-hostnames.txt` |
| 4 | `/api/compute?seconds=5` | `execution_time: 5.01`, 118 865 primes | `04-compute.txt` |
| 5 | Backend replicas | ≥ 2 Python Pods Running | `05-pods.txt` |
| 6 | Resource metrics | `kubectl top pods/nodes` work | `06-top.txt` |
| 7 | Load increased | backend Pods up to ~430m CPU | `07a/07b/07-…-top.txt` |
| 8 | HPA scale-out | 2 → 4 → 5, never above 5 | `08-hpa-scale-up.txt`, `hpa-watch.txt` |
| 9 | Load reduced | back to 2 after ~5 min | `09-hpa-scale-down.txt`, `hpa-watch.txt` |
| 10 | Python Pod deleted | replaced in seconds, Service kept answering | `10-python-pod-recovery.txt` |
| 11 | Nginx Pod deleted | replaced within 1 s, `HTTP 200` | `11-nginx-pod-recovery.txt` |
| 12 | ConfigMap changes | HTML `page version 1.0 → 2.0`; load generator `interval 1→5 s, duration 5→2 s` | `12a-nginx-html-update.txt`, `12-configmap-update.txt` |
| 13 | Image 1.0 → 2.0 | rolling update, **10/10 requests `200` during the rollout**, new ReplicaSet | `13-rolling-update.txt` |
| 14 | Helm install | `STATUS: deployed`, REVISION 1 | `14-helm-install.txt` |
| 15 | Helm upgrade | REVISION 2, new value reached the Pod | `15-helm-upgrade.txt` |
| 16 | Helm uninstall | release removed, namespace kept, reinstall works | `16-helm-uninstall.txt` |

### Rolling update (8.2) – how it was done

```bash
# python-app/app.py: APP_VERSION = "2.0", MESSAGE = "Hello from Python v2!"
docker build -t python-homework:2.0 ./python-app
# helm/webapp/values.yaml: python.image.tag: "2.0"
./deploy.sh
kubectl rollout status deployment/python-backend -n c3c9rd
kubectl get rs -n c3c9rd                         # old RS scaled to 0, new RS up
curl localhost:31642/api/message                 # "Hello from Python v2!"
```

**Finding:** the first attempt returned `502 Bad Gateway` for some requests while old Pods were
terminating: gunicorn stopped accepting connections on `SIGTERM` before the Pod's endpoint was
removed from the Service. Fix: a `preStop` hook (`sleep 5`, `python.preStopSleepSeconds`) keeps the
old Pod serving until the endpoint is gone. With it, all requests during the rollout returned `200`.

### ConfigMap update with kubectl (8.3)

```bash
kubectl patch configmap load-generator-config -n c3c9rd --type merge \
  -p '{"data":{"REQUEST_INTERVAL":"5","COMPUTE_DURATION":"2"}}'
kubectl rollout restart deployment/python-load-generator -n c3c9rd   # env vars are read at start only
kubectl logs <new-pod> -n c3c9rd | head -1                            # interval=5.0s duration=2.0s
```

**Finding:** Helm 4 applies resources with server-side apply. After the manual `kubectl patch`,
the next `helm upgrade` failed with *"conflict … with kubectl-patch"* because kubectl had become the
field manager of those two keys. Resources owned by a Helm release should be changed through
`values.yaml`; the conflict was resolved by deleting the ConfigMap and letting Helm recreate it.

### Nginx page update (8.1)

Edit `helm/webapp/files/index.html` (e.g. "page version 2.0" in the footer) and run `./deploy.sh` – the
ConfigMap is updated and the checksum annotation rolls the Nginx Pod. With plain manifests:
`kubectl apply -f k8s/nginx-configmap.yaml && kubectl rollout restart deployment/nginx-frontend -n c3c9rd`.
