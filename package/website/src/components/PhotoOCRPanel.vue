<template>
  <div
    v-if="visible"
    class="w-80 flex-shrink-0 bg-white dark:bg-gray-900 border-l border-gray-200 dark:border-gray-800 h-full overflow-y-auto z-[103] shadow-2xl"
    @click.stop
  >
    <div class="p-4 border-b border-gray-100 dark:border-gray-800 flex items-center justify-between sticky top-0 bg-white/95 dark:bg-gray-900/95 backdrop-blur z-10">
        <h3 class="font-bold text-gray-900 dark:text-white">文字识别结果</h3>
        <button @click="$emit('close')" class="p-1.5 rounded-lg bg-gray-100 dark:bg-gray-800 hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-500 dark:text-gray-200">
            <PanelRightClose class="w-4 h-4" />
        </button>
    </div>

    <div v-if="loading" class="p-8 flex justify-center">
        <Loader2 class="w-6 h-6 animate-spin text-primary-500" />
    </div>

    <div v-else-if="records.length === 0" class="p-8 text-center text-gray-400 text-sm">
        <ScanText class="w-8 h-8 mx-auto mb-2 opacity-50" />
        <p>暂无识别结果</p>
    </div>

    <div v-else class="p-4">
            <div
            v-for="rec in records"
            :key="rec.id"
            class="text-sm bg-gray-50 dark:bg-gray-800 cursor-pointer hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors mb-2 rounded-lg p-2"
            :class="{ 'border-primary-500 ring-1 ring-primary-500 bg-primary-50 dark:bg-primary-900/20': highlightedRecord?.id === rec.id }"
            @click="handleOCRClick(rec)"
        >
            <p class="text-gray-900 dark:text-gray-200 leading-relaxed">{{ rec.text }}</p>
        </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import {
    PanelRightClose,
    Loader2,
    ScanText
} from 'lucide-vue-next'
import type { OCRRecord } from '@/api/ocr'
import { copyTextToClipboard } from '@/utils/clipboard'
import { ElMessage } from 'element-plus'

interface Props {
  visible: boolean
  loading: boolean
  records: OCRRecord[]
  highlightedRecord: OCRRecord | null
}

const props = defineProps<Props>()
const emit = defineEmits(['close', 'click-record'])

const handleOCRClick = async (record: OCRRecord) => {
    emit('click-record', record)

    if (record?.text) {
        const text = record.text.trim()
        if (!text) return ElMessage.warning('无可复制的文本')
        const ok = await copyTextToClipboard(text)
        if (ok) {
            ElMessage.success('复制成功')
        } else {
            ElMessage.warning('复制失败，请手动选中文本复制')
        }
    }
}
</script>
