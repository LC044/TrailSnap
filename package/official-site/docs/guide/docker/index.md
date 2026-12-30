---
title: NAS 相册部署指南：用 Docker 安装行影集
description: 在支持 Docker Compose 的 NAS 或家庭服务器上安装开源自托管相册行影集，挂载已有照片目录，并用手机或电脑在局域网访问。
---

# NAS 相册部署指南：用 Docker 安装行影集

如果照片已经存在 NAS 或家庭服务器上，可以用 Docker Compose 部署行影集（TrailSnap），将现有照片目录挂载到相册，不需要先把原图迁移到新目录。

- **准备设备**：确认设备支持 Docker Compose，并按[部署前检查](/docs/guide/preflight)核对环境、可用空间和权限。飞牛 x86 NAS 也可以直接使用[飞牛 .fpk 安装教程](/docs/guide/fnos)。
- **接入照片**：找到 NAS 上的实际目录，部署时把它挂载到容器内的 `/app/Photos`。只想读取原图时，可使用只读挂载。
- **手机访问**：部署完成后，在同一局域网内用浏览器打开 `http://<NAS IP>:3180`，如果改了端口就使用实际端口。

## 一键安装脚本

Windows PowerShell：

```powershell
irm https://trailsnap.cn/install.ps1 -OutFile install.ps1
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Linux / macOS / WSL2：

```bash
curl -fsSL https://trailsnap.cn/install.sh | bash
```

脚本会收集照片目录、一个 TrailSnap 访问端口、时区和 CPU/GPU 模式，生成 `.env` 与 `docker-compose.yml`，拉取镜像并完成健康检查。默认访问地址为 `http://<服务器 IP>:3180`。网页、App 和 CLI 都使用这个地址。

常用管理命令（在安装目录执行）：

```bash
docker compose --env-file .env ps
docker compose --env-file .env logs -f
docker compose --env-file .env restart
docker compose --env-file .env down
```

升级和卸载：

```bash
./install.sh --upgrade
./install.sh --uninstall          # 保留数据
./install.sh --uninstall --purge  # 删除数据，谨慎使用
```

PowerShell 脚本使用对应的 `-Upgrade`、`-Uninstall` 参数；运行 `Get-Help .\install.ps1 -Detailed` 可查看完整参数。

## 手动部署

### 1. 目录规划

在 NAS 上先准备一个空白文件夹作为 TrailSnap 的项目目录，例如：`/docker/trailsnap`。

### 2. Docker Compose

在上面的目录下新建一个docker-compose.yaml文档，写入以下内容：

下面的 compose 与安装指南保持一致，你只需要修改两处：
- `server.volumes` 里照片目录的宿主机路径
- 如有端口冲突，修改 `frontend.ports` 中唯一的访问端口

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
      - /path/to/your/photos:/app/Photos
    environment:
      - TZ=Asia/Shanghai
      - DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/trailsnap
      - RAILWAY_DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/railway
      - AI_API_URL=http://ai:8001
      - TRAILSNAP_ROOT_PATH=/api
      # 请替换为这台主机的局域网 IP，供 App 自动发现
      - TRAILSNAP_PUBLIC_URL=http://192.168.1.10:3180
    depends_on:
      postgres:
        condition: service_healthy

  ai:
    image: crpi-d7wuvvdylhqugyu2.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:latest
    restart: always
    stop_grace_period: 15s
    expose: [ "8001" ]
    networks: [ app-network ]
    volumes:
      - ./data:/app/data
    environment:
      - TZ=Asia/Shanghai
      # 照片描述模型与聊天模型串行驻留，避免 NAS 内存不足时 OOM
      - AI_SINGLE_MODEL_FAMILY=true
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health-check', timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 30s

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

### 3. 启动与验证

在 `docker-compose.yml` 所在目录执行：

```bash
docker-compose up -d
```

启动后访问：

- TrailSnap：`http://<NAS_IP>:3180`

## AI 推理加速（可选）

选择与宿主机硬件及任务匹配的 AI 镜像。保留原 Compose 中 `ai` 服务的 `volumes`、网络和健康检查，仅合并下面对应示例中的字段。示例使用 Docker Hub，使用阿里云镜像仓库时，保留原仓库前缀并更换标签即可。固定版本也支持相同后缀，例如 `<版本>-vulkan`。

| 镜像标签 | 适用硬件 | TrailSnap 加速范围 |
| --- | --- | --- |
| `latest` / `latest-cpu` | x86-64、ARM64 CPU | 默认 CPU 推理，适合通用部署 |
| `latest-openvino` | Linux x86-64，优先用于 Intel CPU | 人脸、分类、向量、票据检测等 ONNX 模型及 RapidOCR；内置大模型使用 CPU |
| `latest-vulkan` | 原生 Linux x86-64，例如带兼容驱动的 AMD 核显或独显、Intel 核显或 Arc | llama.cpp 内置大模型，包括支持卸载的视觉编码器；人脸、OCR、分类和向量仍使用 CPU |
| `latest-gpu` | Linux x86-64 或 Windows 上使用 WSL 2 的 Docker Desktop，需 NVIDIA GPU | ONNX Runtime CUDA、RapidOCR 和 llama.cpp CUDA |

### OpenVINO（Intel）

Intel CPU 可以直接使用，无需映射设备。合并到 Compose 的 `services.ai`：

```yaml
image: siyuan044/trailsnap-ai:latest-openvino
environment:
  OPENVINO_DEVICE: CPU
```

`OPENVINO_DEVICE` 只选择 ONNX Runtime 的 OpenVINO 设备，RapidOCR 使用 OpenVINO CPU。省略时，服务会优先尝试 OpenVINO 能发现的 NPU，否则选 CPU。切换到 `GPU` 或 `NPU` 需要兼容的 Intel 硬件、宿主机驱动、容器内设备运行时和设备权限。Intel GPU 通常需要传入 `/dev/dri/renderD*` 并在容器中提供 Intel 计算运行时，Intel NPU 则需要相应的 NPU 驱动和设备节点。可用下面的命令确认容器实际能看到的设备。官方镜像的 CPU 配置可直接使用，GPU 和 NPU 需要按宿主机补齐依赖。参见 [Intel GPU 配置](https://docs.openvino.ai/2025/get-started/install-openvino/configurations/configurations-intel-gpu.html)和 [Intel NPU 配置](https://docs.openvino.ai/nightly/get-started/install-openvino/configurations/configurations-intel-npu.html)。

```bash
docker compose exec ai python -c 'from openvino import Core; print(Core().available_devices)'
```

### Vulkan（AMD 或 Intel GPU）

在原生 Linux 或 NAS 上先运行 `ls -l /dev/dri/renderD*`，找到要传入容器的 GPU 渲染节点。镜像内置 Mesa Vulkan 驱动。在多显卡主机上，映射目标 GPU 对应的节点，下面的 `renderD128` 仅为示例。容器进程需要该节点的访问权限。

```yaml
image: siyuan044/trailsnap-ai:latest-vulkan
devices:
  - /dev/dri/renderD128:/dev/dri/renderD128
```

该镜像默认启用 `LLM_BACKEND=vulkan`。没有可用的硬件 Vulkan 设备或模型启动失败时，内置大模型会回退到 CPU。可用下列命令检查设备，运行一次内置大模型后，再从服务日志核对模型实际卸载情况。核显的可用共享内存会影响可加载的模型和效果。

```bash
docker compose exec ai sh -c 'LD_LIBRARY_PATH=/usr/local/llama-vulkan:$LD_LIBRARY_PATH /usr/local/llama-vulkan/llama-server --list-devices'
docker compose logs ai
```

### CUDA（NVIDIA GPU）

原生 Linux Docker Engine 需要安装 NVIDIA 驱动并按 [NVIDIA Container Toolkit 文档](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)配置 Docker。Windows Docker Desktop 需要 Windows NVIDIA 驱动及 WSL 2 后端，参见 [Docker Desktop GPU 支持](https://docs.docker.com/desktop/features/gpu/)。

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

### 应用修改并查看后端

```bash
docker compose pull ai
docker compose up -d --no-deps ai
```

打开 **设置 → 本地识别模型 → AI 识别服务连接 → 当前推理后端**。页面会分别显示识别模型的首选后端、已经初始化过的模型会话和内置大模型状态。模型按需加载，运行一次对应功能后点击刷新。CUDA 镜像的 llama.cpp 默认自动选择设备及卸载量，实际卸载详情见 AI 容器日志。

## NAS 场景常见问题

### 路径怎么写才正确？

在 NAS 上请以“文件夹的真实路径”为准。不同系统的路径显示方式不同，但原则只有一个：确保容器内的 `/app/Photos/` 能看到你的照片文件。

如果有多个文件夹需要挂载，推荐使用下面的格式，/app/Photos子目录下会简化后续的一些操作：

```yaml
volumes:
  - ./data:/app/data
  - /你的照片文件夹真实路径1:/app/Photos/旅行
  - /你的照片文件夹真实路径2:/app/Photos/航拍
  - /你的照片文件夹真实路径3:/app/Photos/家庭
```

### 权限不足导致扫描不到照片

如果照片目录是只读共享或权限隔离，容器可能无法读取。建议：

- 给容器运行账号授予该共享文件夹的读取权限
- 或把照片目录挂载为只读并确保宿主机侧权限允许读取

### 端口冲突

NAS 上常见 80/443/8080 等端口容易被占用。TrailSnap 默认只开放 3180；如冲突可修改唯一的映射，例如：

```yaml
ports: [ "13180:80" ]
```

## NAS 具体教程

- [绿联 NAS 部署](/docs/guide/docker/ugreen)
- [极空间部署](/docs/guide/docker/zspace)
- [飞牛OS 部署](/docs/guide/docker/fnos)

