# JailbreakOps Phase 4 — Kubernetes Horizontal Scaling

This phase demonstrates how JailbreakOps scales horizontally to handle high traffic volumes using Kubernetes.

## Architectural Scope

**Deliberate Decision:** In this local setup, the FastAPI application runs inside a local Kubernetes cluster (Kind) and scales via a HorizontalPodAutoscaler (HPA). However, **PostgreSQL and Redis remain running via Docker Compose on the host.**

Why?
1. **Speed & Reliability:** Running stateful services like databases inside a local Kind cluster adds unnecessary complexity (PersistentVolumes, StatefulSets) for a hackathon demo. 
2. **Real-world Parity:** In a real cloud deployment, you would almost certainly use managed services (e.g., AWS RDS, ElastiCache, or GCP Cloud SQL/Memorystore) rather than running Postgres/Redis inside Kubernetes yourself. Leaving them "outside" the cluster perfectly mimics the architecture where pods connect to external stateful services.

### Cross-Cluster Networking
To allow the API pods inside Kind to reach Postgres and Redis running on the host via Docker Compose, we use `host.docker.internal` in the Kubernetes Secret for the connection URLs. Docker Desktop automatically resolves this to the host machine. 

*Note for Linux users: `host.docker.internal` might not resolve by default depending on your Docker installation. If connections fail, you may need to configure `hostAliases` on the Deployment, or use your host's Docker bridge gateway IP.*

## Steps to Reproduce

### 1. Prerequisites
Ensure Docker Desktop, `kubectl`, `kind`, and `k6` are installed. Ensure the Postgres and Redis containers from Phase 0-3 are already running via `docker compose up -d`.

### 2. Create the Cluster
Create a minimal Kubernetes cluster using Kind:
```bash
kind create cluster --config k8s/kind-config.yaml --name jailbreakops
```

### 3. Build and Load the Image
Kind runs its own container registry, so we must build the image locally and load it into the Kind cluster:
```bash
docker build -t jailbreakops-api:local .
kind load docker-image jailbreakops-api:local --name jailbreakops
```

### 4. Apply the Manifests
Create the ConfigMap, Secrets, Deployment, Service, and HPA.

*(Note: Before running this in a real environment, edit `k8s/secret.yaml` to include your actual API keys!)*
```bash
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
kubectl apply -f k8s/hpa.yaml
```

### 5. Confirm Pods are Healthy
Wait for the initial replicas to become `Running` and pass their readiness checks:
```bash
kubectl get pods -w
```

### 6. Port-Forward the Service
Expose the ClusterIP service to your local machine so you can test it:
```bash
kubectl port-forward svc/jailbreakops-api-service 8080:80
```

### 7. Run the Load Test
In a new terminal window, use `k6` to run the load test, which ramps up virtual users over a couple of minutes:
```bash
k6 run k8s/load-test.js
```

### 8. Observe Scaling
While the load test is running, watch the HPA and pods in your first terminal:
```bash
kubectl get hpa -w
kubectl get pods -w
```
You will see the CPU utilization climb and `REPLICAS` increase beyond the baseline to handle the load.

## Verifying Shared State
The most critical part of horizontal scaling is ensuring state is shared correctly. Because all pods connect to the *same* Redis instance:
1. **Caching:** If you send the same prompt multiple times, it is cached exactly once.
2. **Rate Limiting:** A single session ID that spams requests will correctly hit the rate limit (429 status) even as those requests are load-balanced across 5 different pods. The load test deliberately uses a fixed session ID to prove this.
