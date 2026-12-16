# Helm chart `c3c9rdhw`

Deploys the whole homework application: Python backend (Deployment, ClusterIP Service, HPA),
Nginx frontend (Deployment, NodePort Service, ConfigMap) and the load generator (Deployment,
ConfigMap).

```bash
helm lint .
helm template webapp . --namespace c3c9rd
helm upgrade --install webapp . --namespace c3c9rd --create-namespace   # or ../../deploy.sh
helm uninstall webapp -n c3c9rd
```

## Main values

| Key | Default | Description |
|---|---|---|
| `python.image.repository` / `tag` | `python-homework` / `1.0` | Image of backend **and** load generator |
| `python.replicas` | `2` | Initial replicas (HPA owns the count afterwards) |
| `python.service.port` | `8642` | ClusterIP Service port (RandomPort-1) |
| `python.resources` | 100m/500m CPU, 128Mi/256Mi | Requests / limits |
| `hpa.enabled` / `minReplicas` / `maxReplicas` | `true` / `2` / `5` | Autoscaler |
| `hpa.targetCPUUtilizationPercentage` | `50` | CPU target |
| `nginx.replicas` | `1` | Frontend replicas |
| `nginx.service.nodePort` | `31642` | NodePort (RandomPort-2) |
| `nginx.resources` | 50m/250m CPU, 64Mi/128Mi | Requests / limits |
| `loadGenerator.replicas` | `1` | `0` stops the load |
| `loadGenerator.config.requestInterval` | `1` | Seconds between batches |
| `loadGenerator.config.computeDuration` | `5` | Seconds per `/api/compute` call |
| `loadGenerator.config.concurrentRequests` | `3` | Parallel requests per batch |
| `loadGenerator.resources` | 50m/200m CPU, 64Mi/128Mi | Requests / limits |

The HTML page lives in `files/index.html`; `nginx.conf` is rendered in
`templates/nginx-configmap.yaml` from the values (Service name/port, timeouts).
