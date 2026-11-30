<template>
  <section class="my-4 space-y-3" aria-labelledby="inference-runtime-heading">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 id="inference-runtime-heading" class="text-sm font-medium">当前推理后端</h3>
      <el-button size="small" :loading="loading" @click="refresh">刷新状态</el-button>
    </div>
    <p v-if="error" role="status" class="ts-muted text-sm">{{ error }}</p>
    <p v-else-if="!runtime" role="status" class="ts-muted text-sm">正在读取 AI 服务状态…</p>
    <template v-else>
      <dl class="grid gap-3 text-sm sm:grid-cols-2" aria-live="polite">
        <div>
          <dt class="ts-muted text-xs">识别模型首选后端</dt>
          <dd class="mt-1">{{ backendLabel(runtime.onnx_provider) }}{{ runtime.onnx_device ? ` · ${runtime.onnx_device}` : '' }}</dd>
        </div>
        <div>
          <dt class="ts-muted text-xs">内置大模型 · llama.cpp</dt>
          <dd class="mt-1">{{ llmStatus }}</dd>
        </div>
      </dl>
      <details v-if="sessions.length" class="text-sm">
        <summary class="ts-focus-ring cursor-pointer">已初始化过的模型后端</summary>
        <dl class="mt-2 space-y-2">
          <div v-for="[name, providers] in sessions" :key="name" class="flex flex-wrap justify-between gap-x-4 gap-y-1">
            <dt class="min-w-0 break-all">{{ name }}</dt>
            <dd class="ts-muted">{{ providers.map(backendLabel).join(' → ') }}</dd>
          </div>
        </dl>
      </details>
      <p v-else class="ts-muted text-xs">识别模型首次初始化后会显示会话后端。</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { settingsApi, type AIInferenceRuntime } from '@/api/settings'

const runtime = ref<AIInferenceRuntime | null>(null)
const loading = ref(false)
const error = ref('')
const sessions = computed(() => Object.entries(runtime.value?.sessions ?? {})
  .filter(([, providers]) => providers.length > 0)
  .sort(([a], [b]) => a.localeCompare(b)))

const backendNames: Record<string, string> = {
  CPUExecutionProvider: 'CPU',
  CUDAExecutionProvider: 'CUDA',
  OpenVINOExecutionProvider: 'OpenVINO',
  CoreMLExecutionProvider: 'Core ML',
  default: '自动选择设备',
  cpu: 'CPU',
  cuda: 'CUDA',
  vulkan: 'Vulkan',
  openvino: 'OpenVINO NPU',
}
const backendLabel = (backend: string) => backendNames[backend] ?? backend

const llmStatus = computed(() => {
  const llm = runtime.value?.llm
  if (!llm) return ''
  if (llm.active === 'cpu' && llm.configured === 'vulkan') return 'CPU（Vulkan 回退）'
  return llm.active ? backendLabel(llm.active) : `未运行 · ${backendLabel(llm.configured)}`
})

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    runtime.value = await settingsApi.getAIInferenceRuntime()
  } catch (cause) {
    error.value = cause && typeof cause === 'object' && 'msg' in cause && typeof cause.msg === 'string'
      ? cause.msg
      : '暂时无法读取推理后端状态'
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
</script>
