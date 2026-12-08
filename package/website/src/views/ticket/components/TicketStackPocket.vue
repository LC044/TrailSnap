<template>
  <div class="grid items-start gap-5 md:grid-cols-2 2xl:grid-cols-3">
    <section
      v-for="group in groups"
      :key="group.key"
      :aria-label="group.title"
      class="pass-pocket relative overflow-hidden rounded-[26px] border border-gray-200/90 bg-gradient-to-b from-gray-100/90 via-gray-50/90 to-white/95 p-3.5 sm:p-4 shadow-[inset_0_1px_0_rgb(255_255_255/0.8),0_8px_26px_rgb(15_23_42/0.05)] transition-all duration-300 dark:border-white/[0.08] dark:from-[#171c26] dark:via-[#141922] dark:to-[#11151d] dark:shadow-[inset_0_1px_0_rgb(255_255_255/0.06),0_14px_34px_rgb(0_0_0/0.32)]"
      :class="
        isExpanded(group.key) && group.items.length > 4
          ? 'md:col-span-2 2xl:col-span-3'
          : ''
      "
    >
      <!-- Subtle Stitched Leather / Linen Inner Rim -->
      <div
        class="pointer-events-none absolute inset-1.5 rounded-[20px] border border-dashed border-gray-300/55 dark:border-white/[0.06]"
        aria-hidden="true"
      />

      <!-- Pocket Header -->
      <div class="relative z-10 mb-3 flex items-center justify-between gap-2 px-1">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <h2 class="truncate text-base font-bold tracking-tight text-gray-900 dark:text-white">
              {{ group.title }}
            </h2>
            <span
              class="shrink-0 rounded-full bg-white/90 px-2 py-0.5 font-mono text-[11px] font-semibold text-gray-600 shadow-sm dark:bg-white/[0.08] dark:text-gray-300"
            >
              {{ group.total }} 张
            </span>
          </div>
          <p
            v-if="pocketDistance(group.items) > 0"
            class="mt-0.5 font-mono text-[11px] text-gray-400 dark:text-gray-500"
          >
            本袋累计 {{ pocketDistance(group.items).toLocaleString('zh-CN') }} km
          </p>
        </div>

        <button
          v-if="group.items.length > 1 && !selecting"
          type="button"
          class="inline-flex shrink-0 items-center gap-1 rounded-full border border-gray-200/80 bg-white/85 px-2.5 py-1 text-[11px] font-medium text-gray-600 transition-all hover:border-primary-500/40 hover:text-primary-600 active:scale-95 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-300 dark:hover:text-primary-400"
          @click="togglePocket(group.key)"
        >
          <Layers class="h-3 w-3" />
          <span>{{ isExpanded(group.key) ? '收拢入袋' : '展开票袋' }}</span>
        </button>
      </div>

      <!-- Case A: Expanded Multi-Column Flat Tray (when expanded & >4 tickets) -->
      <div
        v-if="isExpanded(group.key) && group.items.length > 4"
        class="relative z-10 grid gap-3 md:grid-cols-2 2xl:grid-cols-3"
      >
        <WalletTicketCard
          v-for="ticket in group.items"
          :key="ticket.key"
          :ticket="ticket"
          :selecting="selecting"
          :selected="selected.includes(ticket.key)"
          @open="emit('open', ticket)"
          @select="emit('select', ticket.key)"
          @associate="emit('associate', ticket)"
          @edit="emit('edit', ticket)"
          @delete="emit('delete', ticket)"
          @paper="emit('paper', ticket)"
        />
      </div>

      <!-- Case B: Tactile Overlapping Pass Stack (capped at 5 cards when collapsed so heavy months stay balanced!) -->
      <div
        v-else
        class="relative z-10 flex flex-col transition-all duration-300"
        :class="
          !isExpanded(group.key) &&
          activePeek[group.key] !== undefined &&
          activePeek[group.key]! < visibleStackItems(group).length - 1
            ? 'pb-16'
            : 'pb-1'
        "
        @pointerleave="onStackLeave(group.key)"
      >
        <div
          v-for="(ticket, idx) in visibleStackItems(group)"
          :key="ticket.key"
          class="stack-slot relative transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]"
          :style="slotStyle(group.key, idx, visibleStackItems(group).length)"
          @pointerenter="onSlotHover(group.key, idx)"
          @click.capture="onSlotClickCapture($event, group.key, idx, visibleStackItems(group).length)"
        >
          <WalletTicketCard
            :ticket="ticket"
            :selecting="selecting"
            :selected="selected.includes(ticket.key)"
            @open="emit('open', ticket)"
            @select="emit('select', ticket.key)"
            @associate="emit('associate', ticket)"
            @edit="emit('edit', ticket)"
            @delete="emit('delete', ticket)"
            @paper="emit('paper', ticket)"
          />
        </div>

        <!-- Stacked Deck Edge Effect when more than 5 tickets are tucked inside -->
        <div
          v-if="!isExpanded(group.key) && hiddenCount(group) > 0"
          class="pointer-events-none mx-3 -mt-1 flex flex-col items-center"
          aria-hidden="true"
        >
          <div class="h-1.5 w-full rounded-b-xl border-x border-b border-gray-300/70 bg-white/80 dark:border-white/10 dark:bg-white/[0.04]" />
          <div class="mx-2 h-1.5 w-[calc(100%-16px)] rounded-b-xl border-x border-b border-gray-300/50 bg-white/60 dark:border-white/[0.07] dark:bg-white/[0.025]" />
        </div>
      </div>

      <!-- Tactile Pocket Bottom Lip (when stacked with >1 items) -->
      <button
        v-if="group.items.length > 1 && !isExpanded(group.key) && !selecting"
        type="button"
        class="relative z-20 mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-xl border border-gray-200/75 bg-white/80 py-1.5 text-[11px] font-medium text-gray-500 backdrop-blur-md transition-colors hover:border-primary-500/35 hover:text-primary-600 dark:border-white/[0.07] dark:bg-white/[0.04] dark:text-gray-400 dark:hover:text-primary-400"
        @click="togglePocket(group.key)"
      >
        <span v-if="hiddenCount(group) > 0">
          展开票袋全部 {{ group.items.length }} 张（袋底尚有 {{ hiddenCount(group) }} 张）
        </span>
        <span v-else>
          轻触展开全部 {{ group.items.length }} 张票根
        </span>
        <ChevronDown class="h-3.5 w-3.5" />
      </button>
    </section>
  </div>
</template>

<script setup lang="ts">
import { reactive } from "vue";
import { useMediaQuery } from "@vueuse/core";
import { Layers, ChevronDown } from "lucide-vue-next";
import WalletTicketCard from "./WalletTicketCard.vue";
import type { WalletTicket } from "@/types/ticketWallet";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";

export interface TicketGroup {
  key: string;
  title: string;
  total: number;
  items: WalletTicket[];
}

const MAX_COLLAPSED_STACK = 5;

const props = defineProps<{
  groups: TicketGroup[];
  selecting?: boolean;
  selected: string[];
}>();

const emit = defineEmits<{
  open: [ticket: WalletTicket];
  select: [key: string];
  associate: [ticket: WalletTicket];
  edit: [ticket: WalletTicket];
  delete: [ticket: WalletTicket];
  paper: [ticket: WalletTicket];
}>();

const store = useTicketWalletStore();
const finePointer = useMediaQuery("(pointer: fine)");

const expandedMap = reactive<Record<string, boolean>>({});
const activePeek = reactive<Record<string, number | undefined>>({});

function isExpanded(groupKey: string) {
  return Boolean(props.selecting || expandedMap[groupKey]);
}

function visibleStackItems(group: TicketGroup) {
  return isExpanded(group.key)
    ? group.items
    : group.items.slice(0, MAX_COLLAPSED_STACK);
}

function hiddenCount(group: TicketGroup) {
  return Math.max(0, group.items.length - MAX_COLLAPSED_STACK);
}

function togglePocket(groupKey: string) {
  expandedMap[groupKey] = !expandedMap[groupKey];
  activePeek[groupKey] = undefined;
}

function onSlotHover(groupKey: string, idx: number) {
  if (!finePointer.value || isExpanded(groupKey)) return;
  activePeek[groupKey] = idx;
}

function onStackLeave(groupKey: string) {
  if (!finePointer.value) return;
  activePeek[groupKey] = undefined;
}

function onSlotClickCapture(
  event: MouseEvent,
  groupKey: string,
  idx: number,
  total: number,
) {
  if (
    !finePointer.value &&
    !isExpanded(groupKey) &&
    idx < total - 1 &&
    activePeek[groupKey] !== idx
  ) {
    event.stopPropagation();
    event.preventDefault();
    activePeek[groupKey] = idx;
  }
}

function slotStyle(groupKey: string, idx: number, total: number) {
  if (isExpanded(groupKey) || total <= 1) {
    return {
      marginTop: idx === 0 ? "0px" : "10px",
      zIndex: String(idx + 1),
    };
  }
  const peekIdx = activePeek[groupKey];
  let translateY = 0;
  if (peekIdx !== undefined) {
    if (idx === peekIdx && idx < total - 1) {
      translateY = -6;
    } else if (idx > peekIdx) {
      translateY = 66;
    }
  }
  return {
    marginTop: idx === 0 ? "0px" : "-68px",
    zIndex: String(idx + 1),
    transform: translateY ? `translateY(${translateY}px)` : undefined,
  };
}

function pocketDistance(items: WalletTicket[]) {
  let sum = 0;
  for (const item of items) {
    sum += Number(item.distance || store.stats[item.key]?.distance_km || 0);
  }
  return Math.round(sum);
}
</script>
