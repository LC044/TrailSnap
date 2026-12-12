<template>
  <div v-if="previewError" class="ts-surface p-4 text-sm">
    {{ previewError }}
    <button class="ts-button" @click="loadPreview(true)">重试</button>
  </div>
  <p
    v-else-if="previewLoading && !displayItems.length"
    class="text-sm text-gray-500 dark:text-gray-400"
  >
    正在加载票夹…
  </p>
  <template v-else-if="displayItems.length">
    <HorizontalStrip
      label="票夹"
      strip-class="ticket-preview-strip"
      class="md:hidden"
    >
      <div
        v-for="ticket in displayItems"
        :key="ticket.key"
        class="ticket-preview-item"
      >
        <WalletTicketCard
          :ticket="ticket"
          preview
          @open="router.push(ticketLink(ticket))"
        />
      </div>
    </HorizontalStrip>
    <div class="hidden gap-3 md:grid md:grid-cols-2 xl:grid-cols-3">
      <WalletTicketCard
        v-for="ticket in displayItems"
        :key="ticket.key"
        :ticket="ticket"
        preview
        @open="router.push(ticketLink(ticket))"
      />
    </div>
  </template>
  <div v-else class="ts-surface flex flex-wrap items-center gap-3 p-4">
    <Ticket class="h-7 w-7 text-primary-500" />
    <p class="text-sm text-gray-500 dark:text-gray-400">
      留下一张票据，找回一段经历
    </p>
    <RouterLink
      to="/ticket?add=true"
      class="ts-button ts-button-ghost text-primary-600 dark:text-primary-400"
      >新增票据</RouterLink
    >
  </div>
</template>
<script setup lang="ts">
import { computed, onActivated, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import WalletTicketCard from "./WalletTicketCard.vue";
import HorizontalStrip from "@/components/ui/HorizontalStrip.vue";
import { Ticket } from "lucide-vue-next";
import { ticketWalletApi } from "@/api/ticketWallet";
import { useDataRevisionStore } from "@/stores/dataRevisionStore";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";
import { ticketLink, type WalletTicket } from "@/types/ticketWallet";
const router = useRouter();
const store = useTicketWalletStore();
const revisionStore = useDataRevisionStore();
const localPreview = ref<WalletTicket[]>([]);
const previewLoading = ref(false);
const previewError = ref("");
let previewFetchedAt = 0;
let syncedTicketsRev = -1;

const displayItems = computed(() =>
  store.hasLoaded && !store.stale ? store.items.slice(0, 6) : localPreview.value.slice(0, 6),
);

async function loadPreview(force = false) {
  const targetRev = revisionStore.revisions.tickets;
  if (store.hasLoaded && !store.stale && !force) {
    syncedTicketsRev = targetRev;
    return;
  }
  const withinFallbackTtl = revisionStore.sseConnected || Date.now() - previewFetchedAt < 60_000;
  if (!force && previewFetchedAt > 0 && syncedTicketsRev === targetRev && withinFallbackTtl && !previewError.value) {
    return;
  }
  if (previewLoading.value) return;
  previewLoading.value = true;
  previewError.value = "";
  try {
    const res = await ticketWalletApi.list({ skip: 0, limit: 6 });
    localPreview.value = Array.isArray(res?.items)
      ? res.items
      : Array.isArray(res)
        ? res
        : [];
    previewFetchedAt = Date.now();
    syncedTicketsRev = targetRev;
  } catch {
    previewError.value = "票据加载失败，请重试";
  } finally {
    previewLoading.value = false;
  }
}

watch(
  () => [store.revision, revisionStore.revisions.tickets] as const,
  () => {
    previewFetchedAt = 0;
  },
);

onMounted(() => void loadPreview());
onActivated(() => void loadPreview());
</script>
<style scoped>
:deep(.ticket-preview-strip) {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  scroll-snap-type: x proximity;
  scrollbar-width: none;
  padding: 4px 2px 8px;
}
:deep(.ticket-preview-strip)::-webkit-scrollbar {
  display: none;
}
.ticket-preview-item {
  flex: 0 0 min(84vw, 310px);
  min-width: 0;
  scroll-snap-align: start;
}
</style>
