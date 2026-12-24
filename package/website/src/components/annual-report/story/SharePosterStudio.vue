<template>
  <Teleport to="body">
    <transition name="poster-modal">
      <div
        v-if="modelValue"
        class="ar-atelier fixed inset-0 z-[120] flex items-center justify-center bg-black/80 backdrop-blur-md p-2.5 sm:p-5 overflow-y-auto"
        role="dialog"
        aria-modal="true"
        aria-label="生成年度分享海报"
        data-testid="share-poster-modal"
        @click.self="close"
      >
        <div class="relative w-full max-w-4xl rounded-3xl bg-[#FAF6EE] dark:bg-[#141312] border border-black/10 dark:border-white/15 shadow-2xl overflow-y-auto md:overflow-hidden flex flex-col md:flex-row max-h-[94dvh]">
          <!-- Mobile Top Compact Header & Style Tabs (Ensures Poster + Download CTA fit effortlessly on 390x844!) -->
          <div class="flex md:hidden items-center justify-between px-4 pt-3.5 pb-2 border-b border-black/10 dark:border-white/10 shrink-0 text-gray-900 dark:text-white">
            <span class="ar-serif text-sm font-bold">生成年度分享海报</span>
            <button
              type="button"
              aria-label="关闭海报预览"
              class="w-7 h-7 rounded-full flex items-center justify-center bg-black/5 dark:bg-white/10 text-gray-700 dark:text-gray-200"
              @click="close"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
          <div class="flex md:hidden gap-1.5 px-3.5 py-2 shrink-0 bg-[#F3EDE1] dark:bg-[#1A1816]">
            <button
              v-for="tpl in templates"
              :key="tpl.key"
              type="button"
              class="flex-1 py-1.5 rounded-lg ar-serif text-xs font-bold transition-all"
              :class="activeTemplate === tpl.key
                ? 'bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] shadow'
                : 'text-gray-700 dark:text-gray-300'"
              @click="activeTemplate = tpl.key"
            >
              {{ tpl.shortLabel }}
            </button>
          </div>

          <!-- Left: Live 9:16 Darkroom Easel Stage -->
          <div class="flex-1 bg-[#1D1B19] p-3 sm:p-6 flex items-center justify-center overflow-hidden shrink-0">
            <div class="poster-scale-box flex items-center justify-center">
              <!-- Exact 360x640 (9:16) Export Canvas -->
              <div
                ref="posterNode"
                data-testid="share-poster-canvas"
                class="w-[360px] h-[640px] shrink-0 overflow-hidden relative select-none shadow-[0_28px_70px_rgba(0,0,0,0.7)]"
              >
                <!-- ================= STYLE 1: TIME MEMORY RECEIPT (时光显影撕边小票 + 拍立得) ================= -->
                <div
                  v-if="activeTemplate === 'receipt'"
                  class="w-full h-full px-4 py-3.5 flex flex-col justify-center bg-[#1C1917]"
                >
                  <div class="w-full flex flex-col receipt-drop-shadow">
                    <div class="ar-receipt-zigzag-top w-full" />
                    <div class="bg-[#FBF8F1] text-[#1D1A17] px-5 py-3.5 flex flex-col justify-between gap-2">
                      <!-- Receipt Header -->
                      <div class="text-center border-b border-dashed border-[#B7AEA0] pb-2">
                        <div class="ar-serif text-base font-black tracking-[0.14em]">{{ report.year }} 年度相册记忆单</div>
                        <div class="ar-mono text-[9px] text-[#6E665C] tracking-widest">
                          TRAILSNAP ANNUAL SUMMARY · {{ report.year }}
                        </div>
                      </div>

                      <!-- Washi-Taped Polaroid Snapshot Pinned to Receipt -->
                      <div class="relative mx-auto w-60 bg-white dark:bg-white p-2 pb-3.5 shadow-md border border-black/10 -rotate-1 my-0.5">
                        <span class="ar-washi-tape !w-14 !h-3.5 !-top-2" />
                        <div class="aspect-[16/10] overflow-hidden bg-black">
                          <img
                            v-if="heroPosterPhoto"
                            :src="resolveStoryMedia(heroPosterPhoto.previewUrl)"
                            alt=""
                            crossorigin="anonymous"
                            class="w-full h-full object-cover"
                          />
                        </div>
                        <div class="mt-1.5 flex items-center justify-between text-[9px] ar-mono text-[#5C5349]">
                          <span>{{ heroPosterPhoto?.dateLabel || report.year }}</span>
                          <span class="ar-serif">{{ !privacyMask && heroPosterPhoto?.city ? heroPosterPhoto.city : `${report.year} 精选` }}</span>
                        </div>
                      </div>

                      <!-- Itemized Annual Memory List -->
                      <div class="space-y-1 text-[11px] ar-serif border-t border-b border-dashed border-[#B7AEA0] py-2">
                        <div class="flex justify-between">
                          <span>01 拍照记录的天数</span>
                          <span class="font-bold">{{ report.rhythm.activeDays }} 天</span>
                        </div>
                        <div class="flex justify-between">
                          <span>02 今年留下的照片与视频</span>
                          <span class="font-bold">{{ report.overview.totalAssets.toLocaleString() }} 张</span>
                        </div>
                        <div class="flex justify-between items-center">
                          <span>03 今年照片的主色调</span>
                          <span class="inline-flex items-center gap-1.5 font-bold">
                            <span
                              class="w-2.5 h-2.5 rounded-full inline-block ring-1 ring-black/15"
                              :style="{ backgroundColor: report.spectrum.palette[0]?.hex || '#6A96C4' }"
                            />
                            <span>{{ report.spectrum.palette[0]?.poeticName || '晴空蓝' }}</span>
                          </span>
                        </div>
                        <div class="flex justify-between">
                          <span>04 走过的省份与城市</span>
                          <span class="font-bold">{{ report.footprints.provinceCount }}省 · {{ report.footprints.cityCount }}城</span>
                        </div>
                        <div class="flex justify-between">
                          <span>05 全年出行总里程</span>
                          <span class="font-bold">{{ report.journey.totalMileageKm.toLocaleString() }} 公里</span>
                        </div>
                        <div v-if="report.footprints.farthestCity && !privacyMask" class="flex justify-between">
                          <span>06 去过最远的地方</span>
                          <span class="font-bold">{{ report.footprints.farthestCity }} ({{ report.footprints.farthestDistanceKm.toLocaleString() }} 公里)</span>
                        </div>
                        <div v-else-if="report.subjects.moonCount > 0" class="flex justify-between">
                          <span>06 拍过月亮的夜晚</span>
                          <span class="font-bold">{{ report.subjects.moonCount }} 晚</span>
                        </div>
                      </div>

                      <!-- Total Persona Stamp -->
                      <div class="flex items-center justify-between">
                        <div>
                          <div class="text-[9px] ar-serif text-[#786F63]">记录人：{{ displayNickname }}</div>
                          <div class="ar-serif text-lg font-black text-[#1D1A17]">{{ report.persona.title }}</div>
                        </div>
                        <span class="px-2 py-0.5 border-[1.5px] border-[#C84B3A] text-[#C84B3A] text-[10px] ar-serif font-bold rotate-[-6deg]">
                          {{ report.year }} 珍藏
                        </span>
                      </div>

                      <p class="ar-serif text-[10px] text-[#524A41] italic line-clamp-2 leading-snug">
                        “{{ wishText }}”
                      </p>

                      <!-- Barcode & QR Callout Footer -->
                      <div class="pt-1.5 border-t border-dashed border-[#B7AEA0] flex items-center justify-between gap-2">
                        <div class="space-y-0.5">
                          <div class="flex items-center gap-[1.5px] h-3.5" aria-hidden="true">
                            <span
                              v-for="(w, bIdx) in barcodeBars"
                              :key="bIdx"
                              class="h-full bg-[#1D1A17]"
                              :style="{ width: `${w}px` }"
                            />
                          </div>
                          <div class="text-[8px] ar-serif text-[#6E665C]">
                            扫码查看年度相册报告 · 行影集 TrailSnap
                          </div>
                        </div>
                        <img v-if="qrDataUrl" :src="qrDataUrl" alt="QR" class="w-9 h-9 bg-white dark:bg-white p-0.5 border border-black/10 shrink-0" />
                      </div>
                    </div>
                    <div class="ar-receipt-zigzag-bottom w-full" />
                  </div>
                </div>

                <!-- ================= STYLE 2: 9-GRID FILM COLLAGE (九宫格胶片拼图) ================= -->
                <div
                  v-else-if="activeTemplate === 'contact'"
                  class="w-full h-full px-5 py-5 flex flex-col justify-between bg-[#100F0E] text-[#F5EFE4] relative"
                >
                  <div class="sprocket-rail left-1.5" aria-hidden="true" />
                  <div class="sprocket-rail right-1.5" aria-hidden="true" />

                  <div class="px-2 flex items-center justify-between text-[9px] ar-serif tracking-wider text-[#E8A558]">
                    <span>行影集 · {{ report.year }} 年度九宫格</span>
                    <span class="ar-mono">{{ report.year }}</span>
                  </div>

                  <div class="px-2 grid grid-cols-3 gap-x-2 gap-y-2 my-1">
                    <div
                      v-for="(p, idx) in nineGridPhotos"
                      :key="`${p.id}-${idx}`"
                      class="space-y-0.5"
                    >
                      <div class="flex justify-between text-[7px] ar-mono text-[#E8A558]/85">
                        <span>#0{{ idx + 1 }}</span>
                        <span>{{ p.dateLabel || '' }}</span>
                      </div>
                      <div class="aspect-square overflow-hidden bg-black ring-1 ring-white/15">
                        <img
                          :src="resolveStoryMedia(p.thumbnailUrl)"
                          alt=""
                          crossorigin="anonymous"
                          class="w-full h-full object-cover"
                        />
                      </div>
                    </div>
                  </div>

                  <div class="px-2 space-y-1.5">
                    <div class="flex items-center justify-between">
                      <span class="text-[10px] ar-serif tracking-wider text-[#E8A558]">
                        {{ displayNickname }} 的 {{ report.year }} 年度相册
                      </span>
                      <span class="px-1.5 py-0.5 border border-[#D95948] text-[#F07160] text-[9px] ar-serif font-bold rounded-[2px]">
                        年度珍藏
                      </span>
                    </div>
                    <div class="ar-serif text-2xl font-black tracking-wide text-white">
                      {{ report.persona.title }}
                    </div>
                    <p class="ar-serif text-[11px] text-[#DDD4C5] line-clamp-2 italic leading-relaxed">
                      “{{ wishText || report.craft.quoteOfTheYear }}”
                    </p>
                  </div>

                  <div class="px-2 pt-2 border-t border-white/15 flex items-center justify-between">
                    <div class="space-y-0.5">
                      <div class="ar-serif text-[10px] text-[#E8A558]">
                        共 {{ report.overview.totalAssets.toLocaleString() }} 张 · {{ report.rhythm.activeDays }} 天记录 · {{ report.footprints.cityCount }} 座城市
                      </div>
                      <div class="ar-serif text-[10px] text-[#A89F92]">
                        行影集 TrailSnap · 记录每一段值得纪念的日子
                      </div>
                    </div>
                    <img v-if="qrDataUrl" :src="qrDataUrl" alt="QR" class="w-10 h-10 rounded-[3px] bg-white dark:bg-white p-0.5 shrink-0" />
                  </div>
                </div>

                <!-- ================= STYLE 3: MAGAZINE COVER (年度相册杂志封面) ================= -->
                <div
                  v-else
                  class="w-full h-full p-6 flex flex-col justify-between bg-[#F4EFE4] text-[#1A1715]"
                >
                  <div class="flex items-start justify-between border-b border-[#1A1715]/20 pb-2">
                    <div>
                      <div class="ar-mono text-[9px] tracking-[0.2em] text-[#7B7064]">ANNUAL PHOTO REPORT · {{ report.year }}</div>
                      <div class="ar-serif text-2xl font-black tracking-[0.12em] mt-0.5">{{ report.year }} 年度相册</div>
                    </div>
                    <div class="text-right">
                      <span class="px-1.5 py-0.5 border border-[#C84B3A] text-[#C84B3A] text-[9px] ar-serif font-bold">
                        {{ displayNickname }}
                      </span>
                      <div class="ar-serif text-[8px] text-[#7B7064] mt-1">行影集珍藏</div>
                    </div>
                  </div>

                  <!-- Editorial Framed Cover Photo + Vertical Subtitle -->
                  <div class="my-2.5 flex gap-2.5 items-stretch flex-1 min-h-0">
                    <div class="flex-1 relative overflow-hidden bg-black shadow-md">
                      <img
                        v-if="heroPosterPhoto"
                        :src="resolveStoryMedia(heroPosterPhoto.previewUrl)"
                        alt=""
                        crossorigin="anonymous"
                        class="w-full h-full object-cover"
                      />
                      <div class="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-black/65 to-transparent" />
                      <div class="absolute bottom-2 right-3 ar-date-burn text-[10px]">
                        {{ heroPosterPhoto?.dateLabel || report.year }}
                      </div>
                    </div>
                    <div class="w-5 flex flex-col items-center justify-center py-1 text-[#5A4F44]">
                      <span class="ar-serif ar-vertical-poem text-[10px]">{{ report.year }}年 · 走过的路与见过的人</span>
                    </div>
                  </div>

                  <!-- Bold Horizontal Persona Title + 5-Color Swatches + Quote -->
                  <div class="space-y-1.5">
                    <div class="flex items-baseline justify-between">
                      <span class="ar-serif text-lg font-black text-[#1A1715]">{{ report.persona.title }}</span>
                      <span class="ar-serif text-[10px] text-[#7B7064]">{{ displayHomeCity }}</span>
                    </div>
                    <div v-if="report.spectrum.palette.length" class="flex items-center gap-1">
                      <span
                        v-for="sw in report.spectrum.palette"
                        :key="sw.key"
                        class="h-2 flex-1 rounded-[2px] ring-1 ring-black/10"
                        :style="{ backgroundColor: sw.hex }"
                      />
                    </div>
                    <p class="ar-serif text-[11px] font-medium leading-relaxed text-[#2D2722] line-clamp-2">
                      “{{ heroPosterPhoto?.narrative || report.craft.quoteOfTheYear }}”
                    </p>
                  </div>

                  <!-- Colophon Footer -->
                  <div class="pt-2 mt-1 border-t border-[#1A1715]/20 flex items-center justify-between gap-2">
                    <div class="min-w-0">
                      <div class="ar-serif text-[10px] font-bold text-[#1A1715] line-clamp-2 leading-snug">{{ wishText }}</div>
                      <div class="ar-serif text-[9px] text-[#7B7064] mt-0.5">
                        {{ report.rhythm.activeDays }} 天记录 · 走过 {{ report.footprints.cityCount }} 座城市 · 行影集
                      </div>
                    </div>
                    <img v-if="qrDataUrl" :src="qrDataUrl" alt="QR" class="w-9 h-9 bg-white dark:bg-white p-0.5 border border-black/15 shrink-0" />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Right: Darkroom Print Controls -->
          <div class="w-full md:w-80 p-4 sm:p-5 flex flex-col justify-between gap-3.5 md:overflow-y-auto border-t md:border-t-0 md:border-l border-black/10 dark:border-white/10 bg-[#FAF6EE] dark:bg-[#141312] text-gray-900 dark:text-white">
            <div class="space-y-3.5">
              <div class="hidden md:flex items-center justify-between">
                <div>
                  <h3 class="ar-serif text-lg font-bold">生成年度分享海报</h3>
                  <p class="text-xs text-gray-600 dark:text-gray-400">9:16 竖版高清大图 · 适合发朋友圈 / 小红书</p>
                </div>
                <button
                  type="button"
                  aria-label="关闭海报预览"
                  class="w-8 h-8 rounded-full flex items-center justify-center bg-black/5 dark:bg-white/10 text-gray-700 dark:text-gray-200 hover:bg-black/10 dark:hover:bg-white/20"
                  @click="close"
                >
                  <X class="w-4 h-4" />
                </button>
              </div>

              <!-- Desktop 3 Style Selector -->
              <div class="hidden md:block space-y-1.5">
                <div class="text-xs ar-serif font-bold text-gray-700 dark:text-gray-300">选择海报样式</div>
                <div class="grid grid-cols-1 gap-2">
                  <button
                    v-for="tpl in templates"
                    :key="tpl.key"
                    type="button"
                    class="px-3.5 py-2.5 rounded-xl border text-left transition-all flex items-center justify-between"
                    :class="activeTemplate === tpl.key
                      ? 'border-amber-600 dark:border-amber-400 bg-amber-500/15 text-gray-900 dark:text-white shadow-sm'
                      : 'border-black/10 dark:border-white/15 bg-white/80 dark:bg-white/10 text-gray-700 dark:text-gray-300'"
                    @click="activeTemplate = tpl.key"
                  >
                    <div>
                      <div class="ar-serif text-xs font-bold">{{ tpl.label }}</div>
                      <div class="text-[11px] text-gray-500 dark:text-gray-400">{{ tpl.desc }}</div>
                    </div>
                    <span v-if="activeTemplate === tpl.key" class="ar-seal text-[10px]">当前</span>
                  </button>
                </div>
              </div>

              <!-- Photo Shuffle & Privacy Mask -->
              <div class="grid grid-cols-2 md:grid-cols-1 gap-2">
                <button
                  v-if="photoPool.length > 1"
                  type="button"
                  class="w-full flex items-center justify-between px-3 py-2.5 rounded-xl bg-white/85 dark:bg-white/10 border border-black/10 dark:border-white/15 text-xs ar-serif font-bold text-gray-800 dark:text-gray-200 hover:bg-white dark:hover:bg-white/20 transition-colors"
                  @click="shufflePhotos"
                >
                  <span class="flex items-center gap-1.5">
                    <Shuffle class="w-3.5 h-3.5 text-amber-600 dark:text-amber-300 shrink-0" />
                    <span>换一组照片</span>
                  </span>
                  <span class="ar-mono text-[10px] text-gray-500 dark:text-gray-400 hidden sm:inline">{{ photoPool.length }} 张</span>
                </button>

                <button
                  type="button"
                  class="w-full flex items-center justify-between px-3 py-2.5 rounded-xl border text-xs ar-serif font-bold transition-colors"
                  :class="privacyMask
                    ? 'bg-amber-500/15 border-amber-500/50 text-amber-900 dark:text-amber-200'
                    : 'bg-white/85 dark:bg-white/10 border-black/10 dark:border-white/15 text-gray-800 dark:text-gray-200'"
                  @click="emit('toggle-privacy')"
                >
                  <span class="flex items-center gap-1.5">
                    <ShieldCheck class="w-3.5 h-3.5 text-amber-600 dark:text-amber-300 shrink-0" />
                    <span>隐藏姓名与地点</span>
                  </span>
                  <span>{{ privacyMask ? '开启' : '关闭' }}</span>
                </button>
              </div>
            </div>

            <!-- Export Actions -->
            <div class="space-y-2 pt-2 border-t border-black/10 dark:border-white/10">
              <button
                type="button"
                data-testid="download-poster-png-btn"
                :disabled="exporting"
                class="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] ar-serif font-bold text-sm shadow-xl hover:opacity-95 disabled:opacity-60 transition-all"
                @click="downloadPoster"
              >
                <Loader2 v-if="exporting" class="w-4 h-4 animate-spin" />
                <Download v-else class="w-4 h-4" />
                <span>{{ exporting ? '正在生成高清海报…' : '保存高清海报 (PNG)' }}</span>
              </button>

              <button
                v-if="canWebShare"
                type="button"
                :disabled="exporting"
                class="w-full inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-full bg-amber-500/15 text-amber-900 dark:text-amber-200 ar-serif font-bold text-xs border border-amber-500/35"
                @click="systemSharePoster"
              >
                <Share2 class="w-3.5 h-3.5" />
                <span>直接分享给好友</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </transition>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { Download, Loader2, Share2, ShieldCheck, Shuffle, X } from 'lucide-vue-next'
import { toPng } from 'html-to-image'
import QRCode from 'qrcode'
import { ElMessage } from 'element-plus'
import type { AnnualStoryReport } from '@/types/annualReport'
import { isPrivateOrLocalHost, maskCityName, maskPersonName, resolveStoryMedia } from './storyHelpers'
import './annualAtelier.css'

const props = defineProps<{
  modelValue: boolean
  report: AnnualStoryReport
  wishText: string
  privacyMask: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [val: boolean]
  'toggle-privacy': []
}>()

type TemplateKey = 'receipt' | 'contact' | 'magazine'
const templates: Array<{ key: TemplateKey; label: string; shortLabel: string; desc: string }> = [
  { key: 'receipt', label: '年度记忆清单小票', shortLabel: '记忆小票', desc: '拍立得照片 + 这一年的相册数字清单' },
  { key: 'contact', label: '九宫格胶片拼图', shortLabel: '九宫格拼图', desc: '精选 9 张年度代表照片 + 个人总结' },
  { key: 'magazine', label: '年度相册杂志封面', shortLabel: '杂志封面', desc: '简约画报排版 + 年度主色调色卡' },
]

const activeTemplate = ref<TemplateKey>('receipt')
const photoOffset = ref(0)
const exporting = ref(false)
const posterNode = ref<HTMLElement | null>(null)
const qrDataUrl = ref('')

const barcodeBars = [2, 1, 3, 1, 2, 1, 1, 3, 2, 1, 2, 3, 1, 1, 2, 1, 3, 1, 2, 2, 1, 3]
const canWebShare = computed(() => typeof navigator !== 'undefined' && typeof navigator.share === 'function')

const photoPool = computed(() => {
  const pool = props.report.persona.posterPhotos || []
  return pool.length > 0 ? pool : (props.report.overview.coverPhotos || [])
})

const rotatedPhotos = computed(() => {
  const list = photoPool.value
  if (!list.length) return []
  const off = photoOffset.value % list.length
  return [...list.slice(off), ...list.slice(0, off)]
})

const nineGridPhotos = computed(() => {
  const base = rotatedPhotos.value
  if (!base.length) return []
  const out = [...base]
  while (out.length < 9) out.push(base[out.length % base.length])
  return out.slice(0, 9)
})

const heroPosterPhoto = computed(() => rotatedPhotos.value[0] || props.report.craft.quotePhoto || null)

const displayNickname = computed(() =>
  props.privacyMask ? maskPersonName(props.report.user.nickname, true) : props.report.user.nickname,
)
const displayHomeCity = computed(() =>
  maskCityName(props.report.footprints.homeCity || '中国', props.privacyMask),
)

function shufflePhotos() {
  if (!photoPool.value.length) return
  photoOffset.value = (photoOffset.value + 3) % photoPool.value.length
}

function close() {
  emit('update:modelValue', false)
}

async function generateQr() {
  try {
    // Protect NAS users from leaking private LAN / localhost IPs onto public social media!
    const usePublicBrandUrl =
      props.privacyMask || (typeof window !== 'undefined' && isPrivateOrLocalHost(window.location.hostname))
    const shareUrl = usePublicBrandUrl
      ? 'https://github.com/LC044/TrailSnap'
      : `${window.location.origin}/annual-report?year=${props.report.year}`
    qrDataUrl.value = await QRCode.toDataURL(shareUrl, {
      margin: 1,
      width: 120,
      color: { dark: '#181615', light: '#FFFFFF' },
    })
  } catch {
    qrDataUrl.value = ''
  }
}

onMounted(generateQr)
watch([() => props.report.year, () => props.privacyMask], generateQr)

async function renderPosterDataUrl(): Promise<string> {
  await nextTick()
  if (!posterNode.value) throw new Error('海报节点未就绪')
  const imgs = Array.from(posterNode.value.querySelectorAll('img'))
  await Promise.race([
    Promise.all(
      imgs.map(img =>
        img.complete
          ? Promise.resolve()
          : new Promise<void>((resolve) => {
              img.onload = () => resolve()
              img.onerror = () => resolve()
            }),
      ),
    ),
    new Promise<void>(resolve => window.setTimeout(resolve, 4000)),
  ])
  return toPng(posterNode.value, {
    pixelRatio: 2.5,
    width: 360,
    height: 640,
    cacheBust: true,
  })
}

async function downloadPoster() {
  if (exporting.value) return
  exporting.value = true
  try {
    const dataUrl = await renderPosterDataUrl()
    const a = document.createElement('a')
    a.href = dataUrl
    a.download = `行影集_${props.report.year}年度相册海报_${activeTemplate.value}.png`
    a.click()
    ElMessage.success('高清年度海报已保存')
  } catch {
    ElMessage.error('海报生成失败，请稍后重试')
  } finally {
    exporting.value = false
  }
}

async function systemSharePoster() {
  if (exporting.value) return
  exporting.value = true
  try {
    const dataUrl = await renderPosterDataUrl()
    const resp = await fetch(dataUrl)
    const blob = await resp.blob()
    const file = new File([blob], `TrailSnap_${props.report.year}_Annual_Report.png`, { type: 'image/png' })
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({
        title: `我的 ${props.report.year} 行影集年度相册报告`,
        text: `${props.report.persona.title} · ${props.wishText}`,
        files: [file],
      })
    } else {
      await navigator.share({
        title: `我的 ${props.report.year} 行影集年度相册报告`,
        text: `${props.report.persona.title} · ${props.wishText}`,
        url: window.location.href,
      })
    }
  } catch {
    // User canceled native share
  } finally {
    exporting.value = false
  }
}
</script>

<style scoped>
.sprocket-rail {
  position: absolute;
  top: 12px;
  bottom: 12px;
  width: 6px;
  background-image: repeating-linear-gradient(
    to bottom,
    transparent 0px,
    transparent 6px,
    rgba(245, 239, 228, 0.55) 6px,
    rgba(245, 239, 228, 0.55) 12px,
    transparent 12px,
    transparent 18px
  );
  pointer-events: none;
}

.receipt-drop-shadow {
  filter: drop-shadow(0 20px 32px rgba(0, 0, 0, 0.65));
}

.poster-modal-enter-active,
.poster-modal-leave-active {
  transition: opacity 220ms ease;
}
.poster-modal-enter-from,
.poster-modal-leave-to {
  opacity: 0;
}

@media (max-width: 767px) {
  .poster-scale-box {
    height: 416px;
  }
  .poster-scale-box > div {
    transform: scale(0.65);
    transform-origin: center center;
  }
}

@media (min-width: 768px) and (max-height: 760px) {
  .poster-scale-box {
    height: 538px;
  }
  .poster-scale-box > div {
    transform: scale(0.84);
    transform-origin: center center;
  }
}
</style>
