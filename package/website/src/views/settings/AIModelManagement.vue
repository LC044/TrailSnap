<template>
  <section class="ts-settings-page">
    <SettingsPageHeader :title="group === 'llm' ? '大模型与文案' : '本地识别模型'" :description="group === 'llm' ? '大模型连接、提示词、自动文案与本地多模态模型' : 'AI 服务地址、人脸与文字识别模型、人物分组参数'">
      <template #actions>
        <button
          :disabled="loading"
          class="ts-button ts-button-secondary"
          @click="loadModels()"
        >{{ loading ? '刷新中…' : '刷新状态' }}</button>
      </template>
    </SettingsPageHeader>

    <BasicSettings v-if="group === 'local'" category="service" embedded />
    <DesktopAIRuntime v-if="group === 'local'" />
    <BasicSettings v-if="group === 'local'" category="recognition" embedded />

    <section v-if="group === 'llm'" class="space-y-4" aria-label="大模型连接与文案生成">
      <LLMSettings />
      <LLMUsagePanel />
      <BasicSettings v-if="userStore.userInfo?.is_superuser" category="captions" embedded />
    </section>

    <div v-if="maintenance" role="status" aria-live="polite" class="rounded-xl border border-primary-500/30 bg-primary-500/5 p-5">
      <p class="font-medium text-primary-600 dark:text-primary-500">行影集正在准备更新</p>
      <p class="mt-1 text-sm text-gray-600 dark:text-gray-300">
        {{ preparingModels.length ? '正在等待模型下载完成，再继续维护。模型按顺序下载，较大的模型可能需要较长时间。' : '正在等待当前任务结束或切换运行环境，请稍候。' }}
        照片分析暂时等待，维护完成后自动继续。此页面会自动刷新。
      </p>
    </div>

    <div v-if="errorMessage" class="rounded-xl border border-amber-200 bg-amber-50 p-5 dark:border-amber-900 dark:bg-amber-950/30">
      <p class="font-medium text-amber-800 dark:text-amber-300">暂时无法连接 AI 模型服务</p>
      <p class="mt-1 break-words text-sm text-amber-700 dark:text-amber-400">{{ errorMessage }}</p>
      <button
        class="mt-4 rounded-lg bg-primary-500 px-4 py-2 text-sm text-white hover:bg-primary-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
        @click="loadModels()"
      >重试</button>
    </div>

    <template v-else>
      <div v-if="taskCards.length" class="grid gap-4 xl:grid-cols-2">
        <article
          v-for="card in taskCards"
          :key="card.task"
          class="flex flex-col ts-surface ts-settings-panel"
        >
          <div class="flex items-center justify-between gap-3">
            <h3 class="font-semibold text-gray-800 dark:text-gray-100">{{ card.info.name || taskLabels[card.task] || card.task }}</h3>
            <span class="shrink-0 rounded-full px-2 py-0.5 text-xs" :class="statusClasses[card.model.status] || statusClasses.pending">
              {{ card.model.downloadState === 'queued' ? '排队等待下载' : statusLabels[card.model.status] || card.model.status }}
            </span>
          </div>

          <p v-if="card.task === 'photo_vlm'" class="mt-2 text-xs text-gray-500 dark:text-gray-400">
            首次启动按 AI 服务所在设备的性能选择模型。手动切换后保留你的选择。
          </p>
          <div class="mt-4 rounded-lg border border-primary-500/30 bg-primary-500/5 p-3">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-medium text-gray-800 dark:text-gray-100">{{ card.model.name }}</span>
              <span v-if="card.info.selected === card.info.recommended" class="rounded-full bg-primary-500 px-2 py-0.5 text-xs text-white">推荐</span>
              <span v-if="card.model.choiceLabel" class="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-600 dark:bg-gray-700 dark:text-gray-300">{{ card.model.choiceLabel }}</span>
            </div>
            <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">{{ card.model.choiceHint || card.model.description }}</p>
          </div>

          <div
            v-if="card.pendingModel"
            class="mt-3 rounded-lg border p-3 text-sm"
            :class="card.pendingModel.status === 'failed'
              ? 'border-red-300 bg-red-50 text-red-600 dark:border-red-900 dark:bg-red-950/30 dark:text-red-400'
              : 'border-primary-500/30 bg-primary-500/5 text-primary-600 dark:text-primary-500'"
          >
            <template v-if="card.pendingModel.status === 'failed'">
              {{ card.pendingModel.name }} 准备失败，当前模型仍可继续使用。展开其他选择后可重试。
              <span v-if="card.pendingModel.error" class="mt-1 block break-words text-xs">{{ card.pendingModel.error }}</span>
            </template>
            <template v-else>
              正在准备 {{ card.pendingModel.name }}，下载完成并校验通过后会自动切换；当前模型继续可用。
            </template>
          </div>

          <div v-if="card.info.available.length > 1" class="mt-3">
            <button
              class="text-sm text-primary-600 hover:text-primary-700 dark:text-primary-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
              @click="toggleChoices(card.task)"
            >{{ expandedTasks.has(card.task) ? '收起其他选择' : '查看其他选择' }}</button>
            <div v-if="expandedTasks.has(card.task)" class="mt-3 grid gap-2">
              <button
                v-for="model in card.options"
                :key="model.id"
                :disabled="maintenance || switchingTask === card.task || model.id === card.info.selected || (model.id === card.info.pending && model.status !== 'failed')"
                class="rounded-lg border p-3 text-left transition disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
                :class="model.id === card.info.selected
                  ? 'border-primary-500 bg-primary-500/5'
                  : 'border-gray-200 bg-white hover:border-primary-500/50 dark:border-gray-700 dark:bg-gray-900'"
                @click="selectModel(card.task, model.id)"
              >
                <div class="flex flex-wrap items-center gap-2">
                  <span class="font-medium text-gray-800 dark:text-gray-100">{{ model.name }}</span>
                  <span v-if="model.id === card.info.recommended" class="rounded-full bg-primary-500 px-2 py-0.5 text-xs text-white">推荐</span>
                  <span v-if="model.choiceLabel" class="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-600 dark:bg-gray-700 dark:text-gray-300">{{ model.choiceLabel }}</span>
                  <span v-if="model.id === card.info.selected" class="text-xs text-primary-600 dark:text-primary-500">当前使用</span>
                  <span v-else-if="model.id === card.info.pending" class="text-xs text-primary-600 dark:text-primary-500">准备中</span>
                  <span v-else-if="card.task === 'embedding' && model.status !== 'ready'" class="text-xs text-gray-500 dark:text-gray-400">点击下载，完成后可切换</span>
                </div>
                <p class="mt-1 text-xs text-gray-500 dark:text-gray-400">{{ model.choiceHint || model.description }}</p>
                <p class="mt-1 text-xs text-gray-400 dark:text-gray-500">{{ formatBytes(model.downloadSize) }} · 建议内存 {{ formatMemory(model.requirements?.memoryMB) }}</p>
              </button>
            </div>
          </div>

          <div class="mt-4 min-w-0 flex-1">
            <p class="text-sm text-gray-500 dark:text-gray-400">{{ card.model.description }}</p>
            <div v-if="card.model.tags?.length" class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="tag in card.model.tags" :key="tag" class="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-500 dark:bg-gray-700 dark:text-gray-400">{{ tag }}</span>
            </div>
            <div class="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-400 dark:text-gray-500">
              <span>大小 {{ formatBytes(card.model.downloadSize) }}</span>
              <span v-if="card.model.status === 'downloading' && card.model.downloadedBytes > 0">已下载 {{ formatBytes(card.model.downloadedBytes) }}（总大小为估算值）</span>
              <span>建议内存 {{ card.model.requirements?.memoryMB || '—' }} MB</span>
            </div>
            <p v-if="card.model.error" class="mt-3 break-words text-xs text-red-600 dark:text-red-400">{{ card.model.error }}</p>
          </div>

          <div class="mt-4 flex flex-wrap gap-2">
            <button
              v-if="card.model.status !== 'ready'"
              :disabled="maintenance || card.model.status === 'downloading' || activeModel === card.model.id"
              class="rounded-lg bg-primary-500 px-4 py-2 text-sm text-white hover:bg-primary-600 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
              @click="downloadModel(card.model.id)"
            >{{ card.model.downloadState === 'queued' ? '排队等待下载' : card.model.status === 'downloading' ? '下载中…' : card.model.status === 'failed' ? '重试下载' : '下载' }}</button>
            <button
              v-if="card.model.status === 'ready' && card.model.canDelete"
              :disabled="maintenance || activeModel === card.model.id"
              class="rounded-lg border border-red-300 px-4 py-2 text-sm text-red-600 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-red-800 dark:text-red-400 dark:hover:bg-red-950/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
              @click="deleteModel(card.model.id)"
            >删除模型</button>
          </div>
        </article>
      </div>

      <div v-if="!taskCards.length && !loading && !maintenance" class="rounded-xl border border-gray-200 bg-white p-6 text-center text-sm text-gray-500 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400">
        暂无可用模型
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import SettingsPageHeader from '@/components/ui/SettingsPageHeader.vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { settingsApi } from '@/api/settings'
import BasicSettings from './BasicSettings.vue'
import { useUserStore } from '@/stores/user'
import LLMSettings from './LLMSettings.vue'
import DesktopAIRuntime from './DesktopAIRuntime.vue'
import LLMUsagePanel from './LLMUsagePanel.vue'

type TaskSelection = { name: string; selected: string; pending?: string; recommended: string; available: string[] }

const props = withDefaults(defineProps<{ group?: 'local' | 'llm' }>(), { group: 'local' })
const userStore = useUserStore()
const models = ref<any[]>([])
const tasks = ref<Record<string, TaskSelection>>({})
const loading = ref(false)
const errorMessage = ref('')
const maintenance = ref(false)
const preparingModels = computed(() => models.value.filter(model => model.status === 'downloading'))
const activeModel = ref('')
const switchingTask = ref('')
const expandedTasks = ref(new Set<string>())
let pollTimer: number | undefined
let requestPending = false
let disposed = false

const taskLabels: Record<string, string> = {
  ocr: '文字识别',
  face: '人脸识别',
  classification: '图片智能分类',
  embedding: '语义向量与搜索',
  ticket: '票据识别',
  photo_vlm: '照片描述与旁白',
  photo_score: '照片评分',
  llm: '本地多模态 LLM',
}
const statusLabels: Record<string, string> = {
  pending: '等待下载',
  downloading: '下载中',
  ready: '已就绪',
  failed: '下载失败',
}
const statusClasses: Record<string, string> = {
  pending: 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300',
  downloading: 'bg-primary-500/10 text-primary-600 dark:text-primary-500',
  ready: 'bg-primary-500/10 text-primary-600 dark:text-primary-500',
  failed: 'bg-red-50 text-red-600 dark:bg-red-950/30 dark:text-red-400',
}
const formatBytes = (value?: number) => {
  if (!value) return '大小未知'
  const mb = value / 1024 / 1024
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb.toFixed(0)} MB`
}
const formatMemory = (value?: number) => value ? (value >= 1024 ? `${(value / 1024).toFixed(1)} GB` : `${value} MB`) : '未知'
const modelById = (id: string) => models.value.find(model => model.id === id)
const taskCards = computed(() => Object.entries(tasks.value)
  .filter(([task]) => (props.group === 'llm') === ['llm', 'photo_vlm', 'photo_score'].includes(task))
  .map(([task, info]) => ({
    task,
    info,
    model: modelById(info.selected),
    pendingModel: info.pending ? modelById(info.pending) : undefined,
    options: info.available
      .map(modelById)
      .filter(Boolean)
      .sort((a: any, b: any) => Number(b.id === info.recommended) - Number(a.id === info.recommended)),
  }))
  .filter((card): card is typeof card & { model: any } => Boolean(card.model)))

function toggleChoices(task: string) {
  const next = new Set(expandedTasks.value)
  next.has(task) ? next.delete(task) : next.add(task)
  expandedTasks.value = next
}

function updatePolling() {
  const downloading = maintenance.value || models.value.some(model => model.status === 'downloading')
  if (downloading && !pollTimer) pollTimer = window.setInterval(() => void loadModels(true), 1500)
  if (!downloading && pollTimer) {
    window.clearInterval(pollTimer)
    pollTimer = undefined
  }
}

async function loadModels(silent = false) {
  if (requestPending || disposed) return
  requestPending = true
  if (!silent) loading.value = true
  try {
    const result: any = await settingsApi.getAIModels()
    if (disposed) return
    maintenance.value = result.maintenance === true
    models.value = (result.models || []).filter((model: any) => model.available !== false)
    const visibleIds = new Set(models.value.map(model => model.id))
    tasks.value = Object.fromEntries(
      Object.entries(result.tasks || {}).map(([task, info]: [string, any]) => [
        task,
        { ...info, available: (info.available || []).filter((id: string) => visibleIds.has(id)) },
      ]),
    )
    errorMessage.value = ''
    updatePolling()
  } catch (error: any) {
    if (disposed) return
    const detail = error.response?.data?.msg || error.response?.data?.detail || error.message || 'AI 模型服务不可用'
    maintenance.value = String(detail).includes('正在准备更新')
    errorMessage.value = maintenance.value ? '' : detail
    if (maintenance.value) updatePolling()
    else if (pollTimer) {
      window.clearInterval(pollTimer)
      pollTimer = undefined
    }
  } finally {
    requestPending = false
    if (!silent) loading.value = false
  }
}

async function downloadModel(id: string) {
  activeModel.value = id
  try {
    await settingsApi.downloadAIModel(id)
    ElMessage.success('模型下载任务已启动')
    await loadModels(true)
  } catch (error: any) {
    ElMessage.error(error.message || String(error))
  } finally {
    activeModel.value = ''
  }
}

async function deleteModel(id: string) {
  try {
    await ElMessageBox.confirm('删除本地模型文件？需要时可再次下载，已有照片分析结果不会被删除。', '删除 AI 模型', {
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    activeModel.value = id
    const result: any = await settingsApi.deleteAIModel(id)
    const switchedNames = [...new Set(
      Object.values(result.switched || {}).map(modelId => modelById(String(modelId))?.name || String(modelId)),
    )]
    ElMessage.success(switchedNames.length
      ? `模型已删除，已切换到 ${switchedNames.join('、')}`
      : '模型文件已删除')
    await loadModels(true)
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(error.message || String(error))
  } finally {
    activeModel.value = ''
  }
}

async function selectModel(task: string, model: string) {
  if (!model || model === tasks.value[task]?.selected) return
  switchingTask.value = task
  try {
    if (task === 'embedding') {
      if (modelById(model)?.status !== 'ready') {
        await downloadModel(model)
        return
      }
      await ElMessageBox.confirm(
        '切换后需要重新执行全部照片的 embedding 任务，确保图片与分类描述采用同一个模型。系统会自动添加图片特征重建任务，处理完成后更新 CLIP 分类。处理期间搜索结果可能不完整或不准确。',
        '切换图片特征模型',
        { confirmButtonText: '切换并重新处理', cancelButtonText: '取消', type: 'warning' },
      )
    }
    const result: any = await settingsApi.selectAIModel(task, model)
    ElMessage.success(result.rebuildTaskId
      ? '模型已切换，已添加图片特征重新处理任务'
      : result.status === 'downloading'
      ? '已开始下载，准备完成后会自动切换，当前模型不受影响'
      : `${taskLabels[task] || task}模型已切换`)
    await loadModels(true)
  } catch (error: any) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(error.message || String(error))
    await loadModels(true)
  } finally {
    switchingTask.value = ''
  }
}

onMounted(() => void loadModels())
onUnmounted(() => {
  disposed = true
  if (pollTimer) window.clearInterval(pollTimer)
})
</script>
