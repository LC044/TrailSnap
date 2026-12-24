<template>
  <StorySlide
    :chapter-index="3"
    chapter-code="04"
    eyebrow="拍照日历 · 这一年拿起手机记录的日子"
    wide
    :bg-photo="heroBg"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-3.5 lg:gap-5 items-center">
      <!-- Left 7 Cols: 365-Day Darkroom Amber Starfire Contact Sheet -->
      <div class="lg:col-span-7 space-y-2.5 sm:space-y-3">
        <div class="story-reveal space-y-1" style="--reveal-delay: 80ms">
          <div class="flex flex-wrap items-center gap-2">
            <span class="ar-seal text-xs">全年有 {{ report.rhythm.activeDays }} 天拍了照</span>
            <span
              v-if="report.rhythm.longestStreakDays > 1"
              class="ar-serif text-xs px-2.5 py-0.5 rounded bg-amber-500/15 text-amber-800 dark:text-amber-200 border border-amber-500/30"
            >
              最长连续 {{ report.rhythm.longestStreakDays }} 天都在拍
            </span>
          </div>
          <h2 class="ar-serif text-xl sm:text-3xl font-bold text-gray-900 dark:text-white leading-snug">
            {{ report.rhythm.peakMonth }} 月是你拍照最多的一个月，全年 {{ report.rhythm.coveragePct }}% 的日子都有记录
          </h2>
        </div>

        <!-- Darkroom Contact Sheet Ember Matrix (Each month clearly boxed so counts never collide!) -->
        <div
          class="story-reveal p-3 sm:p-4 rounded-2xl bg-[#161412] text-[#F5EFE4] border border-amber-500/25 shadow-xl"
          style="--reveal-delay: 160ms"
        >
          <div class="flex items-center justify-between text-[11px] ar-serif text-amber-300/85 mb-2">
            <span>{{ report.year }} 全年拍照日历</span>
            <span>拍得最多：{{ report.rhythm.peakMonth }}月 ({{ peakDisplayCount.toLocaleString() }}张)</span>
          </div>
          <div class="grid grid-cols-4 sm:grid-cols-6 gap-2 sm:gap-2.5">
            <div
              v-for="m in calendarMonths"
              :key="m.month"
              class="space-y-1 p-1.5 rounded-lg bg-white/5 dark:bg-white/5 border border-white/5"
            >
              <div class="flex items-center justify-between text-[9px] ar-mono">
                <span :class="m.month === report.rhythm.peakMonth ? 'text-amber-300 font-bold' : 'text-gray-300 dark:text-gray-300'">
                  {{ m.month }}月
                </span>
                <span class="text-[8px] text-amber-200/70">{{ m.count }}</span>
              </div>
              <div class="grid grid-cols-7 gap-[2px]">
                <span
                  v-for="cell in m.cells"
                  :key="cell.key"
                  class="w-1.5 h-1.5 rounded-full"
                  :class="emberClass(cell.level, cell.empty)"
                  :title="cell.empty ? '' : `${cell.date}: ${cell.count} 张`"
                />
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Right 5 Cols: INTERACTIVE PHOTO REVEAL CARD (Compact height on <lg so zero clipping!) -->
      <div class="lg:col-span-5 story-reveal" style="--reveal-delay: 240ms">
        <div class="ar-polaroid relative !p-2.5 !pb-3.5 sm:!p-3 sm:!pb-5">
          <div class="flex items-center justify-between text-[11px] ar-serif text-[#6E655C] mb-1.5">
            <span>最长有 {{ report.rhythm.longestGapDays }} 天没拍照</span>
            <span>{{ developed ? '已揭晓 ✓' : '点击照片查看' }}</span>
          </div>

          <button
            type="button"
            data-testid="develop-gap-photo-btn"
            class="group relative w-full aspect-[16/9] lg:aspect-[4/3] max-h-[165px] lg:max-h-[230px] overflow-hidden bg-[#181614] block text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"
            @click="developed = true"
          >
            <img
              v-if="comebackPhoto"
              :src="resolveStoryMedia(comebackPhoto.previewUrl)"
              alt="重新拿起相机的第一张照片"
              class="w-full h-full object-cover transition-all duration-1000 ease-out"
              :class="developed ? 'grayscale-0 blur-0 opacity-100 scale-100' : 'grayscale contrast-150 blur-md opacity-45 scale-110'"
              loading="lazy"
            />
            <div
              v-if="!developed"
              class="absolute inset-0 flex flex-col items-center justify-center text-center p-3 bg-black/40 backdrop-blur-[2px]"
            >
              <span class="px-3 py-1 rounded-full bg-amber-400/20 border border-amber-300/60 text-amber-200 text-xs ar-serif tracking-wider animate-pulse">
                ✨ 点击看看这天的照片
              </span>
              <span class="mt-1.5 text-[11px] text-gray-200 dark:text-gray-200 ar-serif">
                时隔 {{ report.rhythm.longestGapDays }} 天重新拿起手机拍下的第一幕
              </span>
            </div>
            <div v-else-if="comebackPhoto" class="absolute bottom-2 right-2.5 ar-date-burn text-xs">
              {{ comebackPhoto.dateLabel }}
            </div>
          </button>

          <div class="mt-2 space-y-0.5">
            <div v-if="gapPeriodLabel" class="text-[11px] ar-serif text-[#7C5A38] font-bold">
              {{ gapPeriodLabel }} · 没拍照的这段日子
            </div>
            <p class="ar-serif text-xs text-[#231F1C] leading-relaxed">
              {{ developed
                ? `这 ${report.rhythm.longestGapDays} 天你没有拍过照片，大概正忙着工作或专心生活，直到这一幕让你重新拿起了手机。`
                : '生活总有忙起来顾不上拍照的时候。点击上方照片，看看是什么画面让你重新按下了快门。' }}
            </p>
          </div>
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { formatChineseMonthDay, resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const developed = ref(false)
const comebackPhoto = computed(() => props.report.rhythm.comebackPhoto || props.report.overview.coverPhotos[0])
const heroBg = computed(() => (comebackPhoto.value ? resolveStoryMedia(comebackPhoto.value.previewUrl) : null))

const gapPeriodLabel = computed(() => {
  const s = formatChineseMonthDay(props.report.rhythm.gapStart)
  const e = formatChineseMonthDay(props.report.rhythm.gapEnd)
  return s && e ? `${s} — ${e}` : ''
})

const calendarMonths = computed(() => {
  const year = props.report.year
  const map = new Map<string, { count: number; level: number }>()
  for (const item of props.report.rhythm.dailyHeatmap) {
    map.set(item.date, { count: item.count, level: item.level })
  }
  const monthTotals = new Map<number, number>()
  for (const ms of props.report.rhythm.monthlyCounts) {
    monthTotals.set(ms.month, ms.cameraCount > 0 ? ms.cameraCount : ms.totalCount)
  }

  return Array.from({ length: 12 }, (_, mIdx) => {
    const month = mIdx + 1
    const firstDayWeek = new Date(year, mIdx, 1).getDay()
    const daysInMonth = new Date(year, mIdx + 1, 0).getDate()
    const cells: Array<{ key: string; empty: boolean; date: string; count: number; level: number }> = []
    for (let i = 0; i < firstDayWeek; i++) {
      cells.push({ key: `e-${month}-${i}`, empty: true, date: '', count: 0, level: 0 })
    }
    for (let d = 1; d <= daysInMonth; d++) {
      const dateStr = `${year}-${String(month).padStart(2, '0')}-${String(d).padStart(2, '0')}`
      const hit = map.get(dateStr)
      cells.push({ key: dateStr, empty: false, date: dateStr, count: hit?.count ?? 0, level: hit?.level ?? 0 })
    }
    return { month, count: monthTotals.get(month) ?? 0, cells }
  })
})

const peakDisplayCount = computed(() =>
  calendarMonths.value.find(m => m.month === props.report.rhythm.peakMonth)?.count || props.report.rhythm.peakMonthCount,
)

function emberClass(level: number, empty: boolean): string {
  if (empty) return 'invisible'
  if (level >= 4) return 'bg-amber-300 shadow-[0_0_5px_#FCD34D] scale-125'
  if (level === 3) return 'bg-amber-400/90'
  if (level === 2) return 'bg-amber-500/65'
  if (level === 1) return 'bg-amber-600/45'
  return 'bg-white/10 dark:bg-white/10'
}
</script>
