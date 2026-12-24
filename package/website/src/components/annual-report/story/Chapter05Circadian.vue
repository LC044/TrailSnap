<template>
  <StorySlide
    :chapter-index="4"
    chapter-code="05"
    eyebrow="拍照时间 · 一天当中你最爱记录的时刻"
    wide
    :bg-photo="heroBg"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-center">
      <!-- Left 6 Cols: Astronomical Golden Astrolabe Dial -->
      <div class="lg:col-span-6 flex flex-col items-center justify-center">
        <div
          class="story-reveal relative p-5 rounded-full bg-[#141318] text-[#F5EFE4] border border-amber-400/30 shadow-[0_28px_70px_rgba(0,0,0,0.55)]"
          style="--reveal-delay: 100ms"
        >
          <svg
            viewBox="0 0 320 320"
            class="w-56 h-56 sm:w-72 sm:h-72 overflow-visible"
            role="img"
            aria-label="24小时拍照时间分布"
          >
            <!-- Outer Astrolabe Degree Ring -->
            <circle cx="160" cy="160" r="126" fill="none" stroke="rgba(232,165,88,0.24)" stroke-width="1" />
            <circle cx="160" cy="160" r="95" fill="none" stroke="rgba(232,165,88,0.14)" stroke-dasharray="2 4" stroke-width="1" />
            <circle cx="160" cy="160" r="52" fill="none" stroke="rgba(232,165,88,0.28)" stroke-width="1" />

            <!-- 24 Hour Starlight Beams -->
            <g v-for="bar in radialBars" :key="bar.hour">
              <line
                :x1="bar.x1"
                :y1="bar.y1"
                :x2="bar.x2"
                :y2="bar.y2"
                :stroke="bar.color"
                :stroke-width="selectedHour === bar.hour ? 8 : 5.5"
                stroke-linecap="round"
                class="cursor-pointer transition-all duration-300"
                :opacity="selectedHour === bar.hour ? 1 : 0.78"
                @mouseenter="selectedHour = bar.hour"
                @click="selectedHour = bar.hour"
              />
            </g>

            <!-- Clock Markers cleanly outside r=126 -->
            <text x="160" y="20" text-anchor="middle" fill="#C4B5FD" class="text-[10px] ar-serif">深夜 00:00</text>
            <text x="312" y="163" text-anchor="end" fill="#FDA4AF" class="text-[10px] ar-serif">清晨 06:00</text>
            <text x="160" y="308" text-anchor="middle" fill="#FDE68A" class="text-[10px] ar-serif">中午 12:00</text>
            <text x="8" y="163" text-anchor="start" fill="#F59E0B" class="text-[10px] ar-serif font-bold">傍晚 18:00</text>

            <!-- Center Sundial Core -->
            <circle cx="160" cy="160" r="45" fill="#1C1A21" stroke="rgba(232,165,88,0.45)" stroke-width="1.2" />
            <text x="160" y="155" text-anchor="middle" fill="#FDE68A" class="text-lg font-bold ar-mono">
              {{ String(selectedHour).padStart(2, '0') }}:00
            </text>
            <text x="160" y="173" text-anchor="middle" fill="#D6CFC2" class="text-[10px] ar-serif">
              拍了 {{ activeHourCount }} 张
            </text>
          </svg>
        </div>
      </div>

      <!-- Right 6 Cols: Time Persona & 5 Periods -->
      <div class="lg:col-span-6 space-y-4">
        <div class="story-reveal space-y-2" style="--reveal-delay: 180ms">
          <span class="ar-seal text-xs">{{ report.circadian.timePersona }}</span>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
            每天 <span class="ar-mono text-amber-700 dark:text-amber-300">{{ String(report.circadian.peakHour).padStart(2, '0') }}:00</span> 左右，<br />
            是你最常拿起手机拍照的时间
          </h2>
          <p class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-300 leading-relaxed">
            {{ report.circadian.timePersonaSubtitle }}
          </p>
        </div>

        <!-- 5 Time Period Tabs (Interactive) -->
        <div class="story-reveal flex flex-wrap gap-2" style="--reveal-delay: 260ms">
          <button
            v-for="phase in celestialPhases"
            :key="phase.name"
            type="button"
            class="group px-3.5 py-2 rounded-xl border text-left transition-all"
            :class="activePhaseName === phase.name
              ? 'bg-[#18161A] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#18161A] border-amber-500/60 shadow-lg scale-[1.02]'
              : 'bg-white/75 dark:bg-black/45 text-gray-800 dark:text-gray-200 border-gray-900/10 dark:border-white/15 hover:bg-white dark:hover:bg-black/65'"
            @click="selectedHour = phase.anchorHour"
          >
            <div class="flex items-center gap-1.5">
              <span class="w-2 h-2 rounded-full" :style="{ backgroundColor: phase.color }" />
              <span class="ar-serif text-xs font-bold">{{ phase.name }}</span>
              <span class="ar-mono text-[10px] opacity-70">{{ phase.pct }}%</span>
            </div>
            <div class="ar-mono text-[11px] mt-0.5 opacity-80">{{ phase.count }} 张 · {{ phase.hours }}</div>
          </button>
        </div>

        <p class="story-reveal ar-serif text-xs sm:text-sm italic text-amber-900/85 dark:text-amber-200/85 pt-1" style="--reveal-delay: 340ms">
          “{{ currentPhasePoem }}”
        </p>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const selectedHour = ref<number>(props.report.circadian.peakHour ?? 18)
watch(() => props.report.circadian.peakHour, (v) => {
  selectedHour.value = v ?? 18
})

const heroBg = computed(() => {
  const p = props.report.circadian.latestNightPhoto || props.report.overview.coverPhotos[2]
  return p ? resolveStoryMedia(p.previewUrl) : null
})

const counts = computed(() => {
  const arr = props.report.circadian.hourlyCounts || []
  return arr.length === 24 ? arr : Array.from({ length: 24 }, (_, i) => arr[i] || 0)
})

const activeHourCount = computed(() => counts.value[selectedHour.value] ?? 0)

function colorForHour(h: number): string {
  if (h >= 16 && h <= 18) return '#F59E0B'
  if (h >= 5 && h <= 7) return '#FB7185'
  if (h >= 19 && h <= 22) return '#818CF8'
  if (h === 23 || h <= 4) return '#A78BFA'
  return '#EAB308'
}

const radialBars = computed(() => {
  const maxVal = Math.max(1, ...counts.value)
  const cx = 160
  const cy = 160
  const innerR = 54
  const maxLen = 64

  return counts.value.map((cnt, hour) => {
    const angleDeg = (hour / 24) * 360 - 90
    const rad = (angleDeg * Math.PI) / 180
    const len = cnt > 0 ? Math.max(9, (cnt / maxVal) * maxLen) : 4
    return {
      hour,
      color: colorForHour(hour),
      x1: cx + Math.cos(rad) * innerR,
      y1: cy + Math.sin(rad) * innerR,
      x2: cx + Math.cos(rad) * (innerR + len),
      y2: cy + Math.sin(rad) * (innerR + len),
    }
  })
})

const celestialPhases = computed(() => {
  const c = props.report.circadian
  const total = Math.max(1, c.earlyDawnCount + c.daytimeCount + c.goldenHourCount + c.blueHourNightCount + c.lateNightCount)
  return [
    { name: '清晨', hours: '05—07点', count: c.earlyDawnCount, pct: Math.round((c.earlyDawnCount / total) * 100), color: '#FB7185', anchorHour: 6, poem: '天刚亮不久的清晨，空气干净，街上也还很安静。' },
    { name: '白天', hours: '08—15点', count: c.daytimeCount, pct: Math.round((c.daytimeCount / total) * 100), color: '#EAB308', anchorHour: 13, poem: '光线充足的白天，最适合拍下路上的风景、美食和散步日常。' },
    { name: '傍晚日落', hours: '16—18点', count: c.goldenHourCount, pct: Math.round((c.goldenHourCount / total) * 100), color: '#F59E0B', anchorHour: 17, poem: '太阳快落山的时候光线最柔和，随手一拍都很好看。' },
    { name: '夜晚灯火', hours: '19—22点', count: c.blueHourNightCount, pct: Math.round((c.blueHourNightCount / total) * 100), color: '#818CF8', anchorHour: 20, poem: '忙完一天之后，夜晚的街头、晚餐和灯火最让人放松。' },
    { name: '深夜', hours: '23—04点', count: c.lateNightCount, pct: Math.round((c.lateNightCount / total) * 100), color: '#A78BFA', anchorHour: 1, poem: '这么晚还没睡的时候，拍下的多半是当时舍不得忘掉的瞬间。' },
  ]
})

const activePhaseName = computed(() => {
  const h = selectedHour.value
  if (h >= 5 && h <= 7) return '清晨'
  if (h >= 8 && h <= 15) return '白天'
  if (h >= 16 && h <= 18) return '傍晚日落'
  if (h >= 19 && h <= 22) return '夜晚灯火'
  return '深夜'
})

const currentPhasePoem = computed(() =>
  celestialPhases.value.find(p => p.name === activePhaseName.value)?.poem || '',
)
</script>
