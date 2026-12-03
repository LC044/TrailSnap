---
title: "绿联、极空间与通用 NAS 部署行影集：不动原目录挂载几万张家庭老照片"
description: "NAS 里整理多年的家庭照片目录无需搬家，通过 Docker Compose 直接挂载进行影集即可生成索引。详解单端口 3180 部署、多文件夹合并挂载、:ro 只读锁取舍及飞牛原目录无损接管。"
date: "2026-12-03"
updated: "2026-12-03"
author: "司小远"
image: "https://blog.siyuan.ink/static/img/bc024c4192cc53a2bee55a8dbf53bb9b.03-nas-docker-mount-cover.webp"
source: "https://blog.siyuan.ink/post/66"
---
# 绿联、极空间与通用 NAS 部署行影集：不动原目录挂载几万张家庭老照片

![文章封面：绿联、极空间与通用 NAS 部署行影集：不动原目录挂载几万张家庭老照片](https://blog.siyuan.ink/static/img/bc024c4192cc53a2bee55a8dbf53bb9b.03-nas-docker-mount-cover.webp)

*—— 原来的文件夹结构不用动，怕误删就挂只读，一套 Compose 在绿联、极空间和群晖上通用*

之前发过飞牛 fnOS 的 `.fpk` 安装实录，不少用绿联（UGOS Pro）、极空间、群晖或者自建 Linux 小主机的朋友问同一件事：NAS 里已经攒了好几年的家庭照片目录，装行影集（TrailSnap）要不要先把照片搬进新文件夹？会不会把原来的目录结构改乱？答案是不用搬，直接挂载原目录就行。这一篇把通用 Docker Compose 部署、多目录挂载写法、只读权限取舍，以及扫不到照片时的排错方法一次讲透。


家里有台 NAS 的人，多半都有点「目录洁癖」。

照片早就按 `/Photos/2023`、`/Photos/家人手机备份`、`/Photos/航拍原片` 分门别类收好了，甚至还挂着别的同步工具。这时候装一个新的相册软件，最怕两件事：一是逼你把几百 G 原图重新导入到它的私有目录里占双份空间；二是后台偷偷改你的文件名和目录层级。

行影集挂载外部图库的规则很简单：**原图留在你原来的文件夹里不动，缩略图、人脸特征和索引单独存在行影集自己的 `data` 和数据库目录里。**

不管你手头是绿联、极空间、群晖、威联通，还是自己装的 Ubuntu 小主机，只要支持 Docker Compose，下面这套配法全都能直接抄作业。

---

## 一、在 NAS 的 Docker 里建项目，只开一个 3180 端口

如果你的机器方便连 SSH（比如自建 Linux 服务器、WSL2 或开了终端的 NAS），最省事的是直接跑官方一键脚本：

```bash
curl -fsSL https://trailsnap.cn/install.sh | bash
```

脚本会问你照片放在哪、想用哪个端口、跑 CPU 还是 GPU，填完自动生成 `.env` 和 `docker-compose.yml` 并拉起服务。以后升级也只要在安装目录敲一句 `./install.sh --upgrade`。

如果你习惯在绿联 UGOS Pro、极空间或群晖的图形界面里操作，不用敲命令，直接用 **Docker Compose 项目** 导入更直观。以绿联为例，打开 Docker 应用，点「项目 → 创建」，项目名填 `trailsnap`，在配置框里贴入下面的模板：

![绿联 Docker 创建项目](https://blog.siyuan.ink/static/img/475fbf126835985ec53754d39cc343f5.ugos.webp)

*绿联 UGOS Pro 的 Docker 项目创建页：建好存放目录后直接填入 Compose 配置。*

整份模板里，你真正要改的只有两三行：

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
      - /你的照片文件夹真实路径:/app/Photos
    environment:
      - TZ=Asia/Shanghai
      - DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/trailsnap
      - RAILWAY_DB_URL=postgresql://trailsnap:trailsnap@postgres:5432/railway
      - AI_API_URL=http://ai:8001
      - TRAILSNAP_ROOT_PATH=/api
      # 换成这台 NAS 的局域网 IP，方便手机 App 自动发现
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

注意看端口设计：虽然跑了数据库、后端、AI 和前端四个容器，但对外只开了 `frontend` 的 **`3180`** 这一个端口。网页浏览、手机 App 连服务器、还有命令行 CLI 全走 `http://<NAS_IP>:3180`，数据库和 AI 端口只走容器内部网络，不会直接暴露在局域网里。万一 `3180` 被别的容器占了，改成 `"13180:80"` 就行，同时把上面 `TRAILSNAP_PUBLIC_URL` 里的 IP 和端口一起对齐。

![容器启动后快速访问](https://blog.siyuan.ink/static/img/63612fde8784682f094da232a19b4d28.ugos-start.webp)

*四个容器拉起后，点 `frontend` 容器旁的快速访问或浏览器输入 `http://NAS_IP:3180` 就能进页面。*

---

## 二、单目录、多目录和 `:ro` 只读权限怎么写？

挂载路径这行是最容易写岔的地方，记住一句话就够了：**冒号左边归 NAS 管，冒号右边归容器看。**

### 1. 照片集中在同一个总目录下
比如绿联默认的用户相册路径通常是 `/home/用户名/Photos`，写成：

```yaml
volumes:
  - ./data:/app/data
  - /home/用户名/Photos:/app/Photos
```

### 2. 照片散在好几个不同的共享文件夹里
很多人把手机备份、相机原片、无人机素材放在不同的存储池或共享目录里。这时候别东挂一个 `/app/Photos1`、西挂一个 `/app/Photos2`，统一挂到 `/app/Photos/` 的子目录下面最省心：

```yaml
volumes:
  - ./data:/app/data
  - /真实路径1/旅行原片:/app/Photos/旅行
  - /真实路径2/无人机素材:/app/Photos/航拍
  - /真实路径3/家人手机备份:/app/Photos/家庭
```

这样容器启动后，你进网页的「设置 → 照片文件夹」添加外部图库时，填一个 `/app/Photos` 就能把三个目录一口气扫进来；如果你只想先扫某一年或者某一个子目录，填 `/app/Photos/旅行` 也可以。

### 3. 要不要加 `:ro` 只读锁？
如果你对存量老照片的安全要求极高，只希望行影集读取原图做时间轴、人物识别、以文搜图和足迹统计，完全不想让容器有任何修改原文件的可能，直接在末尾加上 `:ro`：

```yaml
  - /真实路径/家庭老照片:/app/Photos:ro
```

把边界说清楚：挂成 `:ro` 只读之后，扫描、分类、搜图、看 RAW 原片全都不受影响；但网页里的彻底删除文件、工具箱里的「整理文件夹」「批量修改文件名」「写入元数据」这些需要改动硬盘原文件的操作会不可用。你可以给十年前的老照片挂 `:ro` 只读，给待整理的近期导出目录留读写权限，两边互不耽误。

---

## 三、填了路径却扫不到图？先查这两处

第一次配外部图库时，如果点了扫描但照片数是 0，十有八九卡在这两个小坑上：

第一，**网页里填错成了宿主机路径**。比如你在 Compose 里写了 `/vol1/1000/Photos:/app/Photos`，进了行影集的「设置 → 照片文件夹」，输入框里应该填容器看到的 `/app/Photos`，而不是 `/vol1/1000/Photos`。容器里根本没有 `/vol1` 这个目录。

第二，**NAS 共享文件夹没给 Docker 读权限**。打开 NAS 的 Docker 管理面板，点进 `server` 容器的「终端 / 控制台」，敲一句 `ls -la /app/Photos`。如果里面是空的或者报 Permission denied，回到 NAS 的共享文件夹权限设置里，把对应目录的读取权限勾给 Docker 服务或对应 PUID 用户，重启一下容器就通了。

---

## 四、附赠：早期用 Docker 装在飞牛上的，能直接转 `.fpk` 吗？

顺手提一句很多飞牛老用户关心的问题。如果你在飞牛出 `.fpk` 安装包之前就已经用 Docker Compose 跑起了行影集，攒了好几万张照片的人脸和票据记录，现在想转成飞牛应用中心原生管理的 `.fpk`，**不需要推倒重扫**。

![飞牛安装包目录与权限设置](https://blog.siyuan.ink/static/img/464cdad8d45ade99a1b1594aa90e9948.06-fnos-install.webp)

*飞牛 `.fpk` 安装向导：同样支持指定已有照片路径，默认开启只读保护。*

从 0.21.0 起（安装包修订 17 及以上，要求旧数据库同为 PostgreSQL 18），支持 **原目录接管**：先 `docker compose stop` 停掉旧容器并备份一份数据目录，在旧目录下新建 `runtime/postgres.env` 和 `runtime/installation.json`，把 `target` 挂载路径写得跟旧 Compose 完全一致，再去应用中心手动上传安装新版 `.fpk`。装好打开直接登原来的账号，相册、人物和原图映射全都在。完整的字段示例在官网的飞牛文档里有现成模板，照着改路径就行。

周末有空的话，不用动你 NAS 里现有的任何一张照片，建个 `trailsnap` 目录把 Compose 跑起来试试。如果觉得这套「不绑架原目录」的设计合你胃口，欢迎去 GitHub 给项目点颗 Star。

**NAS Docker 部署完整文档**：https://trailsnap.cn/docs/guide/docker/
**绿联 NAS 图文指南**：https://trailsnap.cn/docs/guide/docker/ugreen
**飞牛 `.fpk` 安装与 Docker 迁移**：https://trailsnap.cn/docs/guide/fnos
**在线演示站**：https://demo.trailsnap.cn
**GitHub 开源仓库（欢迎点 Star）**：https://github.com/LC044/TrailSnap

*行影集 TrailSnap · 开源私人 AI 相册*
*不动你整理多年的文件夹，只帮照片建好索引。*

---

> 本文作者 司小远，首发于 [程序猿日常](https://blog.siyuan.ink/post/66)，行影集官网博客同步收录。
