<template>
  <article
    class="ticket-stub-shell group relative min-w-0 select-none"
    :class="[
      selected && 'is-selected',
      compact && 'is-compact',
    ]"
    :style="cardMotionStyle"
    @pointermove="onPointerMove"
    @pointerleave="onPointerLeave"
  >
    <div
      class="ticket-stub-body relative flex min-h-[126px] w-full overflow-hidden rounded-[18px] border transition-colors duration-200"
      :class="[
        selected
          ? 'border-primary-500 bg-primary-50/40 dark:border-primary-500 dark:bg-[#1d2533]'
          : 'border-gray-200/85 bg-white/95 hover:border-gray-300/95 dark:border-white/[0.08] dark:bg-[#191f29]/95 dark:hover:border-white/[0.16]',
        preview ? 'stub-mask-compact' : 'stub-mask-regular',
      ]"
    >
      <!-- Left Transport Identity Spine -->
      <div
        class="w-1 shrink-0 transition-all duration-300 group-hover:w-1.5"
        :class="kindMeta.spineClass"
        aria-hidden="true"
      />

      <!-- Subtle Security Guilloché / Foil Sheen -->
      <div
        class="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        :style="foilStyle"
        aria-hidden="true"
      />

      <!-- ================= MAIN TICKET FACE (LEFT) ================= -->
      <div class="relative z-10 flex min-w-0 flex-1 flex-col justify-between p-3 sm:px-4 sm:py-3.5">
        <button
          type="button"
          class="block w-full min-w-0 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 rounded-lg"
          :aria-label="`${ticketLabel(ticket.type)} ${ticket.title} ${ticket.code} · ${displayDateTime}`"
          @click="selecting ? emit('select') : emit('open')"
        >
          <!-- Top Meta Strip -->
          <div class="flex items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-1.5">
              <!-- Selection Indicator -->
              <span
                v-if="selecting"
                class="mr-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition-colors"
                :class="
                  selected
                    ? 'border-primary-500 bg-primary-500 text-white'
                    : 'border-gray-300 bg-white/80 text-transparent dark:border-gray-600 dark:bg-white/5'
                "
              >
                <Check class="h-3 w-3" />
              </span>

              <!-- Transport Badge + Code -->
              <span
                class="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[11px] font-bold tracking-wide"
                :class="kindMeta.badgeClass"
              >
                <component :is="kindMeta.icon" class="h-3 w-3 shrink-0" />
                <span>{{ ticket.code || kindMeta.shortLabel }}</span>
              </span>

              <span
                v-if="!ticket.code"
                class="text-[11px] font-medium text-gray-500 dark:text-gray-400"
              >
                {{ kindMeta.label }}
              </span>

              <span
                v-if="isFuture"
                class="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-600 dark:bg-amber-400/15 dark:text-amber-300"
              >
                <span class="h-1.5 w-1.5 rounded-full bg-amber-500 animate-pulse" />
                待启程
              </span>
            </div>

            <!-- Passenger / Seat Pill -->
            <div class="flex min-w-0 shrink-0 items-center gap-1.5 text-[11px] text-gray-500 dark:text-gray-400">
              <span v-if="seatSummary" class="hidden sm:inline truncate max-w-[110px]">
                {{ seatSummary }}
              </span>
              <span
                v-if="ticket.name"
                class="truncate max-w-[72px] rounded bg-gray-100 px-1.5 py-0.5 text-[10px] font-medium text-gray-600 dark:bg-white/[0.06] dark:text-gray-300"
              >
                {{ ticket.name }}
              </span>
            </div>
          </div>

          <!-- Center Hero Route Stage -->
          <div
            v-if="ticket.from && ticket.to"
            class="mt-2.5 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-1.5 sm:gap-2.5"
          >
            <!-- Origin -->
            <div class="min-w-0">
              <div
                class="truncate font-bold leading-snug tracking-tight text-gray-900 dark:text-white"
                :class="
                  ticket.from.length >= 5
                    ? 'text-[13px] sm:text-[15px]'
                    : 'text-[15px] sm:text-[17px]'
                "
                :title="ticket.from"
              >
                {{ ticket.from }}
              </div>
              <div class="truncate font-mono text-[9px] uppercase tracking-[0.08em] text-gray-400 dark:text-gray-500">
                {{ fromPinyin }}
              </div>
            </div>

            <!-- Transit Track Vector -->
            <div class="flex flex-col items-center justify-center px-1 sm:px-2">
              <span class="font-mono text-[9px] leading-none text-gray-400 dark:text-gray-500">
                {{ durationText || kindMeta.shortLabel }}
              </span>
              <div class="relative my-1 flex w-11 sm:w-[60px] items-center">
                <span class="h-1 w-1 rounded-full bg-gray-300 dark:bg-gray-600" />
                <span class="h-px flex-1 border-t border-dashed border-gray-300 dark:border-gray-600" />
                <component
                  :is="ticket.type === 'flight' ? Plane : ArrowRight"
                  class="mx-0.5 h-3 w-3 shrink-0 transition-transform duration-300 group-hover:translate-x-1"
                  :class="[
                    kindMeta.accentText,
                    ticket.type === 'flight' && 'rotate-45',
                  ]"
                />
                <span class="h-px flex-1 border-t border-dashed border-gray-300 dark:border-gray-600" />
                <span class="h-1.5 w-1.5 rounded-full" :class="kindMeta.dotClass" />
              </div>
              <span class="font-mono text-[9px] leading-none text-gray-400 dark:text-gray-500">
                {{ distanceKm ? `${distanceKm}km` : '—' }}
              </span>
            </div>

            <!-- Destination -->
            <div class="min-w-0 text-right">
              <div
                class="truncate font-bold leading-snug tracking-tight text-gray-900 dark:text-white"
                :class="
                  ticket.to.length >= 5
                    ? 'text-[13px] sm:text-[15px]'
                    : 'text-[15px] sm:text-[17px]'
                "
                :title="ticket.to"
              >
                {{ ticket.to }}
              </div>
              <div class="truncate font-mono text-[9px] uppercase tracking-[0.08em] text-gray-400 dark:text-gray-500">
                {{ toPinyin }}
              </div>
            </div>
          </div>

          <!-- Fallback if non-route title -->
          <div v-else class="mt-2.5">
            <div class="line-clamp-2 text-base font-bold text-gray-900 dark:text-white">
              {{ ticket.title }}
            </div>
          </div>

          <div
            v-if="hasCustomTitle"
            class="mt-1.5 truncate text-xs font-semibold text-gray-700 dark:text-gray-200"
          >
            {{ ticket.title }}
          </div>

          <!-- Bottom Time & Mobile Seat Row -->
          <div class="mt-2.5 flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-[11px] text-gray-500 dark:text-gray-400">
            <span class="font-mono tracking-tight">
              {{ displayDateTime }}
            </span>
            <span v-if="seatSummary" class="sm:hidden truncate text-[10px]">
              {{ seatSummary }}
            </span>
          </div>
        </button>

        <!-- Linked Album / Memory Chip Row -->
        <div
          v-if="!selecting && !preview && contexts.length"
          class="mt-2 flex min-w-0 items-center gap-1.5 border-t border-gray-100 pt-2 dark:border-white/[0.06]"
        >
          <RouterLink
            :to="contextLink(contexts[0]!)"
            class="inline-flex min-w-0 max-w-full items-center gap-1 rounded-full bg-primary-50/90 px-2 py-0.5 text-[11px] font-medium text-primary-600 transition-colors hover:bg-primary-200/50 dark:bg-primary-900/20 dark:text-primary-400"
          >
            <component
              :is="contexts[0]!.kind === 'album' ? Images : BookHeart"
              class="h-3 w-3 shrink-0"
            />
            <span class="truncate">{{ contexts[0]!.title }}</span>
            <ChevronRight class="h-3 w-3 shrink-0 opacity-70" />
          </RouterLink>
          <button
            v-if="contexts.length > 1"
            type="button"
            class="shrink-0 rounded-full bg-gray-100 px-1.5 py-0.5 font-mono text-[10px] text-gray-500 hover:text-gray-800 dark:bg-white/[0.06] dark:text-gray-400 dark:hover:text-white"
            @click="emit('open')"
          >
            +{{ contexts.length - 1 }}
          </button>
        </div>
      </div>

      <!-- ================= PERFORATED TEAR LINE ================= -->
      <div
        class="relative my-2.5 w-px shrink-0 border-l border-dashed border-gray-300/90 dark:border-white/[0.13]"
        aria-hidden="true"
      />

      <!-- ================= TEAR-OFF STUB (RIGHT) ================= -->
      <div
        class="relative z-10 flex shrink-0 flex-col items-center justify-between bg-gray-50/75 px-2 py-2.5 dark:bg-black/20"
        :class="preview ? 'w-[82px]' : 'w-[94px] sm:w-[108px]'"
      >
        <!-- Top Stub Row: Serial or More Menu -->
        <div class="flex w-full items-center justify-between gap-1">
          <span class="font-mono text-[9px] tracking-wider text-gray-400 dark:text-gray-500">
            #{{ stubSerial }}
          </span>
          <div v-if="!selecting && !preview" class="relative -mr-1 -mt-1">
            <button
              type="button"
              class="flex h-6 w-6 items-center justify-center rounded-full text-gray-400 transition-colors hover:bg-gray-200/70 hover:text-gray-700 dark:text-gray-500 dark:hover:bg-white/10 dark:hover:text-gray-200"
              :aria-label="`${ticket.title}的更多操作`"
              :aria-expanded="menu"
              @click.stop="menu = !menu"
            >
              <MoreHorizontal class="h-3.5 w-3.5" />
            </button>
            <AdaptiveMenu
              v-model="menu"
              title="票据操作"
              mobile-presentation="popover"
              glass
            >
              <button
                class="ts-action-row"
                @click="
                  menu = false;
                  emit('open');
                "
              >
                <Eye />查看票面与详情
              </button>
              <button
                class="ts-action-row"
                @click="
                  menu = false;
                  emit('paper');
                "
              >
                <Ticket />仿真纪念票面
              </button>
              <button
                class="ts-action-row"
                @click="
                  menu = false;
                  emit('associate');
                "
              >
                <Link />关联相册或回忆
              </button>
              <button
                class="ts-action-row"
                @click="
                  menu = false;
                  emit('edit');
                "
              >
                <Pencil />编辑
              </button>
              <button
                class="ts-action-row text-red-600 dark:text-red-400"
                @click="
                  menu = false;
                  emit('delete');
                "
              >
                <Trash2 />删除票据
              </button>
            </AdaptiveMenu>
          </div>
        </div>

        <!-- Center Stub Visual: Framed Original Photo OR Crisp Stub Barcode Stamp -->
        <button
          type="button"
          class="my-1 flex flex-col items-center justify-center focus:outline-none"
          tabindex="-1"
          aria-hidden="true"
          @click="selecting ? emit('select') : emit('open')"
        >
          <div
            v-if="ticket.photo_id && !photoFailed"
            class="relative h-12 w-16 sm:h-[52px] sm:w-[68px] overflow-hidden rounded-lg border-2 border-white bg-gray-200 shadow-sm transition-transform duration-300 group-hover:scale-105 dark:border-slate-700 dark:bg-slate-800"
          >
            <img
              :src="thumbnailUrl(ticket.photo_id, 'small')"
              alt=""
              loading="lazy"
              class="h-full w-full object-cover"
              @error="photoFailed = true"
            />
            <span
              class="absolute bottom-0.5 right-0.5 rounded bg-black/55 px-1 font-mono text-[8px] text-white"
            >
              实拍
            </span>
          </div>

          <!-- Intentional Commemorative Barcode & Postmark when no photo -->
          <div
            v-else
            class="flex flex-col items-center justify-center gap-1.5 py-1 opacity-75 transition-opacity group-hover:opacity-100"
          >
            <span
              class="rounded border px-1.5 py-0.5 font-mono text-[9px] font-bold tracking-widest"
              :class="kindMeta.stampClass"
            >
              {{ kindMeta.stampCode }}
            </span>
            <div class="flex h-4 items-stretch gap-[1.5px]">
              <span
                v-for="(w, i) in miniBarcode"
                :key="i"
                class="rounded-[0.5px] bg-gray-400/75 dark:bg-slate-500/80"
                :style="{ width: `${w}px` }"
              />
            </div>
          </div>
        </button>

        <!-- Bottom Stub Price -->
        <div class="w-full min-w-0 text-center">
          <span
            v-if="ticket.price !== null && ticket.price !== undefined"
            class="block truncate font-mono text-xs font-bold text-gray-800 dark:text-gray-100"
            :title="`¥${ticket.price}`"
          >
            ¥{{ ticket.price }}
          </span>
          <span
            v-else
            class="block font-mono text-[10px] text-gray-400 dark:text-gray-500"
          >
            纪念券
          </span>
        </div>
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import { pinyin } from "pinyin-pro";
import {
  Check,
  MoreHorizontal,
  Eye,
  Ticket,
  Link,
  Pencil,
  Trash2,
  Images,
  BookHeart,
  ChevronRight,
  TrainFront,
  Plane,
  ArrowRight,
} from "lucide-vue-next";
import AdaptiveMenu from "@/components/ui/AdaptiveMenu.vue";
import {
  contextLink,
  ticketLabel,
  type WalletTicket,
} from "@/types/ticketWallet";
import { transportKind, formatTravelDuration } from "@/utils/ticketStatistics";
import { thumbnailUrl } from "@/utils/mediaUrl";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";

const props = defineProps<{
  ticket: WalletTicket;
  selecting?: boolean;
  selected?: boolean;
  preview?: boolean;
  compact?: boolean;
  showYear?: boolean;
}>();

const hasCustomTitle = computed(() => {
  const { from, to, title } = props.ticket;
  if (!from || !to || !title) return false;
  const normalized = title.trim();
  return (
    normalized !== `${from} → ${to}` &&
    normalized !== `${from}-${to}` &&
    normalized !== `${from} - ${to}`
  );
});

const emit = defineEmits<{
  open: [];
  select: [];
  associate: [];
  edit: [];
  delete: [];
  paper: [];
}>();

const store = useTicketWalletStore();
const menu = ref(false);
const photoFailed = ref(false);

watch(
  () => props.ticket.photo_id,
  () => {
    photoFailed.value = false;
  },
);

const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
const finePointer = useMediaQuery("(pointer: fine)");

const rx = ref(0);
const ry = ref(0);
const mx = ref(50);
const my = ref(50);

function onPointerMove(e: PointerEvent) {
  if (!finePointer.value || reducedMotion.value || props.preview) return;
  const el = e.currentTarget as HTMLElement;
  const rect = el.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const nx = (e.clientX - rect.left) / rect.width;
  const ny = (e.clientY - rect.top) / rect.height;
  ry.value = (nx - 0.5) * 5;
  rx.value = (0.5 - ny) * 4;
  mx.value = Math.round(nx * 100);
  my.value = Math.round(ny * 100);
}

function onPointerLeave() {
  rx.value = 0;
  ry.value = 0;
}

const cardMotionStyle = computed(() => {
  if (reducedMotion.value || (!rx.value && !ry.value)) return undefined;
  return {
    transform: `perspective(900px) rotateX(${rx.value.toFixed(2)}deg) rotateY(${ry.value.toFixed(2)}deg) translateY(-2px)`,
  };
});

const foilStyle = computed(() => ({
  background: `radial-gradient(circle 180px at ${mx.value}% ${my.value}%, rgba(var(--theme-rgb), 0.09), transparent 75%)`,
}));

const contexts = computed(() => [
  ...(props.ticket.albums || []),
  ...(props.ticket.memories || []),
]);

const kind = computed(() => transportKind(props.ticket));

const kindMeta = computed(() => {
  if (kind.value === "flight") {
    return {
      icon: Plane,
      label: "机票",
      shortLabel: "航班",
      stampCode: "登机牌",
      spineClass: "bg-gradient-to-b from-indigo-500 via-violet-500 to-sky-400",
      badgeClass:
        "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300",
      accentText: "text-indigo-500 dark:text-indigo-400",
      dotClass: "bg-indigo-500",
      stampClass:
        "border-indigo-400/50 text-indigo-600 dark:border-indigo-400/40 dark:text-indigo-300",
    };
  }
  if (kind.value === "highspeed") {
    return {
      icon: TrainFront,
      label: "高铁动车",
      shortLabel: "高铁",
      stampCode: "高铁票",
      spineClass: "bg-gradient-to-b from-sky-400 via-sky-500 to-cyan-500",
      badgeClass:
        "bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300",
      accentText: "text-sky-500 dark:text-sky-400",
      dotClass: "bg-sky-500",
      stampClass:
        "border-sky-400/50 text-sky-600 dark:border-sky-400/40 dark:text-sky-300",
    };
  }
  return {
    icon: TrainFront,
    label: "普速列车",
    shortLabel: "普速",
    stampCode: "火车票",
    spineClass: "bg-gradient-to-b from-emerald-500 via-teal-500 to-amber-500",
    badgeClass:
      "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
    accentText: "text-emerald-600 dark:text-emerald-400",
    dotClass: "bg-emerald-500",
    stampClass:
      "border-emerald-500/50 text-emerald-700 dark:border-emerald-400/40 dark:text-emerald-300",
  };
});

const isFuture = computed(() => {
  if (!props.ticket.date_time) return false;
  return new Date(props.ticket.date_time).getTime() > Date.now();
});

const distanceKm = computed(() => {
  const raw =
    props.ticket.distance || store.stats[props.ticket.key]?.distance_km || 0;
  return raw > 0 ? Math.round(raw) : 0;
});

const durationText = computed(() => {
  const mins =
    props.ticket.duration ||
    store.stats[props.ticket.key]?.duration_minutes ||
    0;
  return mins > 0 ? formatTravelDuration(mins) : "";
});

const seatSummary = computed(() => {
  if (props.ticket.type !== "train") return "";
  const parts = [
    props.ticket.carriage ? `${props.ticket.carriage}车` : "",
    props.ticket.seat_num || "",
    props.ticket.seat_type || "",
  ].filter(Boolean);
  return parts.join(" ");
});

const displayDateTime = computed(() => {
  if (!props.ticket.date_time) return "日期待补充";
  const d = new Date(props.ticket.date_time);
  if (Number.isNaN(d.getTime())) return props.ticket.date_time;
  return d.toLocaleString("zh-CN", {
    year: props.showYear ? "numeric" : undefined,
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
});

const fromPinyin = computed(() =>
  props.ticket.from
    ? pinyin(props.ticket.from, { toneType: "none", separator: " ", v: true })
    : "",
);
const toPinyin = computed(() =>
  props.ticket.to
    ? pinyin(props.ticket.to, { toneType: "none", separator: " ", v: true })
    : "",
);

const stubSerial = computed(() =>
  String(props.ticket.id || "0000")
    .slice(-4)
    .toUpperCase()
    .padStart(4, "0"),
);

const miniBarcode = computed(() => {
  const s = `${props.ticket.key}:${props.ticket.code}`;
  const arr: number[] = [];
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = (h * 33) ^ s.charCodeAt(i);
  for (let i = 0; i < 13; i++) {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    arr.push((Math.abs(h) % 2) + 1);
  }
  return arr;
});
</script>

<style scoped>
.ticket-stub-shell {
  filter: drop-shadow(0 3px 10px rgb(15 23 42 / 0.05));
  transition:
    transform 200ms cubic-bezier(0.22, 1, 0.36, 1),
    filter 200ms ease;
  will-change: transform;
}
:global(html.dark) .ticket-stub-shell {
  filter: drop-shadow(0 6px 16px rgb(0 0 0 / 0.28));
}
.ticket-stub-shell:hover {
  filter: drop-shadow(0 10px 24px rgb(15 23 42 / 0.1));
}
:global(html.dark) .ticket-stub-shell:hover {
  filter: drop-shadow(0 12px 28px rgb(0 0 0 / 0.45));
}
.ticket-stub-shell:active {
  transform: scale(0.988);
}

/* True transparent semicircular punch-out holes at the tear line! */
.stub-mask-regular {
  --notch-x: calc(100% - 94px);
  -webkit-mask-image:
    radial-gradient(circle 6.5px at var(--notch-x) 0px, transparent 96%, #000 100%),
    radial-gradient(circle 6.5px at var(--notch-x) 100%, transparent 96%, #000 100%);
  -webkit-mask-composite: source-in;
  mask-image:
    radial-gradient(circle 6.5px at var(--notch-x) 0px, transparent 96%, #000 100%),
    radial-gradient(circle 6.5px at var(--notch-x) 100%, transparent 96%, #000 100%);
  mask-composite: intersect;
}
@media (min-width: 640px) {
  .stub-mask-regular {
    --notch-x: calc(100% - 108px);
  }
}
.stub-mask-compact {
  --notch-x: calc(100% - 82px);
  -webkit-mask-image:
    radial-gradient(circle 6px at var(--notch-x) 0px, transparent 96%, #000 100%),
    radial-gradient(circle 6px at var(--notch-x) 100%, transparent 96%, #000 100%);
  -webkit-mask-composite: source-in;
  mask-image:
    radial-gradient(circle 6px at var(--notch-x) 0px, transparent 96%, #000 100%),
    radial-gradient(circle 6px at var(--notch-x) 100%, transparent 96%, #000 100%);
  mask-composite: intersect;
}
</style>
