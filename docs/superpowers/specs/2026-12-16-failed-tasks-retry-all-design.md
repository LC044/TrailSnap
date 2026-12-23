# 失败任务弹窗增加「全部重试」按钮

## 背景与目标

在设置页后台任务（`/settings#tasks`）中，点击失败数量会打开 `FailedTasksDialog`。当前弹窗顶部只显示“N 个失败任务”，每条记录各自带“重试”按钮，失败数量较多时只能逐条点击。

目标：在弹窗顶部“N 个失败任务”右侧增加一个“全部重试”按钮，一次将当前处理类型的全部失败任务重新入队。

## 现状

- 弹窗由 `package/website/src/components/FailedTasksDialog.vue` 实现，接收 `category` 与 `title`，通过 `tasksApi.listTasks('failed', props.category, 1000)` 加载列表，顶部计数位于一个普通 `<p>`。
- 单条重试调用 `tasksApi.retryTask(task.id)`；重试成功后从列表移除该条并 `emit('retried')`。
- 后端已存在 `POST /api/tasks/retry-all-failed?types=...`（按 `types` 过滤失败任务，全部重置为待处理并逐条推送 `task.retry`），前端已有 `tasksApi.retryAllFailedTasks(types)`，任务分类菜单中的“重试失败任务”已在使用。

## 方案

仅修改 `FailedTasksDialog.vue`，复用现有接口，不改后端：

- 顶部改为横向布局：左侧仍显示“N 个失败任务（最多显示 1000 条）”，右侧放主按钮“全部重试”，带 `RotateCw` 图标，加载时显示“重试中…”并禁用。窄屏允许换行，按钮保持可点区域；在移动端与现有操作按钮一样保证足够高度。
- 点击后调用 `tasksApi.retryAllFailedTasks([props.category])`。成功后清空当前弹窗列表、`emit('retried')` 让任务总览刷新，并提示“已重试 N 个失败任务”。失败时提示“重试失败，请稍后再试”，保留列表。
- 批量重试进行中同时禁用单条“重试/忽略”操作，避免并发状态冲突。
- 不弹二次确认（与单条重试、分类菜单重试保持一致）；不跨分类重试；不新增删除/忽略全部入口。
- 复用现有 `ts-button`、`ts-button-primary`、lucide 图标与 `RotateCw`，不硬编码颜色。

## 验收

1. 打开“失败任务”弹窗，顶部计数右侧可见“全部重试”按钮（明暗主题下样式与现有主按钮一致）。
2. 点击后调用 `/api/tasks/retry-all-failed?types=<category>`，成功后列表清空、提示实际重试数量，后台任务总览刷新。
3. 请求进行中按钮显示“重试中…”并禁用；请求失败时给出错误提示且列表保留。
4. 移动端窄屏下标题与按钮不重叠，按钮可正常点击。
