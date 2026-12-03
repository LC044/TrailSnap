---
title: "把私人相册接进 Claude Code 和终端：用命令行查图，顺手把 Token 账算明白"
description: "通过最小权限 ts_ 令牌将行影集接入 Claude Code、trailsnap-cli 与内置 Streamable HTTP MCP 服务，不交出登录密码即可在终端检索照片并提交待确认整理方案，同时在设置中查看近 7/30/90 天 Token 用量与缓存明细。"
date: "2026-12-03"
updated: "2026-12-03"
author: "司小远"
image: "https://blog.siyuan.ink/static/img/3b61724ac53c77c11e2aba535c8a1d74.07-claude-code-cli-cover.webp"
source: "https://blog.siyuan.ink/post/70"
---
# 把私人相册接进 Claude Code 和终端：用命令行查图，顺手把 Token 账算明白

![文章封面：把私人相册接进 Claude Code 和终端：用命令行查图，顺手把 Token 账算明白](https://blog.siyuan.ink/static/img/3b61724ac53c77c11e2aba535c8a1d74.07-claude-code-cli-cover.webp)

*—— 发一张只读或「仅提方案」的 `ts_` 令牌给终端 Agent，查照片、排旅行手记，后台还能看清近 90 天烧了多少 Token*

如果平时写代码习惯开着终端和 Claude Code、Cursor、OpenClaw 这类 AI Agent，翻相册其实也不必每次都切回浏览器点鼠标。行影集（TrailSnap）官方提供了 `trailsnap-cli` 命令行工具、配套 Skill 和内置的 Streamable HTTP MCP 服务，配合最小权限令牌与 0.21.1 新增的 Token 用量统计面板，在终端里对话查图既顺手又安全。


习惯待在命令行里干活的人，看什么数据都想敲一行命令调出来。

你的相册里躺着好几年的旅行地点、拍摄时间、人物标签、火车票里程和画面质量分——这本来就是一座结构非常规整的个人数据库。如果能直接在 Claude Code 或者终端里问它两句，让它挑照片、拉时间线、拼一页旅行回顾，比人肉翻几十页瀑布流快太多了。

但把私人相册接给外部 AI 工具之前，得先解决两个顾虑：**怎么防它手滑删改我的相册？接了大模型之后 Token 会不会不知不觉烧超标？**

行影集把这两道阀门都提前做好了。

---

## 一、不交出登录密码，只给 Agent 发一张最小权限令牌

把外部工具连进私有相册，最忌讳直接把管理员密码或者完整的账号登录态交出去。

打开行影集的 **「设置 → 外部工具授权 → 新增令牌」**，填个名字和过期时间，输一次当前登录密码核验身份，就能生成一串以 `ts_` 开头的独立 Agent Token。

给这张令牌勾选权限时，按你打算让它干的事挑最小范围就行：

- 只让它查照片、翻模糊回忆线索，勾一个 **`photos:read`** 就够用；
- 需要看相册列表或人物时间线，再勾上 **`albums:read`** 和 **`people:read`**；
- 想让外部 Agent 帮你把零散照片整理成册，勾上 **`albums:propose`**（提出相册方案）。

重点在这最后一项：哪怕给了 `albums:propose` 权限，**外部 Agent 也不能跳过你直接改动或删除现有相册**。它只能生成一份 7 天内有效的「待确认方案」，等你回到行影集界面里亲眼核对没问题、点下确认，改动才会真正落库。

---

## 二、两条接入路子：命令行 CLI + Skill，或者直连内置 MCP

拿到 `ts_` 令牌后，不管你是电脑桌面版还是 NAS Docker 部署，统一走前端那一个访问地址（比如局域网 `http://192.168.1.10:3180`），不用去容器里额外开后端或数据库端口。

### 路线 1：装 `trailsnap-cli` 和 Skill（适合 Claude Code、Cursor、OpenClaw）

如果你装了 Node.js 或 Python，两条命令就能把 CLI 工具和配套 Skill 装好：

```bash
# 用 npm 或 pip 装命令行工具（二选一）
npm install -g trailsnap-cli
# pip install trailsnap-cli

# 安装官方 Skill
npx skills add lc044/trailsnap -y -g

# 填入你的行影集地址和 ts_ 令牌
trailsnap config set --url http://192.168.1.10:3180 --token ts_你的令牌
```

要是连这三行都懒得自己敲，直接把下面这段话丢给你的 Claude Code 或其他 Agent，它会按官方安装指引自己配完并验通：

```text
帮我安装 trailsnap-cli 和 skill：https://trailsnap.cn/install.md
我的 TrailSnap 地址是 http://192.168.1.10:3180
我的 token 是 ts_你的令牌
```

配通之后，你自己敲命令能按城市、景区、相机型号、值得回忆评分（`memory_score`）或画面质量分（`quality_score`）直接拉数据：

```bash
trailsnap photos list --city 西安市 --order_by memory_score --limit 5
```

![终端运行 CLI 输出](https://blog.siyuan.ink/static/img/4026ef5e526aa9ff6e055414aadc3d87.01-cli-output.webp)

*终端里直接跑 `trailsnap-cli` 拉取结构化相册记录。*

也可以直接用自然语言使唤 Claude Code：「查一下我去年国庆去了哪些城市，挑评分最高的照片帮我排一页 HTML 格式的旅行手记。」

![AI 生成的旅行日记](https://blog.siyuan.ink/static/img/481958e9b5c316cdcd2920f99d9c1dbd.10-travel-diary.webp)

*结合相册里的真实地点、时间线与照片生成的旅行日记页面。*

### 路线 2：直连内置的 Streamable HTTP MCP 服务

如果你手头的客户端原生支持 MCP（Model Context Protocol），连 CLI 都不用装。行影集服务端已经内置了 MCP 接口，地址就在统一入口后面的 `/api/mcp/`（注意保留末尾斜杠）：

```json
{
  "mcpServers": {
    "trailsnap": {
      "type": "http",
      "url": "http://192.168.1.10:3180/api/mcp/",
      "headers": {
        "Authorization": "Bearer ts_你的令牌"
      }
    }
  }
}
```

保存重启客户端，六个工具直接就位：按多维条件搜图的 `search_photos`、查相册和人物的 `list_albums` 与 `list_people`、拉人物事件时间线的 `get_person_timeline`、靠模糊记忆线索找老照片的「回忆侦探」`investigate_memory`，以及提交待确认整理计划的 `propose_album_organization`。全程不接触你的数据库原表，也不暴露硬盘原始物理路径。

---

## 三、大模型烧了多少 Token？打开面板看 7 / 30 / 90 天明细

除了从外部用 Claude Code 调相册，行影集内部也有不少地方能调用大模型——比如批量生成图片视觉描述、AI 对话搜图、写朋友圈备选文案、生成人生章节日记和记忆随笔。

以前接了在线大模型 API 跑批量任务，心里总没底：跑这一千张图到底吃了多少输入 Token？Prompt 缓存有没有生效？

0.21.1 在设置里专门加了一块 **「Token 用量」统计面板**：

- 右上角支持切换 **近 7 天、近 30 天、近 90 天** 三个观察窗口；
- 顶部四张数字卡直接汇总 **`输入 Token`、`输出 Token`、`缓存命中 Token`、`完成请求`**；
- 底下的明细表按 **具体模型**（标明是桌面端内置模型还是你配的外部 API 连接）和 **五类用途**（`智能分析`、`AI 对话`、`朋友圈文案`、`章节日记`、`记忆`）逐行拆开。

哪怕你在 0.21.1 开了高并发批量视觉分析，也能随时回设置页刷一下这张表，哪项功能耗量高、哪家接口缓存命中率划算，账面清清楚楚。

行影集从服务端、前端、本地 AI 推理到 CLI 和 MCP 全部按 AGPL-3.0 协议开源在 GitHub 上。如果你正好也喜欢折腾本地自托管工具和 AI Agent 工作流，欢迎去仓库点颗 Star 支持一下，或者提个 Issue 聊聊你还想给相册接上什么趁手的新命令。

**GitHub 开源仓库（欢迎点 Star）**：https://github.com/LC044/TrailSnap
**Claude Code 接入指南**：https://trailsnap.cn/docs/guide/agent/claudecode
**MCP 配置文档**：https://trailsnap.cn/docs/guide/agent/mcp
**TrailSnap CLI 命令手册**：https://trailsnap.cn/docs/guide/agent/trailsnap-cli
**在线演示站**：https://demo.trailsnap.cn

*行影集 TrailSnap · 开源私人 AI 相册*
*网页给家人慢慢翻，终端留给自己痛快查。*

---

> 本文作者 司小远，首发于 [程序猿日常](https://blog.siyuan.ink/post/70)，行影集官网博客同步收录。
