<template>
  <div
    ref="root"
    data-testid="photo-ocr-overlay"
    class="photo-ocr-overlay absolute inset-0 z-20 pointer-events-none"
    @click.stop
  >
    <!-- Explicit OCR mode polygon outlines (aligned to object-contain bitmap) -->
    <svg
      v-if="revealAll && size.width > 0 && size.height > 0"
      :viewBox="`0 0 ${size.width} ${size.height}`"
      class="absolute inset-0 w-full h-full pointer-events-none"
      aria-hidden="true"
    >
      <polygon
        v-for="item in positionedItems"
        :key="`poly-${item.id}`"
        :points="item.svgPoints"
        class="photo-ocr-polygon transition-colors"
        :class="highlightedId === item.id ? 'is-highlighted' : ''"
      />
    </svg>

    <!-- Transparent selectable Live Text layer -->
    <div
      ref="textLayerRef"
      data-testid="photo-ocr-text-layer"
      class="photo-ocr-layer absolute inset-0"
      :class="{ 'is-selecting': isSelecting, 'is-revealed': revealAll }"
      aria-label="图片中的可选文字"
    >
      <template v-for="(item, index) in positionedItems" :key="item.id">
        <span
          data-ocr-selectable=""
          :data-ocr-id="item.id"
          class="photo-ocr-span"
          :class="{ 'is-highlighted': revealAll && highlightedId === item.id }"
          :style="item.style"
          @mousedown="handleSpanMouseDown(item, $event)"
          @click.stop="handleSpanClick(item)"
          @dblclick.stop="handleSpanDoubleClick($event)"
        >{{ item.text }}</span><span
          v-if="index < positionedItems.length - 1"
          class="photo-ocr-sep"
          :style="item.sepStyle"
          aria-hidden="true"
        >{{ item.sameLineNext ? ' ' : '\n' }}</span>
      </template>
    </div>

    <!-- Floating selection action pill (counter-scaled by 1 / zoom) -->
    <Transition name="ocr-pill-fade">
      <div
        v-if="selectedText && !isSelecting && toolbarAnchor"
        data-ocr-action=""
        data-testid="photo-ocr-copy-bar"
        class="photo-ocr-copy-bar absolute z-30 pointer-events-auto flex items-center gap-1 px-1.5 py-1 rounded-full"
        :style="toolbarStyle"
        role="toolbar"
        aria-label="文字复制操作"
        @mousedown.prevent.stop
        @click.stop
        @dblclick.stop
      >
        <button
          type="button"
          data-testid="photo-ocr-copy-btn"
          class="photo-ocr-action-btn is-primary"
          @mousedown.prevent.stop
          @click.stop="copySelectedText"
        >
          <Check v-if="justCopied" class="w-3.5 h-3.5 shrink-0" />
          <Copy v-else class="w-3.5 h-3.5 shrink-0" />
          <span>{{ justCopied ? '已复制' : '复制' }}</span>
        </button>
        <button
          v-if="canSelectAll"
          type="button"
          data-testid="photo-ocr-select-all-btn"
          class="photo-ocr-action-btn"
          @mousedown.prevent.stop
          @click.stop="selectAllText"
        >
          <span>全选</span>
        </button>
      </div>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useResizeObserver } from '@vueuse/core'
import { Check, Copy } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import type { OCRRecord } from '@/api/ocr'
import { copyTextToClipboard } from '@/utils/clipboard'
import {
  formatOCRRecordsText,
  layoutOCRRecords,
  normalizeSelectedOCRText,
  type OCRPositionedBox,
} from '@/utils/photoOCR'

const props = withDefaults(defineProps<{
  records: OCRRecord[]
  imageElement: HTMLImageElement | null
  loaded: boolean
  zoom: number
  revealAll?: boolean
  highlightedId?: number | null
}>(), {
  revealAll: false,
  highlightedId: null,
})

const emit = defineEmits<{
  (e: 'select-record', record: OCRRecord): void
  (e: 'selection-change', hasSelection: boolean): void
}>()

const root = ref<HTMLElement | null>(null)
const textLayerRef = ref<HTMLElement | null>(null)
const size = ref({ width: 0, height: 0 })
const isSelecting = ref(false)
const selectedText = ref('')
const justCopied = ref(false)
const toolbarAnchor = ref<{ x: number; y: number; placeBelow: boolean } | null>(null)

let copyResetTimer: ReturnType<typeof setTimeout> | null = null
let selectionRafId: number | null = null

const measure = () => {
  size.value = {
    width: root.value?.clientWidth || 0,
    height: root.value?.clientHeight || 0,
  }
}

useResizeObserver(root, measure)
watch(() => [props.imageElement, props.loaded, props.records.length], measure, {
  flush: 'post',
  immediate: true,
})

interface RenderOCRItem extends OCRPositionedBox {
  style: Record<string, string>
  sepStyle: Record<string, string>
}

const positionedItems = computed<RenderOCRItem[]>(() => {
  const image = props.imageElement
  if (!image || !props.loaded || !props.records.length) return []
  const boxes = layoutOCRRecords(
    props.records,
    size.value.width,
    size.value.height,
    image.naturalWidth,
    image.naturalHeight,
  )
  return boxes.map(box => {
    const style: Record<string, string> = box.vertical
      ? {
          left: `${box.x}px`,
          top: `${box.y}px`,
          width: `${box.width}px`,
          height: `${box.rawSize}px`,
          fontSize: `${box.fontSize}px`,
          lineHeight: `${box.width}px`,
          writingMode: 'vertical-rl',
          transform: `scaleY(${box.scaleFactor})`,
        }
      : {
          left: `${box.x}px`,
          top: `${box.y}px`,
          width: `${box.rawSize}px`,
          height: `${box.height}px`,
          fontSize: `${box.fontSize}px`,
          lineHeight: `${box.height}px`,
          transform: `${box.angleDeg ? `rotate(${box.angleDeg}deg) ` : ''}scaleX(${box.scaleFactor})`,
        }

    return {
      ...box,
      style,
      sepStyle: {
        left: `${box.bounds.right}px`,
        top: `${box.bounds.top}px`,
      },
    }
  })
})

const fullFormattedText = computed(() => formatOCRRecordsText(positionedItems.value))

const canSelectAll = computed(() =>
  positionedItems.value.length > 1
  && !!fullFormattedText.value
  && selectedText.value !== fullFormattedText.value,
)

const toolbarStyle = computed(() => {
  const anchor = toolbarAnchor.value
  if (!anchor) return {}
  const invZoom = 1 / Math.max(props.zoom || 1, 0.25)
  const yTranslate = anchor.placeBelow ? '0%' : '-100%'
  return {
    left: `${anchor.x}px`,
    top: `${anchor.y}px`,
    transform: `translate(-50%, ${yTranslate}) scale(${invZoom})`,
    transformOrigin: anchor.placeBelow ? 'top center' : 'bottom center',
  }
})

const isSelectionInsideLayer = (sel: Selection | null): sel is Selection => {
  const layer = textLayerRef.value
  if (!sel || sel.rangeCount === 0 || !layer) return false
  const { anchorNode, focusNode } = sel
  return Boolean((anchorNode && layer.contains(anchorNode)) || (focusNode && layer.contains(focusNode)))
}

const syncSelectionState = () => {
  selectionRafId = null
  if (typeof window === 'undefined') return
  const sel = window.getSelection()
  const rootEl = root.value

  if (!sel || sel.isCollapsed || !rootEl || !isSelectionInsideLayer(sel)) {
    if (selectedText.value) {
      selectedText.value = ''
      toolbarAnchor.value = null
      justCopied.value = false
      emit('selection-change', false)
    }
    return
  }

  const text = normalizeSelectedOCRText(sel.toString())
  if (!text) {
    if (selectedText.value) {
      selectedText.value = ''
      toolbarAnchor.value = null
      justCopied.value = false
      emit('selection-change', false)
    }
    return
  }

  const range = sel.getRangeAt(0)
  const rangeRect = range.getBoundingClientRect()
  const rootRect = rootEl.getBoundingClientRect()
  const zoom = Math.max(props.zoom || 1, 0.25)
  const scaleX = rootRect.width > 0 && size.value.width > 0 ? rootRect.width / size.value.width : zoom
  const scaleY = rootRect.height > 0 && size.value.height > 0 ? rootRect.height / size.value.height : zoom

  const rawCenterX = (rangeRect.left + rangeRect.width / 2 - rootRect.left) / scaleX
  const padX = Math.min(72 / zoom, Math.max(size.value.width / 2, 1))
  const clampedX = Math.min(Math.max(rawCenterX, padX), Math.max(padX, size.value.width - padX))

  const localTop = (rangeRect.top - rootRect.top) / scaleY
  const localBottom = (rangeRect.bottom - rootRect.top) / scaleY
  const placeBelow = rangeRect.top < 72
  const gap = 8 / zoom

  if (selectedText.value !== text) {
    justCopied.value = false
  }
  const hadSelection = Boolean(selectedText.value)
  selectedText.value = text
  toolbarAnchor.value = {
    x: clampedX,
    y: placeBelow ? localBottom + gap : localTop - gap,
    placeBelow,
  }
  if (!hadSelection) {
    emit('selection-change', true)
  }
}

const scheduleSyncSelection = () => {
  if (typeof window === 'undefined') return
  if (selectionRafId !== null) cancelAnimationFrame(selectionRafId)
  selectionRafId = requestAnimationFrame(syncSelectionState)
}

const handleGlobalMouseUp = () => {
  window.removeEventListener('mouseup', handleGlobalMouseUp)
  isSelecting.value = false
  scheduleSyncSelection()
}

const handleSpanMouseDown = (item: RenderOCRItem, event: MouseEvent) => {
  if (event.button !== 0) return
  isSelecting.value = true
  justCopied.value = false
  if (props.revealAll) {
    emit('select-record', item.record)
  }
  window.addEventListener('mouseup', handleGlobalMouseUp)
}

const handleSpanClick = (item: RenderOCRItem) => {
  if (props.revealAll) {
    emit('select-record', item.record)
  }
  scheduleSyncSelection()
}

const handleSpanDoubleClick = (event: MouseEvent) => {
  const target = event.currentTarget as HTMLElement | null
  const sel = window.getSelection()
  if (target && sel && sel.isCollapsed) {
    const range = document.createRange()
    range.selectNodeContents(target)
    sel.removeAllRanges()
    sel.addRange(range)
  }
  scheduleSyncSelection()
}

const markCopiedFeedback = () => {
  justCopied.value = true
  if (copyResetTimer) clearTimeout(copyResetTimer)
  copyResetTimer = setTimeout(() => {
    justCopied.value = false
    copyResetTimer = null
  }, 1600)
}

const copySelectedText = async (): Promise<boolean> => {
  const text = selectedText.value || normalizeSelectedOCRText(window.getSelection()?.toString() || '')
  if (!text) return false
  const ok = await copyTextToClipboard(text)
  if (ok) {
    markCopiedFeedback()
    ElMessage.success('已复制文字')
  } else {
    ElMessage.warning('复制失败，请使用 Ctrl+C 复制')
  }
  return ok
}

const selectAllText = () => {
  const layer = textLayerRef.value
  const sel = window.getSelection()
  if (!layer || !sel || !positionedItems.value.length) return
  const range = document.createRange()
  range.selectNodeContents(layer)
  sel.removeAllRanges()
  sel.addRange(range)
  justCopied.value = false
  syncSelectionState()
}

const clearSelection = (): boolean => {
  const had = Boolean(selectedText.value)
  if (typeof window !== 'undefined') {
    const sel = window.getSelection()
    if (isSelectionInsideLayer(sel)) {
      sel.removeAllRanges()
    }
  }
  if (selectedText.value) {
    selectedText.value = ''
    toolbarAnchor.value = null
    justCopied.value = false
    emit('selection-change', false)
  }
  return had
}

const handleNativeCopy = (event: ClipboardEvent) => {
  const sel = window.getSelection()
  if (!isSelectionInsideLayer(sel) || sel.isCollapsed) return
  const text = normalizeSelectedOCRText(sel.toString())
  if (!text) return
  if (event.clipboardData) {
    event.clipboardData.setData('text/plain', text)
    event.preventDefault()
  }
  markCopiedFeedback()
  ElMessage.success('已复制文字')
}

watch(() => props.zoom, () => {
  if (selectedText.value) scheduleSyncSelection()
})

watch(() => props.records, () => {
  clearSelection()
})

onMounted(() => {
  document.addEventListener('selectionchange', scheduleSyncSelection)
  document.addEventListener('copy', handleNativeCopy)
})

onBeforeUnmount(() => {
  document.removeEventListener('selectionchange', scheduleSyncSelection)
  document.removeEventListener('copy', handleNativeCopy)
  window.removeEventListener('mouseup', handleGlobalMouseUp)
  if (copyResetTimer) clearTimeout(copyResetTimer)
  if (selectionRafId !== null) cancelAnimationFrame(selectionRafId)
})

defineExpose({
  hasSelection: () => Boolean(selectedText.value),
  clearSelection,
  selectAllText,
  copySelectedText,
})
</script>

<style scoped>
.photo-ocr-layer {
  pointer-events: none;
  user-select: none;
  -webkit-user-select: none;
}

.photo-ocr-layer.is-selecting {
  pointer-events: auto;
  user-select: text;
  -webkit-user-select: text;
  cursor: text;
}

.photo-ocr-span {
  position: absolute;
  transform-origin: 0 0;
  white-space: pre;
  color: transparent;
  -webkit-text-fill-color: transparent;
  cursor: text;
  pointer-events: auto;
  user-select: text;
  -webkit-user-select: text;
  border-radius: 3px;
  transition: background-color 140ms ease, box-shadow 140ms ease;
}

.photo-ocr-layer:not(.is-selecting) .photo-ocr-span:hover {
  background-color: rgba(var(--theme-rgb, 14, 165, 233), 0.14);
  box-shadow: 0 0 0 1px rgba(var(--theme-rgb, 14, 165, 233), 0.35);
}

.photo-ocr-span.is-highlighted {
  background-color: rgba(var(--theme-rgb, 14, 165, 233), 0.22);
}

.photo-ocr-span::selection {
  background-color: rgba(var(--theme-rgb, 14, 165, 233), 0.38);
  color: transparent;
  -webkit-text-fill-color: transparent;
}

.photo-ocr-sep {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  white-space: pre;
  font-size: 1px;
  line-height: 1px;
  color: transparent;
  -webkit-text-fill-color: transparent;
  pointer-events: none;
  user-select: text;
  -webkit-user-select: text;
}

.photo-ocr-sep::selection {
  background: transparent;
  color: transparent;
}

.photo-ocr-polygon {
  fill: rgba(var(--theme-rgb, 14, 165, 233), 0.06);
  stroke: rgba(var(--theme-rgb, 14, 165, 233), 0.72);
  stroke-width: 1.5;
  vector-effect: non-scaling-stroke;
}

.photo-ocr-polygon.is-highlighted {
  fill: rgba(var(--theme-rgb, 14, 165, 233), 0.24);
  stroke: var(--theme-primary, #0ea5e9);
  stroke-width: 2;
}

.photo-ocr-copy-bar {
  background: var(--ts-glass-panel);
  border: 1px solid var(--ts-glass-border);
  box-shadow: var(--ts-shadow-floating);
  backdrop-filter: blur(var(--ts-glass-blur-panel)) saturate(var(--ts-glass-saturation));
  -webkit-backdrop-filter: blur(var(--ts-glass-blur-panel)) saturate(var(--ts-glass-saturation));
  color: var(--ts-color-text);
  white-space: nowrap;
}

.photo-ocr-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 10px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  color: var(--ts-color-text);
  background: transparent;
  border: none;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}

.photo-ocr-action-btn:hover {
  background: var(--ts-color-surface-muted);
}

.photo-ocr-action-btn.is-primary {
  background: var(--ts-journal-action, var(--theme-primary));
  color: #ffffff;
}

.photo-ocr-action-btn.is-primary:hover {
  background: var(--ts-journal-action-hover, var(--theme-primary));
}

.photo-ocr-action-btn:focus-visible {
  outline: 2px solid var(--theme-primary);
  outline-offset: 2px;
}

.ocr-pill-fade-enter-active,
.ocr-pill-fade-leave-active {
  transition: opacity 140ms ease;
}

.ocr-pill-fade-enter-from,
.ocr-pill-fade-leave-to {
  opacity: 0;
}
</style>
