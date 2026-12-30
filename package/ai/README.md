# TrailSnap AI Service

TrailSnap 的 AI 微服务模块，负责处理所有计算机视觉相关的任务，包括 OCR（文字识别）、人脸检测与识别、物体检测等。

## 功能特性

- **OCR 识别**: 基于 PaddleOCR (RapidOCR)，支持多语言文字识别，专门针对火车票、行程单优化。
- **人脸识别**: 基于 InsightFace，支持人脸检测、特征提取、人脸聚类。
- **物体检测**: 基于 YOLO，用于识别照片场景和物体。
- **车票识别**: 基于 YOLO + PaddleOCR (RapidOCR)，支持火车票关键信息结构化提取（车次、日期、车站、座次、姓名等）。
- **LLM 托管**: 支持本地 llama.cpp 运行大语言模型，提供 OpenAI 格式的 LLM 代理。

后台 AI 队列按任务类型分阶段执行：当前类型的预取、执行和重试任务全部结束后，
才按优先级切换到下一类型。同类型内部仍可批量并行。AI 服务默认启用
`AI_SINGLE_MODEL_FAMILY=true`，不同类别的推理请求互相等待；切换前释放上一类别
不再需要的模型缓存，适合内存较小的 NAS。票据识别保留必需的 OCR 依赖，
特征提取保留 CLIP 依赖。流式请求和被取消的推理会等请求结束后再允许模型切换。
该策略也用于桌面 AI 扩展。需要让独立客户端的不同模型请求并行时，可在 AI 服务
环境中设置 `AI_SINGLE_MODEL_FAMILY=false`；后台队列本身仍按阶段执行。

## 中文照片搜索模型

语义搜索默认使用 Chinese-CLIP ViT-B/16，保留多语言 CLIP ViT-B/32 可选。
两个模型均输出 512 维向量，但语义空间不兼容，切换后必须重新提取图片特征。
旧版默认配置只迁移一次，用户后续主动选择 B/32 会被保留。

服务端 PostgreSQL 和 SQLite 升级时，有历史向量则登记一次强制图片特征总任务，
由现有队列展开为逐照片任务。手动切换须先下载模型并确认重做；任务登记成功才
返回切换成功，登记失败尝试恢复原模型。重建期间使用新模型搜索，允许暂时漏检
或返回不相关结果。进度、暂停及失败重试均在原任务管理界面操作。

年度报告的四季代表图、年度彩蛋和“那年今日”语义排序使用中文提示词实时取得当前
模型的文本向量，不保存固定数组。`/embedding/text` 的可选 `cache: true` 将结果
缓存在当前已加载的模型实例中（最多 64 条），模型切换或卸载后自动重新生成。
AI 不可用时预设选图退回评分/时间规则；以图搜图也统一使用 `/embedding/image`。

ModelScope 仓库约定为 `SiYuan044/chinese-clip-vit-b16-onnx`，上传目录内容应为：

```text
configuration.json
LICENSE
README.md
SHA256SUMS.json
text/   textual.onnx、config.json、tokenizer.json、tokenizer_config.json、
        special_tokens_map.json、vocab.txt、embedding_config.json
image/  visual.onnx、preprocessor_config.json
```

模型为 FP32 / ONNX opset 17，图片输入 224×224，文本上限 52 token。
文本图的 `input_ids`、`attention_mask`、`token_type_ids` 均为 int64，图像图输入
`pixel_values` 为 float32；应用负责输出向量归一化。

在包含 transformers 的导出环境中，用 `scripts/prepare_chinese_clip.py` 整理上传目录：

```powershell
python scripts/prepare_chinese_clip.py --checkpoint <上游checkpoint目录> --onnx-dir <已导出ONNX目录> --output <上传目录> --license-file <上游MIT-LICENSE.txt>
```

上游为 `OFA-Sys/chinese-clip-vit-base-patch16`，固定 revision
`36e679e65c2a2fead755ae21162091293ad37834`。ONNX 输入文件名为
`candidate-text.onnx`、`candidate-image.onnx`。上传时保留目录结构；仓库尚未上传前，
其他设备首次下载会等待或失败，上传完成后可在模型管理中重试。

## 环境要求

- Python 3.12+
- [uv](https://github.com/astral-sh/uv) (依赖管理工具)
- CUDA 12.x (如果使用 GPU 加速)

## 安装

1. 进入目录：
   ```bash
   cd package/ai
   ```

2. 安装依赖：

   本项目使用 `uv` 进行依赖管理，请根据硬件环境选择安装命令（部分库安装需要使用c++编译器，Windows下需要安装Microsoft C++ BuildTools，请自行查看教程并安装）。

   Windows需要指定编码格式：`$env:CMAKE_ARGS="-DCMAKE_C_FLAGS=/utf-8 -DCMAKE_CXX_FLAGS=/utf-8"; uv sync --extra cpu`

   **CPU 版本**:
   ```bash
   uv sync --extra cpu
   ```

   **GPU 版本 (CUDA 12.8)**:
   ```bash
   uv sync --extra gpu
   ```

   **OpenVINO 版本**（Intel CPU/NPU 上通常比 ONNX Runtime 更快）:
   ```bash
   uv sync --extra openvino
   ```

   > 三个 extra（`cpu` / `gpu` / `openvino`）互斥，每次只能安装其中一个。切换后端时请先 `uv sync` 覆盖安装。

## LLM 模型安装

内置照片分析使用 TrailSnap Vision 生成描述和旁白，PhotoScore 单独评分。聊天默认使用 MiniCPM-V-4_7-Q4_K_M。两个生成任务均需安装 llama.cpp。

TrailSnap 桌面版在首次下载或使用本地大模型时自动准备 llama-server，Docker 镜像内置
CPU 版 llama-server。两处托管版本均为 llama.cpp b12651。以下安装步骤适用于独立部署。旧版 b9354 无法加载 TrailSnap Vision 权重，升级时请同步更新推理程序。

### Linux x86-64 Docker（NVIDIA CUDA）

`Dockerfile.gpu` 在 x86-64 上内置 llama.cpp b12651 CUDA 12.8 版，复用镜像的 CUDA 12 库。
在 Compose 的 AI 服务上启用 `gpus: all`，或为 `docker run` 添加 `--gpus all`，并保留已有模型卷。
llama.cpp 会自动使用可见的 CUDA 设备，并按可用显存决定卸载层数。可用
`LLAMA_ARG_N_GPU_LAYERS` 指定层数，用 `LLAMA_ARG_DEVICE` 指定设备。
容器内可用 `llama-server --list-devices` 检查设备。ARM64 变体的 llama.cpp 使用 CPU 运行时。

### Linux x86-64 Docker（Vulkan）

发布镜像使用 `siyuan044/trailsnap-ai:latest-vulkan`，也可在 `package/ai` 本地构建。ONNX 模型使用镜像的 CPU 后端。

```bash
docker build --build-arg WITH_LLAMA_VULKAN=1 -t trailsnap-ai:vulkan .
```

在 Compose 的 AI 服务上使用该镜像，保留原有模型卷，映射宿主机的渲染设备。

```yaml
image: trailsnap-ai:vulkan
devices:
  - /dev/dri/renderD128:/dev/dri/renderD128
```

宿主机的 render 节点编号以实际设备为准。独立部署也可设置
`LLAMA_VULKAN_SERVER_PATH` 指向已安装的 Vulkan 版 llama-server。
启动时会探测硬件 Vulkan 设备。探测或模型启动失败时回退到 CPU，
llama.cpp 日志会记录实际的模型层卸载及视觉编码器后端。

### Windows

1. 下载 llama.cpp 预编译版本：
   ```bash
   # 使用 winget 安装
   winget install llama.cpp
   winget install ffmpeg

   # 或手动下载：https://github.com/ggerganov/llama.cpp/releases
   # 解压后将 llama-server.exe 添加到系统 PATH
   ```

2. 验证安装：
   ```bash
   llama-server --version
   ```

### Linux

```bash
# 下载并编译 llama.cpp
git clone https://github.com/ggerganov/llama.cpp.git
cd llama.cpp
mkdir build && cd build
cmake .. -DLLAMA_CURL=ON
cmake --build . --config Release
sudo cp llama-server /usr/local/bin/
```

### macOS

```bash
# 使用 Homebrew 安装
brew install llama.cpp
brew install ffmpeg

# 或手动下载预编译版本：https://github.com/ggerganov/llama.cpp/releases
```

### 模型下载

首次启动 AI 服务时，若尚未保存照片模型选择，服务会根据自身可用资源选择一个版本，另行下载评分头和中文 CLIP 编码器。聊天模型独立下载。可在设置中的“大模型与文案”切换照片模型，选择会保存在 AI 配置文件中。已保存的选择在重启后继续生效。

| 用途 | ModelScope 仓库 | 固定版本 | 权重下载量 |
| --- | --- | --- | --- |
| 低功耗设备、普通 NAS | [Vision 0.8B](https://modelscope.cn/models/SiYuan044/TrailSnap-Vision-0.8B-GGUF) | v2.1.0 | 786 MB |
| 高性能设备 | [Vision 2B](https://modelscope.cn/models/SiYuan044/TrailSnap-Vision-2B-GGUF) | v2.1.1 | 1.70 GB |
| 质量与回忆评分 | [PhotoScore](https://modelscope.cn/models/SiYuan044/TrailSnap-PhotoScore-ONNX) | v1.0.0 | 0.93 MB |

2B v2.1.1 使用 Q5_K_M 语言权重与 Q6_K 视觉权重。需要 F16 视觉权重时可回滚至 v2.1.0。0.8B 仍使用 F16 视觉权重。

默认选择 2B 需至少 8 GiB 内存，并满足以下任一条件。

- 可用逻辑 CPU 至少 8 个。
- 使用默认或 CUDA 后端，且 nvidia-smi 检测到至少一张显存不低于 4096 MiB 的显卡。

Linux 会计入 cgroup 内存和 CPU 配额。上述条件是选型经验值。核显、Vulkan 设备按 CPU 和内存判断。多数 6 线程 CPU NAS 会选用 0.8B。

`POST /photo/analyze` 接收 `{"image":"<base64>"}`，将图片长边限制在 448 像素。模型只生成 description 和 narrative。接口还返回视觉模型名称。内置分析与评分互不等待。外部分析连接继续使用六字段协议。

`POST /embedding/image` 默认返回向量列表。传入 `include_scores: true` 时，返回 `data.embeddings` 和按输入位置对齐的 `data.scores`。新照片在 IMAGE_EMBEDDING 中直接复用本批向量，评分失败时保留向量并排队补算。质量分是训练分布中的百分位（0–100），回忆分来自 P0 双输出头的第二列。评分表还保存入选概率、淘汰概率、排序分、模型版本及向量修订号。查询优先使用新评分，缺失时回退到原描述表。

升级数据库后自动为已有中文 CLIP 向量安排一次 IMAGE_SCORE。也可通过任务管理发起 IMAGE_SCORE，默认补齐缺失和过期记录，`force=true` 可重新评分。补算只向 `POST /embedding/score` 提交原向量和模型名，每批最多 256 条，无需读取照片或启动 VLM。模型升级时同步修改服务端 `app/db/models/image_score.py` 的 VERSION 并发起补算。

服务端会校验评分版本、编码器和向量修订号。向量缺失或校验不通过时回退到最近一条描述记录中的旧分数。未评分与 0 分分开处理。选片阈值集中在 `package/server/app/service/score_policy.py`，以下为初始经验值。

- 低分清理要求质量分和回忆分齐全，且总分不超过用户设置的上限。PhotoScore 还要求淘汰概率 ≥ 0.50。
- 年度精选和回忆封面优先考虑质量分 ≥ 75 且回忆分 ≥ 60，或质量分 ≥ 90 且回忆分 ≥ 50 的照片。PhotoScore 另允许质量分 ≥ 90 且入选概率 ≥ 0.70 的照片入选，以上新评分均要求淘汰概率 ≤ 0.10。
- 相似照片优先保留入选概率 ≥ 0.70 且淘汰概率 ≤ 0.10 的照片。旧评分和其余中间档照片次之，淘汰概率 ≥ 0.50 的照片再次之，缺少质量分的照片排在最后。同档先比较两项总分，同分时参考模型排序分。

PhotoScore 仅支持 Chinese-CLIP ViT-B/16 的 512 维 L2 归一化向量。B/32 用户需切换至中文 CLIP 并重建向量后才会产生新评分。评分包大小不含编码器。

### 发布与回滚

每个仓库使用独立的版本标签，`manifest.json` 记录仓库、版本和权重 SHA-256。发布新版本时只上传推理文件、配置、许可和模型说明，核对远端权重后打新标签，保留历史标签。同步更新 `app/model_catalog.json` 的 revision、localDir、sha256、文件清单、展示名称和大小。升级后按版本目录下载，读取前校验权重。回滚时恢复旧目录条目并重启 AI 服务。调整提示词、图像预处理或评分输出顺序时，需同时更新 `app/routers/photo.py` 与对应测试。

### 手动下载聊天模型

如需手动下载：
```bash
# 模型通常位于 ~/.cache/llama.cpp/ 或项目配置的模型路径
# 首次启动会自动下载
```

## 运行

使用 `uvicorn` 启动服务：

```bash
uv run uvicorn main:app --host 0.0.0.0 --port 8001 --reload
```

服务默认运行在 `8001` 端口。

## 推理后端选择

AI 服务的推理后端按 **CUDA > OpenVINO > CoreML（仅 Apple Silicon）> CPU** 优先级自动探测，无需手动配置：

- **人脸 / 物体分类 / 票据检测 / 图像向量**：走 ONNX Runtime，由 `app/services/onnx_providers.py` 统一探测可用 EP（`get_onnx_providers()` 进程内 `lru_cache` 只探测一次）。安装 `gpu` extra 时优先 CUDAExecutionProvider，安装 `openvino` extra 时优先 OpenVINO EP；Apple Silicon 上启用 CoreMLExecutionProvider（首次加载需编译，失败自动 fallback CPU）；否则回退 CPUExecutionProvider。
- **OCR / 车票 OCR**：走 RapidOCR 自有的引擎配置口（不经过 `get_onnx_providers()`），在 `app/services/ocr_service.py` 中按 `torch.cuda` → `openvino` → `onnxruntime` 顺序选择引擎。

> ⚠️ **OpenVINO 并发限制**：OpenVINO 的 `InferRequest.infer()` 是同步且非线程安全的，同一 RapidOCR 实例被多线程并发调用会抛 `Infer Request is busy`。`ocr_service.detect_text` 与 `ticket_service.detect` 共享同一 OCR 实例，已通过 `openvino_infer_lock()` 串行化 OpenVINO 推理；ONNX Runtime / Torch 后端线程安全，锁为 no-op，不影响吞吐。LATENCY 模式下单次推理已用 intra-op 线程吃满 CPU，串行化不损失性能。

可通过环境变量 `OPENVINO_DEVICE` 强制指定 OpenVINO 设备（如 `NPU` / `CPU`），默认按 `openvino.Core().available_devices()` 自动探测（NPU 优先，否则 CPU）。

## 环境变量

服务从 `data/.env`（不存在时使用默认值）读取配置：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MODEL_PATH` | `data/models` | 模型文件根目录 |
| `AI_CONFIG_PATH` | `app/data/ai_config.json` | 当前模型选择配置；Docker 部署应指向持久化卷 |
| `LLM_MODEL_PATH` | `""` | 本地 LLM 模型路径（留空则首次启动自动下载 MiniCPM-V-4_7-Q4_K_M） |
| `LLM_SERVER_PORT` | `8002` | llama.cpp 子进程监听端口 |
| `LLM_IDLE_TIMEOUT` | `300` | LLM 子进程空闲多久后退出（秒） |
| `LLAMA_ARG_THREADS` | 自动 | llama.cpp 计算线程数；自动取可用 CPU 的约一半，有至少 3 个可用 CPU 时不少于 3，并考虑容器 CPU 配额和亲和性；设置正整数可覆盖 |
| `IDLE_TIMEOUT` | `600` | 服务整体空闲多久后 `sys.exit(0)` 释放内存（秒，仅非 Windows 生效） |
| `CHECK_INTERVAL` | `60` | 空闲检查轮询间隔（秒） |
| `OPENVINO_DEVICE` | 自动探测 | 强制指定 OpenVINO 设备 |
| `DISABLE_COREML` | `0` | 设为 `1` 关闭 CoreMLExecutionProvider（仅 Apple Silicon 有效） |

## API 文档

启动服务后，访问 Swagger UI 查看接口文档：
http://localhost:8001/docs

主要接口分组：

| 前缀 | 说明 |
| --- | --- |
| `/face` | 人脸检测、特征提取、聚类 |
| `/ocr` | 通用文字识别（批量 base64） |
| `/tickets` | 火车票 / 飞机票结构化识别 |
| `/object-detection` | 场景与物体检测 |
| `/classification` | 图像分类 |
| `/embedding` | 图像向量（CLIP） |
| `/emotion` | 情绪色彩 |
| `/v1` | OpenAI 兼容的 LLM 代理 |
| `/ai` | AI 模型配置 |
| `/health-check` | 健康检测 |

各接口的请求 / 响应结构见 Swagger UI，每个路由有独立的 Pydantic 模型（如 `OCRResponse`、`TicketRecognitionResponse`）。

所有模型统一由 `app/model_catalog.json` 和 `unified_model_manager.py` 管理。业务服务不再自行配置仓库或下载权重；启动时只从 ModelScope 下载当前选中且允许自动下载的模型。可以通过 `GET /ai/models` 查看候选项和状态，使用 `POST /ai/models/{model_id}/download` 手动下载或重试，使用 `POST /ai/config/model` 切换模型，使用 `DELETE /ai/models/{model_id}` 删除本地文件。TrailSnap 设置中心的“AI 模型管理”通过 Server 代理这些接口，桌面端与 Docker 端共用。

新增模型时只需在 `app/model_catalog.json` 添加条目。尚未上传的候选仓库可先设置 `available: false`，上传到 ModelScope 后更新 `repoId`、`requiredFiles` 并启用；加载器通过 `runtimeName` 和统一模型目录读取当前选择。

## 内存与空闲重启

非 Windows 平台下，服务在 `IDLE_TIMEOUT`（默认 600 秒）无请求后会调用 `sys.exit(0)` 主动退出，由容器编排器或进程管理器重启以释放模型占用的内存。Windows 平台不启用该机制。LLM 子进程由 `app/services/llm_manager.py` 管理，独立于主服务的空闲检查，默认 5 分钟空闲后销毁。

## 性能测试

查看[性能测试指南](./tests/perf/README.md)

## 项目结构

```
package/ai/
├── main.py                      # FastAPI 入口，lifespan、中间件、路由挂载、空闲重启
├── app/
│   ├── config.py                # 配置（环境变量 → Settings）
│   ├── model_catalog.json       # 全部候选模型、ModelScope 仓库与资源要求
│   ├── routers/                 # FastAPI 路由，按域拆分（face/ocr/tickets/...）
│   ├── services/                # 模型加载与推理服务（懒加载，由 model_manager 统一管理）
│   │   ├── model_manager.py     # 单例模型管理：懒加载 + 空闲释放 + 线程安全
│   │   ├── unified_model_manager.py # 统一目录、选择、ModelScope 下载、状态与切换
│   │   ├── llm_manager.py       # llama.cpp 子进程生命周期与空闲退出
│   │   ├── onnx_providers.py    # 统一 ONNX EP 探测（CUDA > OpenVINO > CPU）
│   │   ├── ocr_service.py       # RapidOCR 引擎 + OpenVINO 并发锁
│   │   └── ...
│   └── core/logger.py           # JSON 队列日志（与 server 同构）
├── tests/                       # pytest（smoke/regression/slow/model + 按域 module marker）
└── data/                        # 运行时数据：.env、模型权重
```

## Docker 部署

构建并运行 Docker 镜像：

```bash
# 构建镜像（CPU版本）
docker build -t trailsnap-ai .

# 构建镜像（GPU版本）
docker build -t trailsnap-ai -f Dockerfile.gpu .

# 构建镜像（OpenVINO版本）
docker build -t trailsnap-ai -f Dockerfile.openvino .

# 运行容器，并持久化模型文件和模型选择配置
docker run -d -p 8001:8001 --name trailsnap-ai \
  -v trailsnap-ai-data:/app/data \
  -e MODEL_PATH=/app/data/models \
  -e AI_CONFIG_PATH=/app/data/ai_config.json \
  trailsnap-ai
```

CI（`.github/workflows/docker-build-push-ai.yml`）会在 `v*.*.*` tag 推送或提交信息包含 `构建ai` / `构建AI` 时，构建并推送 CPU / CUDA / OpenVINO / Vulkan 四种镜像，标签后缀分别为 `-cpu`、`-gpu`、`-openvino` 和 `-vulkan`，无后缀标签也对应 CPU。CUDA、OpenVINO 和 Vulkan 变体均为 `linux/amd64`。
