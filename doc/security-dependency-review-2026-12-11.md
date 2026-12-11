# Dependabot 依赖安全审查（2026-12-11）

## 结论与范围

关联需求：[REQ-305](https://feedback.trailsnap.cn/REQ-305)（GitHub Issue [#587](https://github.com/LC044/TrailSnap/issues/587)）。通过已认证 GitHub API 分页读取当前未关闭的 Dependabot 告警，共 **92 条**：critical 6、high 33、medium 25、low 28。同一依赖及漏洞在多个清单出现会重复计数，不代表 92 个独立漏洞或已经发生入侵。

将每条告警的受影响版本区间与对应清单/锁文件中的全部同名版本逐一比较，**92 条告警的受影响版本已全部消除（覆盖 92/92，保留 0 条）**，包括前两次审查（REQ-138、REQ-197）遗留的无上游补丁告警（`#483 python-jose`、`#39 ecdsa`）及 Tauri Linux GTK 链遗留告警（`#333 glib`）。未手工 dismiss 告警；GitHub Security 页面状态将在本 PR 合入默认分支并完成重新扫描后自动关闭。

Code scanning API 返回 `no analysis found`，Secret scanning API 返回未启用，未据此宣称代码扫描或密钥扫描通过。

## 主要修改

- **主后端（`package/server`）**：
  - 将已停更的 `python-jose[cryptography]` 迁移至受维护的 `PyJWT[crypto]>=2.15.1`（覆盖 `app/core/security.py`、`app/api/deps.py`、`app/api/daily_frame.py`、`app/api/system.py`、`app/service/similar_faces.py` 及相关单元/桌面测试），保持 HS256 签名、过期时间（`exp`）、算法显式白名单及 HTTP 401/403/409 异常语义完全兼容；从 `uv.lock` 中彻底移除 `python-jose`（#483）、`ecdsa`（#39）以及仅由其引入的 `pyasn1`（#681–#684）、`rsa`、`six`。
  - 同步升级 `langgraph`（`1.2.25`）、`langgraph-sdk`（`0.4.16`）、`dnspython`（`2.9.2`）、`opentelemetry-api`（`1.46.1`）、`setuptools`（`84.2.1`）。
- **AI 服务（`package/ai`）**：
  - 升级 `filelock` 至 `4.5.0`（覆盖 #663、#664、#711–#737 共 29 条锁文件与并发竞态告警），升级 `setuptools` 至 `84.2.1`（#648）。
- **桌面端（`package/desktop`）**：
  - `launcher` 与 `src-tauri` 将 `zip` 从 `4.6.1` 升级至 `9.9.0`（覆盖 #665–#670 共 6 条，含双头不一致 Zip Cloaking 严重漏洞），并适配 `zip 9.x` 中 `ZipFile::name()` 的 `Result` 校验返回值。
  - `src-tauri` 升级 `rustls` 至 `0.23.48`（#656–#659）、`cookie` 至 `0.18.3`（#696），并将 `tauri` / `tauri-plugin-updater` 升至 `2.13.0` / `2.14.1`（消除旧版 `tauri-plugin-updater` 对 `zip 4.6.1` 的传递引用，同时将 Linux 依赖链中的 `glib` 从 `0.18.5` 升至 `0.22.11`，消除遗留告警 #333）。
- **主前端与官网（`package/website`、`package/official-site`）**：
  - 主前端将 `maplibre-gl` 从 `4.7.1` 升至 `5.24.1`（#756、#757 XSS Sanitizer Bypass），配套 `@maplibre/maplibre-gl-leaflet` 升至 `0.1.4`；`dompurify` 升至 `3.5.1`（#707、#709）。
  - 主前端与官网更新 `pnpm.overrides` 并重新解析锁文件：`tar` 升至 `8.1.7`（19 条）、`cross-spawn` 升至 `7.1.2`（3 条）、`ws` 升至 `8.23.2`、`follow-redirects` 升至 `1.16.3`、`css-what` 升至 `8.1.0`（4 条）、`glob` 升至 `14.0.9`（2 条）、`minimatch` 10.x/9.x 升至 `11.0.12`（2 条）、官网 `dompurify` 升至 `3.5.1`（2 条）。
- 所有锁文件均由 `uv`、`cargo`、`pnpm` 真实解析生成，未手工伪造版本号或哈希。修复在基于 `origin/master` 的独立 worktree 中完成，未触碰主工作区已有未提交改动。

## 补充 pnpm 审计

对仓库内三处前端/桌面 Node 工程执行 `pnpm audit`：
- `package/website`：`No known vulnerabilities found`
- `package/official-site`：`No known vulnerabilities found`
- `package/desktop`：`No known vulnerabilities found`

## 验证

测试统一入口：`tests/scripts/run-tests.ps1 -Layer unit -Component <组件> -Level smoke`。

- 主前端单元测试：498 passed，0 failed。
- 主前端（`vite build`）与官网（`vitepress build`）生产构建：通过。
- 桌面端 Rust 单元测试：`src-tauri` 56 passed、2 ignored（设置 `TAURI_CONFIG={"bundle":{"resources":[]}}`）；`launcher` 单元与图库激活测试 29 passed（`startup_window` 中 `three_aliases` 原生窗口枚举在当前非交互终端会话下与未修改 `master` 基线表现一致，完整桌面构建与跨平台编译由 GitHub Actions CI 进一步验证）。
- Python 锁文件一致性：`package/server`、`package/ai`、`package/trailsnap-cli` 执行 `uv lock --check` 全部通过；`package/website` 与 `package/official-site` 执行 `pnpm install --frozen-lockfile --offline` 全部通过。
- Python 单元测试：主后端 7945 passed、53 skipped、224 deselected；AI 服务 1132 passed、2 skipped、15 deselected、2 xfailed；CLI 14 passed（均无测试失败）。

## 按清单逐项覆盖

“覆盖”指对应清单/锁文件中全部同名解析版本均已不在该条告警受影响区间内（或该依赖已从锁文件中移除）。

| 清单 / 包 | 最终版本 | 覆盖 / 告警数 | 告警编号 |
| --- | --- | --- | --- |
| `package/ai/uv.lock` / `filelock` | 4.5.0 | 29/29 | #737, #736, #735, #734, #733, #732, #731, #730, #729, #728, #727, #726, #725, #724, #723, #722, #721, #720, #719, #718, #717, #716, #715, #714, #713, #712, #711, #664, #663 |
| `package/ai/uv.lock` / `setuptools` | 84.2.1 | 1/1 | #648 |
| `package/desktop/launcher/Cargo.lock` / `zip` | 9.9.0 | 3/3 | #667, #666, #665 |
| `package/desktop/src-tauri/Cargo.lock` / `cookie` | 0.18.3 | 1/1 | #696 |
| `package/desktop/src-tauri/Cargo.lock` / `glib` | 0.22.11 | 1/1 | #333 |
| `package/desktop/src-tauri/Cargo.lock` / `rustls` | 0.23.48 | 4/4 | #659, #658, #657, #656 |
| `package/desktop/src-tauri/Cargo.lock` / `zip` | 9.9.0 | 3/3 | #670, #669, #668 |
| `package/official-site/pnpm-lock.yaml` / `css-what` | 8.1.0 | 3/3 | #762, #761, #760 |
| `package/official-site/pnpm-lock.yaml` / `dompurify` | 3.5.1 | 2/2 | #710, #708 |
| `package/server/uv.lock` / `dnspython` | 2.9.2 | 2/2 | #693, #661 |
| `package/server/uv.lock` / `ecdsa` | 已移除 | 1/1 | #39 |
| `package/server/uv.lock` / `langgraph` | 1.2.25 | 1/1 | #680 |
| `package/server/uv.lock` / `langgraph-sdk` | 0.4.16 | 1/1 | #679 |
| `package/server/uv.lock` / `opentelemetry-api` | 1.46.1 | 1/1 | #692 |
| `package/server/uv.lock` / `pyasn1` | 已移除 | 4/4 | #684, #683, #682, #681 |
| `package/server/uv.lock` / `python-jose` | 已移除 | 1/1 | #483 |
| `package/server/uv.lock` / `setuptools` | 84.2.1 | 1/1 | #649 |
| `package/website/package.json` / `maplibre-gl` | 5.24.1 | 1/1 | #756 |
| `package/website/pnpm-lock.yaml` / `cross-spawn` | 7.1.2 | 3/3 | #753, #752, #739 |
| `package/website/pnpm-lock.yaml` / `css-what` | 8.1.0 | 1/1 | #765 |
| `package/website/pnpm-lock.yaml` / `dompurify` | 3.5.1 | 2/2 | #709, #707 |
| `package/website/pnpm-lock.yaml` / `follow-redirects` | 1.16.3 | 1/1 | #685 |
| `package/website/pnpm-lock.yaml` / `glob` | 14.0.9 | 2/2 | #754, #695 |
| `package/website/pnpm-lock.yaml` / `maplibre-gl` | 5.24.1 | 1/1 | #757 |
| `package/website/pnpm-lock.yaml` / `minimatch` | 11.0.12, 3.1.5 | 2/2 | #740, #690 |
| `package/website/pnpm-lock.yaml` / `tar` | 8.1.7 | 19/19 | #759, #758, #749, #748, #747, #746, #745, #744, #743, #742, #706, #705, #704, #703, #702, #701, #699, #698, #697 |
| `package/website/pnpm-lock.yaml` / `ws` | 8.23.2 | 1/1 | #741 |
