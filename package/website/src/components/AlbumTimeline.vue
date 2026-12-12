<template>
  <div
    ref="containerRef"
    data-testid="album-timeline"
    class="lm-scrubber fixed right-0 z-40 select-none touch-none transition-opacity duration-200"
    :class="isMobile
      ? ['top-0 h-[100dvh] max-h-none w-5 cursor-ns-resize', mobileVisible || mobileDragging ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none']
      : 'right-2.5 top-1/2 h-[min(78vh,680px)] w-28 -translate-y-1/2 cursor-pointer opacity-100'"
    @mousemove="handleMouseMove"
    @mouseleave="handleMouseLeave"
    @touchstart="handleTouchStart"
    @touchmove="handleTouchMove"
    @touchend="handleTouchEnd"
    @click="handleItemClick"
  >
    <!-- 桌面端：GPU 合成器驱动的 Leica 磁吸时间尺（零 VDOM 重绘、零布局重排） -->
    <template v-if="!isMobile">
      <div class="absolute bottom-4 right-2 top-4 w-px rounded-full bg-[var(--ts-color-border)] opacity-70" />
      <div
        v-for="(tick, idx) in desktopTicks"
        :key="tick.item.key"
        class="group absolute right-2 flex h-5 -translate-y-1/2 items-center justify-end"
        :style="{ top: tick.top }"
      >
        <span
          v-if="tick.showYear"
          :ref="(el) => setYearEl(idx, el as HTMLElement | null)"
          class="lm-tick-year absolute right-8 whitespace-nowrap font-mono text-[11px] font-bold tracking-tight"
          :class="tick.isActiveYear ? 'text-primary-500' : 'text-[var(--ts-color-text-tertiary)]'"
        >{{ tick.item.year || '未知' }}</span>
        <span
          :ref="(el) => setTickEl(idx, el as HTMLElement | null)"
          class="lm-tick-bar block h-[2px] w-6 origin-right rounded-full"
          :class="[
            tick.isActive
              ? 'is-active !bg-primary-500 shadow-primary-500/50 shadow-sm'
              : tick.item.isYearStart
                ? 'is-year bg-[var(--ts-color-text-tertiary)]'
                : 'bg-[var(--ts-color-border)]',
          ]"
        />
      </div>
    </template>

    <!--
      移动端：磨砂时间滑块。时间轨只占屏幕最右侧 20px（w-5），滚动后显示期间
      不再拦截靠近右边缘的滚动和点按；滑块本身保持完整触控尺寸，向左伸出时间轨。
      .ts-liquid-glass 自带 position: relative 并覆盖了 absolute，导致 right-[-2px] 失效：
      滑块按文档流排在 56px 时间轨内、离右边缘约 10px（无右边框的一侧悬空），时间轨收窄后
      更会被推出屏幕。用 !absolute 恢复设计意图：滑块贴住屏幕右边缘（伸出 2px）。
    -->
    <div
      v-if="isMobile"
      data-testid="mobile-timeline-thumb"
      class="ts-liquid-glass !absolute right-[-2px] top-0 flex h-14 w-11 flex-col items-center justify-center gap-0.5 rounded-l-2xl rounded-r-md border-r-0 text-[var(--ts-color-text)] will-change-transform"
      :class="mobileDragging ? 'scale-105 shadow-xl' : 'transition-transform duration-150'"
      :style="{ transform: `translate3d(0, ${mobileThumbTop}px, 0)` }"
      aria-label="拖动浏览照片日期"
    >
      <ChevronUp class="h-4 w-4 stroke-[2.6]" aria-hidden="true" />
      <span class="h-1 w-1 rounded-full bg-primary-500" aria-hidden="true" />
      <ChevronDown class="h-4 w-4 stroke-[2.6]" aria-hidden="true" />
    </div>

    <!-- 桌面端磁吸游标针（纯 translate3d 移动，不触发 layout） -->
    <div
      v-show="!isMobile && isHovering"
      class="pointer-events-none absolute right-2 top-0 z-50 h-[1.5px] w-9 bg-primary-500 shadow-primary-500/50 shadow-sm will-change-transform"
      :style="{ transform: `translate3d(0, ${pointerTop}px, 0)` }"
    >
      <div class="absolute right-0 top-1/2 h-2 w-2 -translate-y-1/2 rounded-full bg-primary-500 ring-2 ring-white dark:ring-gray-900" />
    </div>
  </div>

  <teleport to="body">
    <div
      v-show="(isHovering || mobileDragging) && hoveredDate"
      class="lm-scrubber-loupe pointer-events-none fixed top-0 z-[9999] whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-semibold shadow-xl will-change-transform"
      :style="tooltipStyle"
    >
      <span class="lm-scrubber-dot" aria-hidden="true" />
      <span class="lm-num">{{ hoveredDate }}</span>
    </div>
  </teleport>
</template>

<script setup lang="ts">
import { computed, onBeforeUpdate, onMounted, onUnmounted, ref, watch } from 'vue'
import { ChevronDown, ChevronUp } from 'lucide-vue-next'
import type { TimelineItem as ApiTimelineItem } from '@/types/album'
import { compareTimelineYearsDesc } from '@/utils/photoTimeline'

const props = defineProps<{ items: ApiTimelineItem[]; activeDate: string }>()
const emit = defineEmits<{ (event: 'select', date: string, behavior?: ScrollBehavior): void }>()

interface PeriodItem {
  key: string
  year: number
  month: number
  day?: number
  dateStr: string
  isYearStart: boolean
}

const containerRef = ref<HTMLElement | null>(null)
const containerHeight = ref(0)
const hoveredDate = ref<string | null>(null)
const isHovering = ref(false)
const pointerTop = ref(0)
const tooltipTop = ref(0)
const isMobile = ref(typeof window !== 'undefined' && window.innerWidth < 768)
const mobileVisible = ref(false)
const mobileDragging = ref(false)
let mobileHideTimer: ReturnType<typeof setTimeout> | null = null
let scrollElement: HTMLElement | Window | null = null
let resizeObserver: ResizeObserver | null = null
let rafId: number | null = null
let lastMobileIndex = -1

// 直接持有刻度 DOM 引用，用 rAF + scaleX 更新磁吸波浪，完全绕过 Vue 响应式与布局重排
const tickEls = new Map<number, HTMLElement>()
const yearEls = new Map<number, HTMLElement>()
const touchedIndices = new Set<number>()

const setTickEl = (idx: number, el: HTMLElement | null) => {
  if (el) tickEls.set(idx, el)
  else tickEls.delete(idx)
}
const setYearEl = (idx: number, el: HTMLElement | null) => {
  if (el) yearEls.set(idx, el)
  else yearEls.delete(idx)
}
onBeforeUpdate(() => {
  tickEls.clear()
  yearEls.clear()
})

const activeParts = computed(() => {
  if (props.activeDate === '时间未知') return { year: 0, month: 0, day: 0 }
  const match = props.activeDate?.match(/(\d{4})(?:年|-)(\d{1,2})(?:月|-)?(\d{1,2})?/)
  return {
    year: match ? Number(match[1]) : null,
    month: match ? Number(match[2]) : null,
    day: match?.[3] ? Number(match[3]) : null,
  }
})

// 仅在原始时间轴数据或端类型变化时计算一次，滚动切换 activeDate 时绝不重新遍历与排序
const sortedPeriods = computed<PeriodItem[]>(() => {
  if (!props.items?.length) return []
  if (isMobile.value) {
    const days = new Map<string, { year: number; month: number; day: number }>()
    props.items.forEach((item) => {
      const key = `${item.year}-${item.month}-${item.day}`
      if (!days.has(key)) days.set(key, { year: item.year, month: item.month, day: item.day })
    })
    return Array.from(days.values())
      .sort((a, b) => compareTimelineYearsDesc(a.year, b.year) || b.month - a.month || b.day - a.day)
      .map((item, index, list) => ({
        key: `${item.year}-${item.month}-${item.day}`,
        ...item,
        dateStr: item.year ? `${item.year}-${String(item.month).padStart(2, '0')}-${String(item.day).padStart(2, '0')}` : '时间未知',
        isYearStart: index === 0 || list[index - 1].year !== item.year,
      }))
  }

  const months = new Map<string, { year: number; month: number }>()
  props.items.forEach((item) => {
    const key = `${item.year}-${item.month}`
    if (!months.has(key)) months.set(key, { year: item.year, month: item.month })
  })
  return Array.from(months.values())
    .sort((a, b) => compareTimelineYearsDesc(a.year, b.year) || b.month - a.month)
    .map((item, index, list) => ({
      key: `${item.year}-${item.month}`,
      ...item,
      dateStr: item.year ? `${item.year}年${String(item.month).padStart(2, '0')}月` : '时间未知',
      isYearStart: index === 0 || list[index - 1].year !== item.year,
    }))
})

const isPeriodActive = (item: PeriodItem) => {
  const ap = activeParts.value
  if (ap.year !== item.year || ap.month !== item.month) return false
  return !isMobile.value || ap.day == null || ap.day === item.day
}

const activeItemIndex = computed(() => {
  const index = sortedPeriods.value.findIndex(isPeriodActive)
  return index < 0 ? 0 : index
})

const itemTop = (index: number, count: number) => {
  if (count <= 1) return '50%'
  const ratio = index / (count - 1)
  return `calc(16px + ${ratio * 100}% - ${ratio * 32}px)`
}

// 与 pointerTop 解耦：鼠标移动绝不触发 computed 重算
const desktopTicks = computed(() => {
  const items = sortedPeriods.value
  if (!items.length || isMobile.value) return []
  const height = Math.max(containerHeight.value - 32, 320)
  const capacity = Math.max(12, Math.floor(height / 8))
  const selected = new Set<number>()
  const step = Math.max(1, Math.ceil(items.length / capacity))
  for (let index = 0; index < items.length; index += step) selected.add(index)
  selected.add(items.length - 1)
  const apYear = activeParts.value.year
  items.forEach((item, index) => {
    if (item.isYearStart || (apYear === item.year && activeParts.value.month === item.month)) {
      selected.add(index)
    }
  })

  let lastLabelPosition = -Infinity
  return Array.from(selected).sort((a, b) => a - b).map((index) => {
    const item = items[index]
    const ratio = items.length <= 1 ? 0.5 : index / (items.length - 1)
    const pixelPosition = 16 + ratio * Math.max(1, containerHeight.value - 32)
    const isActiveYear = apYear === item.year
    const isActive = isActiveYear && activeParts.value.month === item.month
    const showYear = item.isYearStart && (isActiveYear || pixelPosition - lastLabelPosition >= 28)
    if (showYear) lastLabelPosition = pixelPosition
    return { item, top: itemTop(index, items.length), pixelPosition, showYear, isActive, isActiveYear }
  })
})

function clearWaveTransforms() {
  for (const idx of touchedIndices) {
    const bar = tickEls.get(idx)
    if (bar) bar.style.transform = ''
    const yr = yearEls.get(idx)
    if (yr) yr.style.transform = ''
  }
  touchedIndices.clear()
}

function paintWaveAt(y: number) {
  const ticks = desktopTicks.value
  const nextTouched = new Set<number>()
  const radius = 52
  for (let i = 0; i < ticks.length; i++) {
    const tick = ticks[i]
    const dist = Math.abs(tick.pixelPosition - y)
    if (dist < radius) {
      const wave = Math.cos((dist / radius) * (Math.PI / 2)) ** 2
      const bar = tickEls.get(i)
      if (bar && !tick.isActive) {
        const base = tick.item.isYearStart ? 0.58 : 0.3
        const scale = Math.min(1.15, base + wave * 0.62)
        bar.style.transform = `scaleX(${scale.toFixed(3)})`
      }
      const yr = yearEls.get(i)
      if (yr) {
        yr.style.transform = `translate3d(${(-wave * 7).toFixed(1)}px, 0, 0)`
      }
      nextTouched.add(i)
    }
  }
  for (const oldIdx of touchedIndices) {
    if (!nextTouched.has(oldIdx)) {
      const bar = tickEls.get(oldIdx)
      if (bar) bar.style.transform = ''
      const yr = yearEls.get(oldIdx)
      if (yr) yr.style.transform = ''
    }
  }
  touchedIndices.clear()
  for (const idx of nextTouched) touchedIndices.add(idx)
}

watch(desktopTicks, () => {
  if (isHovering.value) paintWaveAt(pointerTop.value)
}, { flush: 'post' })

const mobileThumbTop = computed(() => {
  const count = sortedPeriods.value.length
  const ratio = count <= 1 ? 0 : activeItemIndex.value / (count - 1)
  return 8 + ratio * Math.max(1, containerHeight.value - 80)
})

const tooltipStyle = computed(() => ({
  transform: `translate3d(0, ${tooltipTop.value}px, 0)`,
  right: isMobile.value ? '56px' : '116px',
}))

const itemAtClientY = (clientY: number) => {
  const rect = containerRef.value?.getBoundingClientRect()
  const items = sortedPeriods.value
  if (!rect || !items.length) return null
  const padding = isMobile.value ? 8 : 16
  const ratio = Math.max(0, Math.min(1, (clientY - rect.top - padding) / Math.max(1, rect.height - padding * 2)))
  const index = Math.round(ratio * (items.length - 1))
  return { item: items[index], index, rect }
}

const updateDesktopPosition = (clientY: number) => {
  const result = itemAtClientY(clientY)
  if (!result) return
  const y = Math.max(16, Math.min(result.rect.height - 16, clientY - result.rect.top))
  isHovering.value = true
  pointerTop.value = y
  tooltipTop.value = Math.max(12, Math.min(window.innerHeight - 36, clientY - 14))
  if (hoveredDate.value !== result.item.dateStr) {
    hoveredDate.value = result.item.dateStr
  }
  paintWaveAt(y)
}

const updateMobilePosition = (clientY: number, select: boolean) => {
  const result = itemAtClientY(clientY)
  if (!result) return
  hoveredDate.value = result.item.dateStr
  tooltipTop.value = Math.max(12, Math.min(window.innerHeight - 36, clientY - 14))
  if (select && result.index !== lastMobileIndex) {
    lastMobileIndex = result.index
    emit('select', result.item.dateStr, 'auto')
  }
}

const handleItemClick = (event: MouseEvent) => {
  if (isMobile.value) return
  updateDesktopPosition(event.clientY)
  if (hoveredDate.value) emit('select', hoveredDate.value)
}

const handleMouseMove = (event: MouseEvent) => {
  const y = event.clientY
  if (rafId) return
  rafId = requestAnimationFrame(() => {
    rafId = null
    updateDesktopPosition(y)
  })
}

const handleMouseLeave = () => {
  isHovering.value = false
  hoveredDate.value = null
  if (rafId) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
  clearWaveTransforms()
}

const handleTouchStart = (event: TouchEvent) => {
  event.preventDefault()
  mobileDragging.value = isMobile.value
  lastMobileIndex = -1
  const touch = event.touches[0]
  if (!touch) return
  if (isMobile.value) updateMobilePosition(touch.clientY, true)
  else updateDesktopPosition(touch.clientY)
}

const handleTouchMove = (event: TouchEvent) => {
  event.preventDefault()
  const clientY = event.touches[0]?.clientY
  if (clientY == null || rafId) return
  rafId = requestAnimationFrame(() => {
    rafId = null
    if (isMobile.value) updateMobilePosition(clientY, true)
    else updateDesktopPosition(clientY)
  })
}

const handleTouchEnd = (event: TouchEvent) => {
  event.preventDefault()
  if (!isMobile.value && hoveredDate.value) emit('select', hoveredDate.value)
  mobileDragging.value = false
  lastMobileIndex = -1
  window.setTimeout(() => {
    isHovering.value = false
    hoveredDate.value = null
    clearWaveTransforms()
  }, 200)
}

const showMobileTimeline = () => {
  if (!isMobile.value || mobileDragging.value) return
  mobileVisible.value = true
  if (mobileHideTimer) clearTimeout(mobileHideTimer)
  mobileHideTimer = setTimeout(() => {
    if (!mobileDragging.value) mobileVisible.value = false
  }, 1200)
}

const handleResize = () => {
  isMobile.value = window.innerWidth < 768
  containerHeight.value = containerRef.value?.clientHeight ?? window.innerHeight
}

onMounted(() => {
  handleResize()
  resizeObserver = new ResizeObserver(handleResize)
  if (containerRef.value) resizeObserver.observe(containerRef.value)
  const main = document.querySelector<HTMLElement>('main')
  scrollElement = main && getComputedStyle(main).overflowY === 'auto' ? main : window
  scrollElement.addEventListener('scroll', showMobileTimeline, { passive: true })
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  if (rafId) cancelAnimationFrame(rafId)
  if (mobileHideTimer) clearTimeout(mobileHideTimer)
  resizeObserver?.disconnect()
  scrollElement?.removeEventListener('scroll', showMobileTimeline)
  window.removeEventListener('resize', handleResize)
})
</script>

<style scoped>
.lm-tick-bar {
  transform: scaleX(0.3);
  transition: transform 90ms ease-out, background-color 150ms ease;
  will-change: transform;
}
.lm-tick-bar.is-year {
  transform: scaleX(0.58);
}
.lm-tick-bar.is-active {
  transform: scaleX(0.95);
  height: 3px;
}
.lm-tick-year {
  transition: transform 90ms ease-out, color 150ms ease;
}

.lm-scrubber-loupe {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border: 1px solid var(--ts-color-border);
  background: var(--ts-color-surface-raised);
  color: var(--ts-color-text);
  box-shadow: var(--ts-shadow-floating);
}
.lm-scrubber-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--theme-primary);
}
</style>
