---
title: Docker Deployment (Generic)
description: "Generic Docker deployment: start frontend, backend, database and AI services with Compose and mount your photo folder."
---

# Docker Deployment (Generic)

This chapter targets NAS/Home Server scenarios: Start TrailSnap's frontend, backend, database, and AI services at once using Docker Compose, and mount your photo directory.

If you haven't read the installation guide, it is recommended to read first: [/en/docs/guide/install](/en/docs/guide/install)

## 1. Directory Planning (Suggested)

Prepare a shared folder on the NAS as TrailSnap's "project directory", preferably containing two types of data:

- **Application Data**: Database and application runtime data (needs long-term persistence)
- **Photo Directory**: Your own photo library (recommended read-only mount)

Example structure (for illustration only):

```
trailsnap/
  docker-compose.yml
  data/
  pg_data/
```

## 2. Docker Compose (Recommended Template)

The compose below is consistent with the installation guide, you only need to modify two places:

- Host path for photo directory in `server.volumes`
- Modify the single `frontend.ports` mapping if there is a port conflict

```yaml
services:
  postgres:
    image: crpi-d7wuvvdylhqugyu2.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/pgvector:pg18-trixie
    restart: always
    environment:
      POSTGRES_DB: trailsnap
      POSTGRES_USER: trailsnap
      POSTGRES_PASSWORD: trailsnap
      POSTGRES_INITDB_ARGS: "--encoding=UTF8 --lc-collate=C --lc-ctype=C"
      PGDATA: /var/lib/postgresql/data/pgdata
    networks: [ app-network ]
    volumes:
      - ./pg_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U trailsnap -d trailsnap -p 5432"]
      interval: 5s
      timeout: 5s
      retries: 5
      start_period: 10s

  server:
    image: crpi-d7wuvvdylhqugyu2.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-server:latest
    restart: always
    expose: [ "8000" ]
    networks: [ app-network ]
    volumes:
      - ./data:/app/data
      - /path/to/your/photos:/app/Photos/
    environment:
      - TZ=Asia/Shanghai
      - DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/trailsnap
      - RAILWAY_DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/railway
      - AI_API_URL=http://ai:8001
      - TRAILSNAP_ROOT_PATH=/api
      # Replace this with the host LAN address to enable App discovery
      - TRAILSNAP_PUBLIC_URL=http://192.168.1.10:3180
    depends_on:
      postgres:
        condition: service_healthy

  ai:
    image: crpi-d7wuvvdylhqugyu2.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:latest
    restart: always
    expose: [ "8001" ]
    networks: [ app-network ]
    volumes:
      - ./data:/app/data

  frontend:
    image: crpi-d7wuvvdylhqugyu2.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-frontend:latest
    restart: always
    ports: [ "3180:80" ]
    depends_on: [ server ]
    networks: [ app-network ]

networks:
  app-network:
    driver: bridge
```

## 3. Startup and Verification

Execute in the directory where `docker-compose.yml` is located:

```bash
docker-compose up -d
```

TrailSnap has one user-facing address after startup:

- TrailSnap: `http://<NAS_IP>:3180`
- API docs: `http://<NAS_IP>:3180/api/docs`

The browser, mobile app, PWA, and CLI all use this same address. Server, AI, and PostgreSQL remain private on the Compose network.

## 4. AI Inference Acceleration (Optional)

Choose an image for your host hardware and workload. Merge the relevant fields below into `services.ai` in your existing Compose file and keep its volumes, network, and health check. These examples use Docker Hub. For the Aliyun registry, keep your original registry prefix and change the tag. Versioned tags use the same suffix, such as `<version>-vulkan`.

| Image tag | Hardware | TrailSnap workloads |
| --- | --- | --- |
| `latest` / `latest-cpu` | x86-64 and ARM64 CPUs | General-purpose CPU inference |
| `latest-openvino` | Linux x86-64, primarily Intel CPUs | ONNX models for faces, classification, embeddings and ticket detection, plus RapidOCR. The built-in LLM uses CPU. |
| `latest-vulkan` | Native Linux x86-64 with a compatible AMD or Intel GPU and driver | Built-in llama.cpp LLM, including supported vision encoder offload. Faces, OCR, classification, and embeddings use CPU. |
| `latest-gpu` | NVIDIA GPU on Linux x86-64 or Windows Docker Desktop with WSL 2 | CUDA for ONNX Runtime, RapidOCR, and llama.cpp |

### OpenVINO (Intel)

On Intel CPU hosts, this setup needs no device mapping. Merge into `services.ai`:

```yaml
image: siyuan044/trailsnap-ai:latest-openvino
environment:
  OPENVINO_DEVICE: CPU
```

`OPENVINO_DEVICE` selects the ONNX Runtime OpenVINO device. RapidOCR uses OpenVINO on CPU. When the variable is omitted, the service prefers a discoverable NPU, then CPU. Using `GPU` or `NPU` requires compatible hardware, a host driver, the device runtime inside the container, and device permissions. Intel GPUs typically need a `/dev/dri/renderD*` mapping and Intel compute runtime in the container. Intel NPUs need their own driver and device nodes. The packaged image supports CPU directly. See the [Intel GPU configuration guide](https://docs.openvino.ai/2025/get-started/install-openvino/configurations/configurations-intel-gpu.html) and [Intel NPU documentation](https://docs.openvino.ai/nightly/get-started/install-openvino/configurations/configurations-intel-npu.html) for device setup.

```bash
docker compose exec ai python -c 'from openvino import Core; print(Core().available_devices)'
```

### Vulkan (AMD or Intel GPU)

On a native Linux or NAS host, use `ls -l /dev/dri/renderD*` to identify the target GPU. The image includes Mesa Vulkan drivers. Map that GPU's render node and give the container process access to it. Replace `renderD128` if your host uses a different node.

```yaml
image: siyuan044/trailsnap-ai:latest-vulkan
devices:
  - /dev/dri/renderD128:/dev/dri/renderD128
```

The image sets `LLM_BACKEND=vulkan` by default. The built-in LLM falls back to CPU if a hardware Vulkan device is unavailable or model startup fails. List the devices with the command below, then run a built-in LLM request and review the container logs for offload details. Available shared memory on an integrated GPU affects which models fit and how they perform.

```bash
docker compose exec ai sh -c 'LD_LIBRARY_PATH=/usr/local/llama-vulkan:$LD_LIBRARY_PATH /usr/local/llama-vulkan/llama-server --list-devices'
docker compose logs ai
```

### CUDA (NVIDIA GPU)

On native Linux Docker Engine, install the host NVIDIA driver and configure Docker using the [NVIDIA Container Toolkit guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). On Windows, use the Windows NVIDIA driver and the WSL 2 backend as described in [Docker Desktop GPU support](https://docs.docker.com/desktop/features/gpu/).

```yaml
image: siyuan044/trailsnap-ai:latest-gpu
deploy:
  resources:
    reservations:
      devices:
        - driver: nvidia
          count: all
          capabilities: [gpu]
```

```bash
docker compose exec ai nvidia-smi
docker compose exec ai llama-server --list-devices
```

### Apply and verify

```bash
docker compose pull ai
docker compose up -d --no-deps ai
```

Open **Settings → Local Recognition Models → AI Service Connection → Current inference backend**. It shows the preferred recognition backend, providers for model sessions that have initialized, and the built-in LLM status. Models load on demand. Run the relevant feature once and refresh the status. The CUDA image lets llama.cpp pick devices and offload amounts automatically. Check the AI container logs for offload details.

## 5. NAS Scenario FAQ

### 4.1 How to write the path correctly?

On NAS, please refer to the "real path of the shared folder". Different systems display paths differently, but there is only one principle: ensure that `/app/Photos/` inside the container can see your photo files.

### 4.2 Insufficient permissions causing scan failure

If the photo directory is read-only shared or permission isolated, the container may not be able to read it. Suggestions:

- Grant read permission of the shared folder to the container running account
- Or mount the photo directory as read-only and ensure host side permissions allow reading

### 4.3 Port Conflict

Common ports like 80/443/8080 are easily occupied on NAS. TrailSnap exposes only port 3180 by default. If there is a conflict, modify the single mapping, for example:

```yaml
ports: [ "13180:80" ]
```

## 6. NAS Specific Tutorials

- [Ugreen NAS Deployment](/en/docs/guide/docker/ugreen)
- [Zspace Deployment](/en/docs/guide/docker/zspace)
- [Fnos Deployment](/en/docs/guide/docker/fnos)
