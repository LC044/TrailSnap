<template>
  <StorySlide
    :chapter-index="11"
    chapter-code="12"
    eyebrow="这一年在路上 · 今年坐过的火车与飞机"
    wide
    :bg-photo="windowPhotoUrl"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
      <!-- Left 5 Cols: Airplane Cabin Oval Window Framing Real Travel Photography! -->
      <div class="lg:col-span-5 flex flex-col items-center">
        <div
          class="story-reveal relative w-52 h-[268px] sm:w-60 sm:h-[308px] rounded-[999px] p-3.5 bg-gradient-to-b from-[#EAE3D5] to-[#C8BFA8] dark:from-[#2B2E39] dark:to-[#181A22] shadow-[0_28px_70px_rgba(0,0,0,0.48),inset_0_2px_6px_rgba(255,255,255,0.6)]"
          style="--reveal-delay: 100ms"
        >
          <div class="relative w-full h-full rounded-[999px] overflow-hidden bg-black ring-4 ring-black/20">
            <img
              v-if="windowPhotoUrl"
              :src="windowPhotoUrl"
              alt="旅途舷窗风景"
              class="w-full h-full object-cover scale-105 transition-all duration-1000"
              loading="lazy"
            />
            <div class="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-sky-900/20" />
            <div class="absolute bottom-5 inset-x-4 text-center text-white space-y-0.5">
              <div class="ar-serif text-[11px] text-amber-200">相当于绕地球 {{ j.earthCircles }} 圈</div>
              <div class="ar-mono text-2xl font-black">{{ j.totalMileageKm.toLocaleString() }} <span class="text-xs ar-serif">公里</span></div>
              <div v-if="j.moonProgressPct > 0" class="ar-serif text-[11px] text-gray-200 dark:text-gray-200">
                相当于到月球距离的 {{ j.moonProgressPct }}%
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Right 7 Cols: Travel Summary + Ticket Stub -->
      <div class="lg:col-span-7 space-y-4">
        <div class="story-reveal space-y-1.5" style="--reveal-delay: 160ms">
          <div class="flex flex-wrap items-center gap-2">
            <span v-if="j.trainCount > 0" class="ar-seal text-xs">火车 {{ j.trainCount }} 次 · {{ j.trainMileageKm.toLocaleString() }} 公里</span>
            <span v-if="j.flightCount > 0" class="px-2.5 py-0.5 rounded text-xs ar-serif font-bold bg-sky-900/85 text-sky-100 border border-sky-400/30">
              飞机 {{ j.flightCount }} 次{{ j.flightMileageKm > 0 ? ` · ${j.flightMileageKm.toLocaleString()} 公里` : '' }}
            </span>
          </div>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
            {{ j.hasTickets ? `这一年，你在路上度过了 ${Math.max(1, Math.round(j.totalHours)).toLocaleString()} 个小时` : `这一年，你的拍照足迹跨过了 ${j.totalMileageKm.toLocaleString()} 公里` }}
          </h2>
          <p v-if="j.topRoutes.length > 0" class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-300">
            走得最多的一条路线是 <strong class="text-amber-800 dark:text-amber-200">「{{ privacyMask ? '出发城市 ➔ 到达城市' : j.topRoutes[0].route }}」</strong>（{{ j.topRoutes[0].count }} 次）· 一共经过了 {{ j.stationOrAirportCount }} 座车站和机场。
          </p>
        </div>

        <!-- Tactile Perforated Vintage Boarding Pass / Train Ticket -->
        <div
          v-if="j.hasTickets && activeTicket"
          class="story-reveal relative rounded-2xl overflow-hidden shadow-2xl border border-black/10 dark:border-white/15"
          style="--reveal-delay: 240ms"
        >
          <!-- Ticket Paper Body -->
          <div
            class="p-4 sm:p-5 text-[#171A21]"
            :class="activeTicket.ticketType === 'flight' ? 'bg-[#F3F7FB]' : 'bg-[#FBF6EC]'"
          >
            <div class="flex items-center justify-between border-b border-dashed border-[#B7B0A2] pb-2 mb-3">
              <span class="ar-serif text-xs font-bold tracking-wider text-[#9A4B38]">
                {{ activeTicket.ticketType === 'flight' ? '登机牌纪念存根' : '火车票纪念存根' }}
              </span>
              <span class="px-2 py-0.5 rounded bg-[#171A21] text-[#F5EFE4] text-[10px] ar-serif font-bold">
                {{ activeTicket.badge }}
              </span>
            </div>

            <div class="flex items-center justify-between gap-2">
              <div>
                <div class="text-[10px] ar-serif text-[#6E685F]">出发</div>
                <div class="ar-serif text-xl sm:text-2xl font-black">{{ privacyMask ? '出发站' : activeTicket.fromName }}</div>
              </div>
              <div class="flex-1 px-3 text-center">
                <div class="ar-mono text-sm font-black text-[#9A4B38]">{{ privacyMask ? `${activeTicket.code.slice(0, 1)}***` : activeTicket.code }}</div>
                <div class="border-t border-dashed border-[#8E867B] my-1" />
                <div class="ar-serif text-[10px] text-[#5B554D]">
                  {{ activeTicket.mileageKm > 0 ? `${activeTicket.mileageKm} 公里` : activeTicket.seatOrClass }}
                </div>
              </div>
              <div class="text-right">
                <div class="text-[10px] ar-serif text-[#6E685F]">到达</div>
                <div class="ar-serif text-xl sm:text-2xl font-black">{{ privacyMask ? '目的站' : activeTicket.toName }}</div>
              </div>
            </div>

            <div class="mt-3 pt-2.5 border-t border-dashed border-[#C7C0B4] flex flex-wrap items-center justify-between gap-2 text-[11px] ar-mono text-[#4A453E]">
              <span>{{ activeTicket.dateLabel }} {{ activeTicket.timeLabel }}</span>
              <span>{{ activeTicket.seatOrClass }}</span>
              <span>{{ privacyMask ? '¥ ***' : (activeTicket.price > 0 ? `¥${activeTicket.price}` : '出行记录') }}</span>
            </div>
          </div>

          <!-- Switchable Stub Tabs -->
          <div v-if="j.featuredTickets.length > 1" class="px-4 py-2 bg-[#171615] text-[#F5EFE4] flex items-center gap-1.5 overflow-x-auto no-scrollbar">
            <span class="text-[11px] ar-serif text-amber-300/85 mr-1 shrink-0">代表行程：</span>
            <button
              v-for="(tk, idx) in j.featuredTickets"
              :key="tk.id"
              type="button"
              class="px-2.5 py-0.5 rounded-full text-[11px] ar-serif whitespace-nowrap transition-all"
              :class="ticketIdx === idx ? 'bg-amber-400 text-gray-950 font-bold' : 'bg-white/10 dark:bg-white/10 text-gray-300 dark:text-gray-300'"
              @click="ticketIdx = idx"
            >
              {{ tk.badge }}
            </button>
          </div>
        </div>

        <!-- Non-Ticket Travel Log Fallback -->
        <div
          v-else
          class="story-reveal p-5 rounded-2xl bg-[#FAF6EC] dark:bg-[#191715] text-[#221E1B] dark:text-[#F2ECE1] border border-black/10 dark:border-white/15 shadow-lg space-y-2"
          style="--reveal-delay: 240ms"
        >
          <div class="ar-serif text-xs font-bold text-[#9A4B38] dark:text-amber-300">出行足迹记录</div>
          <p class="ar-serif text-xs sm:text-sm leading-relaxed">
            今年还没有在「旅程票夹」里添加过火车票或机票，不过从照片定位来看，你的足迹依然跨过了 <strong>{{ j.totalMileageKm.toLocaleString() }} 公里</strong>。平时把车票或登机牌拍进相册，明年就能在这里看到你的专属票根了。
          </p>
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
  privacyMask?: boolean
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const ticketIdx = ref(0)
const j = computed(() => props.report.journey)
const activeTicket = computed(() => j.value.featuredTickets[ticketIdx.value] || j.value.featuredTickets[0])

const windowPhotoUrl = computed(() => {
  const pool = [
    ...(props.report.footprints.farthestPhotos || []),
    ...(props.report.overview.coverPhotos || []),
  ]
  if (!pool.length) return null
  const p = pool[ticketIdx.value % pool.length]
  return resolveStoryMedia(p.previewUrl)
})
</script>

<style scoped>
.no-scrollbar {
  scrollbar-width: none;
}
.no-scrollbar::-webkit-scrollbar {
  display: none;
}
</style>
