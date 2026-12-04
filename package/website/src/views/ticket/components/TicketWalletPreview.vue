<template>
  <div v-if="store.error" class="ts-surface p-4 text-sm">
    {{ store.error }}
    <button class="ts-button" @click="store.fetch()">重试</button>
  </div>
  <p
    v-else-if="store.loading && !store.items.length"
    class="text-sm text-gray-500 dark:text-gray-400"
  >
    正在加载票夹…
  </p>
  <template v-else-if="store.items.length">
    <HorizontalStrip
      label="票夹"
      strip-class="ticket-preview-strip"
      class="md:hidden"
    >
      <div
        v-for="ticket in store.items.slice(0, 6)"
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
        v-for="ticket in store.items.slice(0, 6)"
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
import { onMounted } from "vue";
import { useRouter } from "vue-router";
import WalletTicketCard from "./WalletTicketCard.vue";
import HorizontalStrip from "@/components/ui/HorizontalStrip.vue";
import { Ticket } from "lucide-vue-next";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";
import { ticketLink } from "@/types/ticketWallet";
const router = useRouter();
const store = useTicketWalletStore();
onMounted(() => store.fetch());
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
