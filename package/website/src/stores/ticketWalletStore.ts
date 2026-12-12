import { defineStore } from "pinia";
import { ref } from "vue";
import { ticketWalletApi } from "@/api/ticketWallet";
import type { WalletTicket } from "@/types/ticketWallet";

export const useTicketWalletStore = defineStore("ticket-wallet", () => {
  const items = ref<WalletTicket[]>([]);
  const loading = ref(false);
  const error = ref("");
  const revision = ref(0);
  const hasLoaded = ref(false);
  const stale = ref(false);
  const stats = ref<
    Record<string, { distance_km: number; duration_minutes: number }>
  >({});
  const browse = ref({
    filters: {
      type: "all",
      start: "",
      end: "",
      linked: "all",
      person: "",
      album: "",
      memory: "",
      sort: "date",
    },
    search: "",
    visibleLimit: 50,
  });
  const scrollPositions = new Map<string, number>();
  let pending: Promise<void> | null = null;
  let generation = 0;
  async function fetch() {
    if (pending) return pending;
    const current = ++generation;
    const request = (async () => {
      loading.value = true;
      error.value = "";
      try {
        const pageSize = 1000;
        const firstPage = await ticketWalletApi.list({
          skip: 0,
          limit: pageSize,
        });
        if (current !== generation) return;
        const firstItems = Array.isArray(firstPage?.items)
          ? firstPage.items
          : Array.isArray(firstPage)
            ? firstPage
            : [];
        const all: WalletTicket[] = [...firstItems];
        const total =
          typeof firstPage?.total === "number" ? firstPage.total : all.length;
        if (firstItems.length > 0 && all.length < total) {
          const offsets: number[] = [];
          for (let skip = all.length; skip < total; skip += pageSize) {
            offsets.push(skip);
          }
          const restPages = await Promise.all(
            offsets.map((skip) =>
              ticketWalletApi.list({ skip, limit: pageSize }),
            ),
          );
          if (current !== generation) return;
          for (const page of restPages) {
            const pageItems = Array.isArray(page?.items)
              ? page.items
              : Array.isArray(page)
                ? page
                : [];
            all.push(...pageItems);
          }
        }
        items.value = all;
        hasLoaded.value = true;
        stale.value = false;
        void loadStats(all, current);
      } catch {
        if (current === generation) error.value = "票据加载失败，请重试";
      } finally {
        if (current === generation) loading.value = false;
      }
    })();
    pending = request;
    try {
      await request;
    } finally {
      if (pending === request) pending = null;
    }
  }
  async function loadStats(all: WalletTicket[], current: number) {
    try {
      if (!all.some((item) => item.type === "train")) return;
      const data = await ticketWalletApi.transportStats(all);
      if (current === generation)
        stats.value = Object.fromEntries(data.map((item) => [item.id, item]));
    } catch {
      /* Optional enrichment must not block the wallet. */
    }
  }
  function reset() {
    generation++;
    pending = null;
    items.value = [];
    stats.value = {};
    loading.value = false;
    error.value = "";
    hasLoaded.value = false;
    stale.value = false;
    browse.value.filters = {
      type: "all",
      start: "",
      end: "",
      linked: "all",
      person: "",
      album: "",
      memory: "",
      sort: "date",
    };
    browse.value.search = "";
    browse.value.visibleLimit = 50;
    scrollPositions.clear();
  }
  function invalidate() {
    stale.value = true;
    revision.value++;
  }
  async function ensureLoaded() {
    if (hasLoaded.value && !stale.value && !error.value) return;
    await fetch();
  }
  async function changed() {
    stale.value = true;
    revision.value++;
    if (pending) await pending;
    await fetch();
  }
  return {
    items,
    loading,
    error,
    revision,
    hasLoaded,
    stale,
    stats,
    browse,
    scrollPositions,
    fetch,
    ensureLoaded,
    invalidate,
    changed,
    reset,
  };
});
