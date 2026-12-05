<template>
  <div class="commemorative-stage select-none">
    <!-- Top Stage Controls: Style Switcher + 3D Flip + PNG Save -->
    <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-1.5 rounded-full bg-gray-100/90 p-1 dark:bg-white/[0.06]">
        <template v-if="ticket.type === 'train'">
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs font-medium transition-all"
            :class="
              paperStyle === 'blue'
                ? 'bg-sky-600 text-white shadow-sm'
                : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white'
            "
            @click="paperStyle = 'blue'"
          >
            磁介质蓝票
          </button>
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs font-medium transition-all"
            :class="
              paperStyle === 'red'
                ? 'bg-rose-600 text-white shadow-sm'
                : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white'
            "
            @click="paperStyle = 'red'"
          >
            复古软纸红票
          </button>
        </template>
        <template v-else>
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs font-medium transition-all"
            :class="
              flightTheme === 'horizon'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white'
            "
            @click="flightTheme = 'horizon'"
          >
            云端蓝白牌
          </button>
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs font-medium transition-all"
            :class="
              flightTheme === 'midnight'
                ? 'bg-amber-500 text-slate-950 shadow-sm'
                : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white'
            "
            @click="flightTheme = 'midnight'"
          >
            黑金纪念牌
          </button>
        </template>
      </div>

      <div class="flex items-center gap-1.5">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-full border border-gray-200/90 bg-white/85 px-3 py-1.5 text-xs font-medium text-gray-700 shadow-sm transition-all hover:border-primary-500/50 hover:text-primary-600 active:scale-95 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-200 dark:hover:text-primary-400"
          :aria-pressed="flipped"
          @click="flipped = !flipped"
        >
          <RotateCw
            class="h-3.5 w-3.5 transition-transform duration-500"
            :class="flipped && 'rotate-180'"
          />
          <span>{{ flipped ? '返回票面' : '翻转票背' }}</span>
          <span
            v-if="!flipped && (ticket.photo_id || ticket.comments)"
            class="h-1.5 w-1.5 rounded-full bg-primary-500"
          />
        </button>

        <button
          v-if="allowDownload"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-full border border-gray-200/90 bg-white/85 px-3 py-1.5 text-xs font-medium text-gray-700 shadow-sm transition-all hover:border-primary-500/50 hover:text-primary-600 active:scale-95 disabled:opacity-50 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-200 dark:hover:text-primary-400"
          :disabled="downloading"
          @click="downloadPassPng"
        >
          <Download class="h-3.5 w-3.5" />
          <span>{{ downloading ? '制票中…' : '保存票面' }}</span>
        </button>
      </div>
    </div>

    <!-- 3D Perspective Stage -->
    <div
      class="pass-perspective relative mx-auto w-full"
      @pointermove="onPointerMove"
      @pointerleave="onPointerLeave"
    >
      <div
        class="pass-flipper relative w-full"
        :class="{ 'is-flipped': flipped }"
        :style="stageTransformStyle"
      >
        <!-- ================= FRONT FACE ================= -->
        <div class="pass-face pass-front relative w-full overflow-hidden rounded-[18px] shadow-[0_18px_48px_rgb(15_23_42/0.16)] dark:shadow-[0_22px_56px_rgb(0_0_0/0.52)]">
          <!-- Train Commemorative Ticket -->
          <div v-if="ticket.type === 'train'" class="relative w-full bg-white dark:bg-[#1a1f2b]">
            <TrainTicket
              ref="trainRef"
              :ticket="legacyTrainData"
              :ticket_style="paperStyle"
            />
          </div>

          <!-- Flight Commemorative Boarding Pass -->
          <div
            v-else
            ref="flightCaptureRef"
            class="boarding-pass-surface relative aspect-[856/500] w-full overflow-hidden p-4 sm:p-6 flex flex-col justify-between"
            :class="
              flightTheme === 'midnight'
                ? 'bg-gradient-to-br from-[#0f172a] via-[#131c31] to-[#1e1b4b] text-white border border-amber-400/25'
                : 'bg-gradient-to-br from-[#f8fbff] via-white to-[#eef5ff] text-slate-900 border border-sky-200/90'
            "
          >
            <!-- Top Aviation Ribbon -->
            <div
              class="flex items-center justify-between border-b pb-2.5 sm:pb-3"
              :class="flightTheme === 'midnight' ? 'border-white/10' : 'border-sky-200/80'"
            >
              <div class="flex items-center gap-2">
                <span
                  class="flex h-7 w-7 items-center justify-center rounded-lg"
                  :class="
                    flightTheme === 'midnight'
                      ? 'bg-amber-400/15 text-amber-300'
                      : 'bg-indigo-600 text-white'
                  "
                >
                  <Plane class="h-4 w-4 rotate-45" />
                </span>
                <div>
                  <div class="font-mono text-[10px] sm:text-xs font-bold tracking-[0.22em] uppercase">
                    BOARDING PASS · 纪念登机牌
                  </div>
                  <div
                    class="text-[9px] sm:text-[10px] tracking-wider opacity-65"
                  >
                    TRAILSNAP AVIATION ARCHIVE
                  </div>
                </div>
              </div>
              <div class="text-right">
                <div
                  class="font-mono text-base sm:text-xl font-black tracking-wider"
                  :class="flightTheme === 'midnight' ? 'text-amber-300' : 'text-indigo-600'"
                >
                  {{ ticket.code || 'FLIGHT' }}
                </div>
                <div class="font-mono text-[9px] sm:text-[10px] opacity-60">
                  SERIAL #{{ String(ticket.id).slice(-6).toUpperCase() }}
                </div>
              </div>
            </div>

            <!-- Center Great-Circle Route -->
            <div class="my-auto grid grid-cols-[1fr_auto_1fr] items-center gap-2 sm:gap-4 py-2">
              <div class="min-w-0">
                <div class="font-mono text-[10px] uppercase tracking-widest opacity-60">ORIGIN · 出发</div>
                <div class="mt-0.5 truncate text-xl sm:text-3xl font-extrabold tracking-tight">
                  {{ ticket.from || '出发地' }}
                </div>
                <div class="mt-0.5 truncate font-mono text-[10px] sm:text-xs tracking-[0.14em] uppercase opacity-65">
                  {{ toPinyinUpper(ticket.from) }}
                </div>
              </div>

              <div class="flex flex-col items-center px-2 sm:px-4">
                <span class="font-mono text-[10px] sm:text-xs font-medium opacity-75">
                  {{ formattedDuration || 'DIRECT' }}
                </span>
                <div class="relative my-1.5 flex w-20 sm:w-28 items-center">
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="flightTheme === 'midnight' ? 'bg-amber-300' : 'bg-indigo-600'"
                  />
                  <span
                    class="h-px flex-1 border-t border-dashed"
                    :class="flightTheme === 'midnight' ? 'border-amber-300/50' : 'border-indigo-400'"
                  />
                  <Plane
                    class="mx-1 h-4 w-4 sm:h-5 sm:w-5 rotate-45"
                    :class="flightTheme === 'midnight' ? 'text-amber-300' : 'text-indigo-600'"
                  />
                  <span
                    class="h-px flex-1 border-t border-dashed"
                    :class="flightTheme === 'midnight' ? 'border-amber-300/50' : 'border-indigo-400'"
                  />
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="flightTheme === 'midnight' ? 'bg-amber-300' : 'bg-indigo-600'"
                  />
                </div>
                <span class="font-mono text-[10px] opacity-65">
                  {{ effectiveDistance ? `${effectiveDistance} KM` : 'AIR ROUTE' }}
                </span>
              </div>

              <div class="min-w-0 text-right">
                <div class="font-mono text-[10px] uppercase tracking-widest opacity-60">DEST · 抵达</div>
                <div class="mt-0.5 truncate text-xl sm:text-3xl font-extrabold tracking-tight">
                  {{ ticket.to || '目的地' }}
                </div>
                <div class="mt-0.5 truncate font-mono text-[10px] sm:text-xs tracking-[0.14em] uppercase opacity-65">
                  {{ toPinyinUpper(ticket.to) }}
                </div>
              </div>
            </div>

            <!-- Perforated Divider & Boarding Telemetry + Barcode -->
            <div>
              <div
                class="mb-2.5 sm:mb-3 border-t border-dashed"
                :class="flightTheme === 'midnight' ? 'border-white/15' : 'border-sky-300/90'"
              />
              <div class="flex items-end justify-between gap-3">
                <div class="grid grid-cols-3 gap-3 sm:gap-6 text-left">
                  <div>
                    <div class="font-mono text-[9px] uppercase tracking-wider opacity-55">DATE · 日期</div>
                    <div class="mt-0.5 font-mono text-xs sm:text-sm font-bold">
                      {{ datePart || '—' }}
                    </div>
                  </div>
                  <div>
                    <div class="font-mono text-[9px] uppercase tracking-wider opacity-55">TIME · 起飞</div>
                    <div class="mt-0.5 font-mono text-xs sm:text-sm font-bold">
                      {{ timePart || '—:—' }}
                    </div>
                  </div>
                  <div>
                    <div class="font-mono text-[9px] uppercase tracking-wider opacity-55">PASSENGER</div>
                    <div class="mt-0.5 truncate text-xs sm:text-sm font-bold">
                      {{ ticket.name || '旅行者' }}
                    </div>
                  </div>
                </div>

                <!-- Crisp Deterministic Vector Barcode -->
                <div class="flex flex-col items-end shrink-0">
                  <div v-if="ticket.price !== null" class="mb-1 font-mono text-xs font-bold opacity-85">
                    ¥{{ ticket.price }}
                  </div>
                  <div class="flex h-7 sm:h-8 items-stretch gap-[1.5px] opacity-85" aria-hidden="true">
                    <span
                      v-for="(bar, idx) in barcodeBars"
                      :key="idx"
                      class="inline-block rounded-[0.5px]"
                      :class="flightTheme === 'midnight' ? 'bg-amber-200' : 'bg-slate-800'"
                      :style="{ width: `${bar}px` }"
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Dynamic Holographic Foil Sheen Overlay -->
          <div
            class="pointer-events-none absolute inset-0 transition-opacity duration-300"
            :style="sheenStyle"
            aria-hidden="true"
          />
        </div>

        <!-- ================= BACK FACE (票背手记 & 邮戳 & 原票实拍) ================= -->
        <div
          class="pass-face pass-back absolute inset-0 flex flex-col justify-between overflow-hidden rounded-[18px] border border-amber-900/15 bg-[#fcfaf5] p-4 sm:p-6 text-slate-800 shadow-[0_18px_48px_rgb(15_23_42/0.16)] dark:border-white/10 dark:bg-[#1a1f2b] dark:text-slate-100 dark:shadow-[0_22px_56px_rgb(0_0_0/0.52)]"
        >
          <!-- Subtle Ruled Postcard Texture -->
          <div class="postcard-lines pointer-events-none absolute inset-0 opacity-45 dark:opacity-15" aria-hidden="true" />

          <!-- Top Header + Circular Destination Ink Stamp -->
          <div class="relative z-10 flex items-start justify-between gap-3">
            <div>
              <span class="text-[11px] font-semibold text-amber-700/80 dark:text-amber-300/80">
                票背记录
              </span>
              <h4 class="mt-1 text-base sm:text-lg font-bold">
                {{ ticket.from }} → {{ ticket.to }}
              </h4>
              <p class="font-mono text-xs text-slate-500 dark:text-slate-400">
                {{ ticket.code }} · {{ datePart || '日期待补充' }} {{ timePart }}
              </p>
            </div>

            <!-- Destination Postmark Ink Stamp -->
            <div
              class="flex h-16 w-16 sm:h-20 sm:w-20 shrink-0 -rotate-12 flex-col items-center justify-center rounded-full border-2 border-double border-rose-600/70 text-rose-600/80 dark:border-rose-400/70 dark:text-rose-400/85"
              aria-hidden="true"
            >
              <span class="text-[9px] font-semibold">{{ isFutureTicket ? '待出发' : '已抵达' }}</span>
              <span class="my-0.5 max-w-[54px] truncate text-xs sm:text-sm font-black tracking-tight">
                {{ destinationCity }}
              </span>
              <span class="font-mono text-[8px]">{{ datePart ? datePart.replaceAll('-', '.') : '纪念戳' }}</span>
            </div>
          </div>

          <!-- Middle Content: Original Ticket Photo Polaroid + Notes -->
          <div class="relative z-10 my-auto flex items-center gap-4 py-2">
            <button
              v-if="ticket.photo_id"
              type="button"
              class="group/photo relative h-24 w-24 sm:h-32 sm:w-32 shrink-0 -rotate-2 overflow-hidden rounded-xl border-4 border-white bg-slate-200 shadow-md transition-transform duration-300 hover:rotate-0 hover:scale-105 dark:border-slate-700 dark:bg-slate-800"
              aria-label="点击放大查看原票实拍照片"
              @click="emit('photo', ticket.photo_id)"
            >
              <img
                :src="thumbnailUrl(ticket.photo_id, 'medium')"
                alt="原票照片"
                class="h-full w-full object-cover"
              />
              <span
                class="absolute inset-x-0 bottom-0 flex items-center justify-center gap-1 bg-black/60 py-1 text-[10px] font-medium text-white backdrop-blur-sm"
              >
                <ZoomIn class="h-3 w-3" />原票实拍
              </span>
            </button>

            <div class="min-w-0 flex-1">
              <template v-if="ticket.comments">
                <p class="text-[11px] font-medium text-slate-400 dark:text-slate-500">旅途手记</p>
                <p class="mt-1 line-clamp-3 sm:line-clamp-4 whitespace-pre-wrap break-words font-serif text-xs sm:text-sm leading-relaxed text-slate-700 dark:text-slate-200">
                  “{{ ticket.comments }}”
                </p>
              </template>
              <template v-else>
                <p class="font-serif text-xs sm:text-sm italic leading-relaxed text-slate-500 dark:text-slate-400">
                  这张票根背后尚未题写批注。当时的天气、同行的伙伴，或是窗外掠过的风景，都值得记下一笔。
                </p>
                <button
                  type="button"
                  class="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary-600 hover:underline dark:text-primary-400"
                  @click="emit('edit')"
                >
                  + 题写票背手记
                </button>
              </template>
            </div>
          </div>

          <!-- Bottom Commemorative Micro-Print -->
          <div class="relative z-10 flex items-center justify-between border-t border-slate-300/60 pt-2 text-[10px] text-slate-400 dark:border-white/10 dark:text-slate-500">
            <span>每一次出发，都在把遥远的地名变成记忆</span>
            <button
              type="button"
              class="font-medium text-primary-600 hover:underline dark:text-primary-400"
              @click="flipped = false"
            >
              翻回正面 ↺
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Offscreen High-Res Export Target for Flight Pass -->
    <div
      v-if="exportingFlight"
      class="fixed -left-[9999px] top-0 w-[856px]"
      aria-hidden="true"
    >
      <div
        ref="flightExportNode"
        class="relative h-[500px] w-[856px] overflow-hidden p-10 flex flex-col justify-between"
        :class="
          flightTheme === 'midnight'
            ? 'bg-gradient-to-br from-[#0f172a] via-[#131c31] to-[#1e1b4b] text-white'
            : 'bg-gradient-to-br from-[#f8fbff] via-white to-[#eef5ff] text-slate-900'
        "
      >
        <div
          class="flex items-center justify-between border-b pb-5"
          :class="flightTheme === 'midnight' ? 'border-white/15' : 'border-sky-200'"
        >
          <div>
            <div class="font-mono text-sm font-bold tracking-[0.25em]">BOARDING PASS · 纪念登机牌</div>
            <div class="mt-1 text-xs opacity-65">TRAILSNAP AVIATION ARCHIVE · 仅供旅途纪念</div>
          </div>
          <div class="text-right">
            <div
              class="font-mono text-3xl font-black tracking-wider"
              :class="flightTheme === 'midnight' ? 'text-amber-300' : 'text-indigo-600'"
            >
              {{ ticket.code || 'FLIGHT' }}
            </div>
            <div class="font-mono text-xs opacity-60">SERIAL #{{ String(ticket.id).slice(-6).toUpperCase() }}</div>
          </div>
        </div>

        <div class="my-auto grid grid-cols-[1fr_auto_1fr] items-center gap-8">
          <div>
            <div class="font-mono text-xs uppercase tracking-widest opacity-60">ORIGIN · 出发城市</div>
            <div class="mt-2 text-5xl font-black tracking-tight">{{ ticket.from || '出发地' }}</div>
            <div class="mt-2 font-mono text-sm tracking-[0.18em] uppercase opacity-70">{{ toPinyinUpper(ticket.from) }}</div>
          </div>
          <div class="flex flex-col items-center px-6">
            <span class="font-mono text-sm font-semibold opacity-80">{{ formattedDuration || 'DIRECT' }}</span>
            <div class="my-3 flex w-44 items-center">
              <span class="h-2.5 w-2.5 rounded-full bg-current opacity-75" />
              <span class="h-0.5 flex-1 border-t-2 border-dashed border-current opacity-45" />
              <span class="mx-2 font-mono text-lg">✈</span>
              <span class="h-0.5 flex-1 border-t-2 border-dashed border-current opacity-45" />
              <span class="h-2.5 w-2.5 rounded-full bg-current opacity-75" />
            </div>
            <span class="font-mono text-xs opacity-70">{{ effectiveDistance ? `${effectiveDistance} KM` : 'AIR ROUTE' }}</span>
          </div>
          <div class="text-right">
            <div class="font-mono text-xs uppercase tracking-widest opacity-60">DESTINATION · 抵达城市</div>
            <div class="mt-2 text-5xl font-black tracking-tight">{{ ticket.to || '目的地' }}</div>
            <div class="mt-2 font-mono text-sm tracking-[0.18em] uppercase opacity-70">{{ toPinyinUpper(ticket.to) }}</div>
          </div>
        </div>

        <div
          class="border-t border-dashed pt-5 flex items-end justify-between"
          :class="flightTheme === 'midnight' ? 'border-white/20' : 'border-sky-300'"
        >
          <div class="grid grid-cols-4 gap-10">
            <div>
              <div class="font-mono text-xs opacity-55">DATE · 日期</div>
              <div class="mt-1 font-mono text-lg font-bold">{{ datePart || '—' }}</div>
            </div>
            <div>
              <div class="font-mono text-xs opacity-55">DEP · 时间</div>
              <div class="mt-1 font-mono text-lg font-bold">{{ timePart || '—:—' }}</div>
            </div>
            <div>
              <div class="font-mono text-xs opacity-55">PASSENGER · 乘机人</div>
              <div class="mt-1 text-lg font-bold">{{ ticket.name || '旅行者' }}</div>
            </div>
            <div>
              <div class="font-mono text-xs opacity-55">FARE · 票面</div>
              <div class="mt-1 font-mono text-lg font-bold">{{ ticket.price !== null ? `¥${ticket.price}` : '—' }}</div>
            </div>
          </div>
          <div class="flex h-11 items-stretch gap-[2px] opacity-90">
            <span
              v-for="(bar, idx) in barcodeBars"
              :key="idx"
              class="inline-block"
              :class="flightTheme === 'midnight' ? 'bg-amber-200' : 'bg-slate-800'"
              :style="{ width: `${bar * 1.4}px` }"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import { pinyin } from "pinyin-pro";
import { toPng } from "html-to-image";
import { ElMessage } from "element-plus";
import { RotateCw, Download, Plane, ZoomIn } from "lucide-vue-next";
import TrainTicket from "@/components/TrainTicket.vue";
import type { WalletTicket } from "@/types/ticketWallet";
import { normalizeTicketCity, formatTravelDuration } from "@/utils/ticketStatistics";
import { thumbnailUrl } from "@/utils/mediaUrl";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";

const props = withDefaults(
  defineProps<{
    ticket: WalletTicket;
    allowDownload?: boolean;
    initialStyle?: "blue" | "red";
  }>(),
  {
    allowDownload: true,
    initialStyle: "blue",
  },
);

const emit = defineEmits<{
  photo: [photoId: string];
  edit: [];
}>();

const store = useTicketWalletStore();
const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
const finePointer = useMediaQuery("(pointer: fine)");

const paperStyle = ref<"blue" | "red">(
  /^[ZTK]\d|^\d{4}$/i.test(props.ticket.code.trim()) ? "red" : props.initialStyle,
);
const flightTheme = ref<"horizon" | "midnight">("horizon");
const flipped = ref(false);
const downloading = ref(false);
const exportingFlight = ref(false);

const trainRef = ref<InstanceType<typeof TrainTicket> | null>(null);
const flightExportNode = ref<HTMLElement | null>(null);

watch(
  () => props.ticket.key,
  () => {
    flipped.value = false;
    paperStyle.value = /^[ZTK]\d|^\d{4}$/i.test(props.ticket.code.trim())
      ? "red"
      : props.initialStyle;
  },
);

const tiltX = ref(0);
const tiltY = ref(0);
const glareX = ref(50);
const glareY = ref(50);
const hovering = ref(false);

function onPointerMove(e: PointerEvent) {
  if (!finePointer.value || reducedMotion.value) return;
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const nx = (e.clientX - rect.left) / rect.width;
  const ny = (e.clientY - rect.top) / rect.height;
  hovering.value = true;
  tiltY.value = (nx - 0.5) * 9;
  tiltX.value = (0.5 - ny) * 7;
  glareX.value = Math.round(nx * 100);
  glareY.value = Math.round(ny * 100);
}

function onPointerLeave() {
  hovering.value = false;
  tiltX.value = 0;
  tiltY.value = 0;
}

const stageTransformStyle = computed(() => {
  const baseFlip = flipped.value ? 180 : 0;
  if (reducedMotion.value) {
    return {
      transform: `rotateY(${baseFlip}deg)`,
    };
  }
  return {
    transform: `rotateX(${tiltX.value.toFixed(2)}deg) rotateY(${(baseFlip + tiltY.value).toFixed(2)}deg)`,
  };
});

const sheenStyle = computed(() => ({
  opacity: hovering.value && !flipped.value ? "1" : "0",
  background: `radial-gradient(circle at ${glareX.value}% ${glareY.value}%, rgba(255,255,255,0.34) 0%, rgba(255,255,255,0.08) 32%, transparent 65%)`,
}));

const datePart = computed(() => props.ticket.date_time?.slice(0, 10) || "");
const timePart = computed(() => props.ticket.date_time?.slice(11, 16) || "");
const destinationCity = computed(
  () => normalizeTicketCity(props.ticket.to) || "远方",
);
const isFutureTicket = computed(() => {
  if (!props.ticket.date_time) return false;
  return new Date(props.ticket.date_time).getTime() > Date.now();
});

const effectiveDistance = computed(
  () =>
    props.ticket.distance || store.stats[props.ticket.key]?.distance_km || 0,
);
const effectiveDuration = computed(
  () =>
    props.ticket.duration ||
    store.stats[props.ticket.key]?.duration_minutes ||
    0,
);
const formattedDuration = computed(() =>
  effectiveDuration.value ? formatTravelDuration(effectiveDuration.value) : "",
);

const legacyTrainData = computed(() => ({
  id: props.ticket.id,
  type: "train" as const,
  from: props.ticket.from,
  to: props.ticket.to,
  trainCode: props.ticket.code,
  name: props.ticket.name,
  date: datePart.value,
  time: timePart.value,
  dateTime: props.ticket.date_time || "",
  price: props.ticket.price ?? 0,
  seatType: props.ticket.seat_type,
  carriage: props.ticket.carriage,
  seatNumber: props.ticket.seat_num,
  berthType: props.ticket.berth_type,
  discountType: props.ticket.discount_type,
  distance: effectiveDistance.value,
  totalRunningTime: effectiveDuration.value,
  duration: formattedDuration.value,
  comments: props.ticket.comments,
}));

function toPinyinUpper(text: string) {
  if (!text) return "";
  return pinyin(text, { toneType: "none", separator: " ", v: true }).toUpperCase();
}

const barcodeBars = computed(() => {
  const seed = `${props.ticket.type}:${props.ticket.id}:${props.ticket.code}`;
  const bars: number[] = [];
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i++) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  for (let i = 0; i < 28; i++) {
    hash ^= hash << 13;
    hash ^= hash >>> 17;
    hash ^= hash << 5;
    bars.push((Math.abs(hash) % 3) + 1);
  }
  return bars;
});

async function downloadPassPng() {
  if (downloading.value) return;
  downloading.value = true;
  try {
    if (props.ticket.type === "train") {
      if (!trainRef.value?.wrapper) throw new Error("票面未就绪");
      trainRef.value.exporting = true;
      await nextTick();
      const url = await toPng(trainRef.value.wrapper, {
        pixelRatio: 2,
        width: 856,
        height: 540,
        backgroundColor: "#ffffff",
      });
      trainRef.value.exporting = false;
      triggerDownload(
        url,
        `火车票_${props.ticket.code || "纪念"}_${datePart.value || "ticket"}.png`,
      );
    } else {
      exportingFlight.value = true;
      await nextTick();
      if (!flightExportNode.value) throw new Error("登机牌未就绪");
      const url = await toPng(flightExportNode.value, {
        pixelRatio: 2,
        width: 856,
        height: 500,
      });
      triggerDownload(
        url,
        `登机牌_${props.ticket.code || "纪念"}_${datePart.value || "boarding"}.png`,
      );
    }
    ElMessage.success("纪念票面已导出");
  } catch {
    if (trainRef.value) trainRef.value.exporting = false;
    ElMessage.error("纪念票面导出失败，请重试");
  } finally {
    exportingFlight.value = false;
    downloading.value = false;
  }
}

function triggerDownload(dataUrl: string, filename: string) {
  const a = document.createElement("a");
  a.href = dataUrl;
  a.download = filename;
  a.click();
}
</script>

<style scoped>
.pass-perspective {
  perspective: 1200px;
}
.pass-flipper {
  transform-style: preserve-3d;
  transition: transform 620ms cubic-bezier(0.22, 1, 0.36, 1);
  will-change: transform;
}
.pass-perspective:hover .pass-flipper:not(.is-flipped) {
  transition: transform 140ms ease-out;
}
.pass-face {
  backface-visibility: hidden;
  -webkit-backface-visibility: hidden;
}
.pass-back {
  transform: rotateY(180deg);
}
.postcard-lines {
  background-image: repeating-linear-gradient(
    to bottom,
    transparent,
    transparent 27px,
    rgba(148, 163, 184, 0.22) 28px
  );
}
@media (prefers-reduced-motion: reduce) {
  .pass-flipper {
    transition: none !important;
  }
}
</style>
