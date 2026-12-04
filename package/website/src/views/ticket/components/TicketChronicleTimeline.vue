<template>
  <div class="chronicle-timeline space-y-9">
    <section
      v-for="group in groups"
      :key="group.key"
      :aria-label="group.title"
      class="relative"
    >
      <!-- Chapter Milestone Header -->
      <div class="sticky top-[104px] lg:top-[64px] z-20 mb-4 flex flex-wrap items-center justify-between gap-2 py-1">
        <div
          class="inline-flex items-center gap-2.5 rounded-full border border-gray-200/90 bg-white/90 px-3.5 py-1.5 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-[#181e28]/90"
        >
          <span class="h-2 w-2 rounded-full bg-primary-500" />
          <h2 class="text-sm sm:text-base font-bold tracking-tight text-gray-900 dark:text-white">
            {{ group.title }}
          </h2>
          <span class="font-mono text-xs text-gray-400 dark:text-gray-500">
            · {{ group.total }} 程
          </span>
        </div>

        <div
          v-if="groupStats(group.items).km > 0 || groupStats(group.items).spend > 0"
          class="hidden sm:flex items-center gap-3 rounded-full bg-gray-100/80 px-3 py-1 font-mono text-xs text-gray-500 dark:bg-white/[0.05] dark:text-gray-400"
        >
          <span v-if="groupStats(group.items).km > 0">
            {{ groupStats(group.items).km.toLocaleString('zh-CN') }} km
          </span>
          <span v-if="groupStats(group.items).spend > 0">
            ¥{{ Math.round(groupStats(group.items).spend).toLocaleString('zh-CN') }}
          </span>
        </div>
      </div>

      <!-- Vertical Track & Station Nodes -->
      <div class="relative pl-4 sm:pl-28">
        <!-- Continuous Railway / Flight Spine -->
        <div
          class="pointer-events-none absolute bottom-4 left-[7px] sm:left-[94px] top-3 w-0.5 bg-gradient-to-b from-primary-500/50 via-gray-300/70 to-transparent dark:via-white/[0.12]"
          aria-hidden="true"
        />

        <div
          v-for="(ticket, idx) in group.items"
          :key="ticket.key"
          class="relative pb-4 last:pb-0"
        >
          <!-- Connected Trip Transfer Connector (when adjacent tickets are <= 36h apart) -->
          <div
            v-if="idx > 0 && transferGapHours(group.items[idx - 1]!, ticket) !== null"
            class="mb-3 flex items-center gap-2 pl-3 sm:pl-5"
          >
            <span
              class="inline-flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-50/90 px-2.5 py-0.5 font-mono text-[10px] font-medium text-amber-700 dark:border-amber-400/25 dark:bg-amber-500/10 dark:text-amber-300"
            >
              <GitCommitHorizontal class="h-3 w-3" />
              联程印记 · 相隔 {{ transferGapHours(group.items[idx - 1]!, ticket) }}h
            </span>
          </div>

          <!-- Desktop Left Date/Time Stamp -->
          <div
            class="hidden sm:flex absolute -left-28 top-4 w-[82px] flex-col items-end pr-2 text-right"
          >
            <span class="font-mono text-xs font-bold text-gray-800 dark:text-gray-200">
              {{ shortDay(ticket.date_time) }}
            </span>
            <span class="font-mono text-[11px] text-gray-400 dark:text-gray-500">
              {{ shortTime(ticket.date_time) }}
            </span>
          </div>

          <!-- Station Node Dot on the Spine -->
          <span
            class="absolute -left-[13px] sm:-left-[23px] top-5 flex h-3.5 w-3.5 items-center justify-center rounded-full border-2 border-white shadow-sm dark:border-[#151a23]"
            :class="nodeColor(ticket)"
            aria-hidden="true"
          />

          <!-- Ticket Stub Card (constrained to comfortable reading width on ultrawide) -->
          <div class="max-w-3xl pl-2 sm:pl-4">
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
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { GitCommitHorizontal } from "lucide-vue-next";
import WalletTicketCard from "./WalletTicketCard.vue";
import type { TicketGroup } from "./TicketStackPocket.vue";
import type { WalletTicket } from "@/types/ticketWallet";
import { transportKind } from "@/utils/ticketStatistics";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";

defineProps<{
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

function nodeColor(ticket: WalletTicket) {
  const kind = transportKind(ticket);
  if (kind === "flight") return "bg-indigo-500";
  if (kind === "highspeed") return "bg-sky-500";
  return "bg-emerald-500";
}

function shortDay(dt: string | null) {
  if (!dt) return "待补充";
  const d = new Date(dt);
  if (Number.isNaN(d.getTime())) return dt.slice(5, 10);
  return `${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")}`;
}

function shortTime(dt: string | null) {
  if (!dt) return "";
  const time = dt.slice(11, 16);
  return /^\d{2}:\d{2}$/.test(time) ? time : "";
}

function transferGapHours(newer: WalletTicket, older: WalletTicket): number | null {
  if (!newer.date_time || !older.date_time) return null;
  const t1 = new Date(newer.date_time).getTime();
  const t2 = new Date(older.date_time).getTime();
  if (Number.isNaN(t1) || Number.isNaN(t2)) return null;
  const diffHours = Math.abs(t1 - t2) / 3600000;
  if (diffHours > 0 && diffHours <= 36) {
    return Math.max(1, Math.round(diffHours));
  }
  return null;
}

function groupStats(items: WalletTicket[]) {
  let km = 0;
  let spend = 0;
  for (const item of items) {
    km += Number(item.distance || store.stats[item.key]?.distance_km || 0);
    if (item.price && item.price > 0) spend += Number(item.price);
  }
  return { km: Math.round(km), spend };
}
</script>
