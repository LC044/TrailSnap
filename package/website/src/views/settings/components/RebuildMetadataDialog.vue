<template>
  <ResponsiveDialog
    :model-value="modelValue"
    title="重建元数据"
    description="重新读取照片文件并更新拍摄信息、位置和地址"
    max-width="32rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <fieldset class="space-y-3" :disabled="loading">
      <legend class="sr-only">选择要重建元数据的照片范围</legend>
      <label
        class="flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition-colors"
        :class="filter === 'empty_address'
          ? 'border-primary-500 bg-primary-500/5 dark:border-primary-400'
          : 'border-gray-200 bg-white hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-800 dark:hover:bg-gray-700/40'"
      >
        <input v-model="filter" type="radio" value="empty_address" class="mt-1 shrink-0 accent-[var(--theme-primary)]" :disabled="loading" />
        <span class="min-w-0">
          <span class="block text-sm font-medium">仅地址为空的照片</span>
          <span class="ts-muted mt-1 block text-xs leading-5">只重新提取当前地址为空的照片，适合在补充离线地图数据后修复缺失地址，避免处理整个图库。</span>
        </span>
      </label>
      <label
        class="flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition-colors"
        :class="filter === 'all'
          ? 'border-primary-500 bg-primary-500/5 dark:border-primary-400'
          : 'border-gray-200 bg-white hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-800 dark:hover:bg-gray-700/40'"
      >
        <input v-model="filter" type="radio" value="all" class="mt-1 shrink-0 accent-[var(--theme-primary)]" :disabled="loading" />
        <span class="min-w-0">
          <span class="block text-sm font-medium">全部照片</span>
          <span class="ts-muted mt-1 block text-xs leading-5">重新提取所有照片的元数据，照片较多时耗时较长。</span>
        </span>
      </label>
    </fieldset>
    <template #footer>
      <div class="flex justify-end gap-3">
        <button type="button" class="ts-button ts-button-secondary" :disabled="loading" @click="emit('update:modelValue', false)">取消</button>
        <button type="button" class="ts-button ts-button-primary" :disabled="loading" @click="confirm">{{ loading ? '正在启动…' : '开始重建' }}</button>
      </div>
    </template>
  </ResponsiveDialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import ResponsiveDialog from '@/components/ui/ResponsiveDialog.vue'

type MetadataRebuildFilter = 'all' | 'empty_address'

const props = defineProps<{ modelValue: boolean; loading?: boolean }>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  confirm: [filter: MetadataRebuildFilter]
}>()

const filter = ref<MetadataRebuildFilter>('empty_address')

watch(() => props.modelValue, (open) => {
  if (open) filter.value = 'empty_address'
})

const confirm = () => {
  if (props.loading) return
  emit('confirm', filter.value)
}
</script>
