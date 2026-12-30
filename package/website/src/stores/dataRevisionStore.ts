import { computed, reactive, ref } from 'vue';
import { defineStore } from 'pinia';

export type DomainName =
  | 'photos'
  | 'albums'
  | 'faces'
  | 'locations'
  | 'memories'
  | 'tickets';

export const ALL_DOMAINS: readonly DomainName[] = [
  'photos',
  'albums',
  'faces',
  'locations',
  'memories',
  'tickets',
] as const;

/**
 * Tasks that add, remove, move, or re-date photos in the primary timeline grid.
 */
export const STRUCTURAL_PHOTO_TASKS = new Set<string>([
  'SCAN_FOLDER',
  'SCAN_ALBUM',
  'REMOVE_GALLERY',
  'PROCESS_BASIC',
  'GENERATE_THUMBNAIL',
  'ORGANIZE_PHOTOS',
  'BATCH_RENAME',
  'BATCH_TIME_FROM_FILENAME',
]);

/**
 * Tasks that enrich metadata/AI tags without changing timeline photo counts or order.
 * During background execution these must NOT force full timeline grid reloads.
 */
export const ENRICHMENT_PHOTO_TASKS = new Set<string>([
  'EXTRACT_METADATA',
  'REBUILD_METADATA',
  'CLASSIFY_IMAGE',
  'CLASSIFY_IMAGE_CLIP',
  'RECOGNIZE_FACE',
  'CLUSTER_FACES',
  'OCR',
  'IMAGE_EMBEDDING',
  'IMAGE_SCORE',
  'VISUAL_DESCRIPTION',
  'EXTRACT_EMOTION',
  'SCAN_PANORAMA',
  'RECOGNIZE_TICKET',
  'ASSOCIATE_JOURNEYS',
  'DISCOVER_CHAPTERS',
]);

const SCAN_BURST_WINDOW_MS = 12_000;
const SCAN_BURST_QUIET_MS = 10_000;

export function inferDomainsFromMutationUrl(rawUrl?: string): DomainName[] {
  if (!rawUrl) return [];
  const path = rawUrl.split('?')[0] || '';
  // Read-only POST query endpoints that do not mutate state
  if (
    path.startsWith('/api/search') ||
    path.endsWith('/preview') ||
    path.endsWith('/cover-options') ||
    path.startsWith('/api/auth/') ||
    path.startsWith('/api/notifications/')
  ) {
    return [];
  }
  if (
    path.startsWith('/api/photos') ||
    path.startsWith('/api/metadata') ||
    path.startsWith('/api/privacy') ||
    path.startsWith('/api/toolbox') ||
    path.startsWith('/api/daily-frame') ||
    path.startsWith('/api/index')
  ) {
    return ['photos', 'albums', 'faces', 'locations', 'memories'];
  }
  if (path.startsWith('/api/albums')) {
    return ['albums', 'photos', 'tickets'];
  }
  if (path.startsWith('/api/faces')) {
    return ['faces', 'albums', 'photos', 'memories'];
  }
  if (path.startsWith('/api/locations') || path.startsWith('/api/location-stats')) {
    return ['locations', 'albums', 'photos'];
  }
  if (path.startsWith('/api/memories') || path.startsWith('/api/chapters')) {
    return ['memories', 'tickets'];
  }
  if (
    path.startsWith('/api/ticket-wallet') ||
    path.startsWith('/api/train-ticket') ||
    path.startsWith('/api/flight-ticket')
  ) {
    return ['tickets', 'memories', 'albums'];
  }
  if (path.startsWith('/api/classifications') || path.startsWith('/api/clip-classifications')) {
    return ['photos', 'albums'];
  }
  return [];
}

export const useDataRevisionStore = defineStore('dataRevision', () => {
  const initialSeed = 1;
  const revisions = reactive<Record<DomainName, number>>({
    photos: initialSeed,
    albums: initialSeed,
    faces: initialSeed,
    locations: initialSeed,
    memories: initialSeed,
    tickets: initialSeed,
  });

  const sseConnected = ref(false);
  const analysisUpdates = ref<string[]>([]);
  const activeScanTaskIds = reactive(new Set<string>());
  const recentStructuralTimestamps = ref<number[]>([]);
  const burstHoldUntil = ref(0);
  let burstClearTimer: ReturnType<typeof setTimeout> | null = null;

  const isScanBurstActive = computed<boolean>(() => {
    if (activeScanTaskIds.size > 0) return true;
    return burstHoldUntil.value > Date.now();
  });

  function scheduleBurstDecay(now = Date.now()) {
    if (burstClearTimer !== null) {
      clearTimeout(burstClearTimer);
      burstClearTimer = null;
    }
    const remaining = burstHoldUntil.value - now;
    if (remaining > 0) {
      burstClearTimer = setTimeout(() => {
        burstClearTimer = null;
        if (activeScanTaskIds.size === 0 && Date.now() >= burstHoldUntil.value) {
          burstHoldUntil.value = 0;
          recentStructuralTimestamps.value = [];
        }
      }, remaining + 50);
    }
  }

  function applyServerRevisions(
    serverRevs?: Partial<Record<DomainName, number>> | null,
  ) {
    if (!serverRevs || typeof serverRevs !== 'object') return;
    for (const domain of ALL_DOMAINS) {
      const incoming = Number(serverRevs[domain]);
      if (Number.isFinite(incoming) && incoming > revisions[domain]) {
        revisions[domain] = incoming;
      }
    }
  }

  function bumpLocalDomains(domains: Iterable<DomainName>) {
    const nowRev = Date.now();
    for (const domain of domains) {
      if (domain in revisions) {
        revisions[domain] = Math.max(revisions[domain] + 1, nowRev);
      }
    }
  }

  function observeTaskEvents(events: Array<{ event: string; data: any }>, now = Date.now()) {
    let structuralCompletions = 0;
    const updated = new Set<string>();
    for (const { event, data } of events) {
      if (!event.startsWith('task.') || !data) continue;
      const type = String(data.type || '');
      const status = String(data.status || '').toLowerCase();
      const id = String(data.id || type);

      if (status === 'completed' && ['IMAGE_EMBEDDING', 'IMAGE_SCORE', 'VISUAL_DESCRIPTION'].includes(type)) {
        const photoId = data.payload?.photo_id ?? data.photo_id;
        if (photoId) updated.add(String(photoId));
      }

      if (type === 'SCAN_FOLDER' || type === 'SCAN_ALBUM') {
        if (status === 'processing' || status === 'pending') {
          activeScanTaskIds.add(id);
        } else if (status === 'completed' || status === 'failed' || status === 'cancelled') {
          activeScanTaskIds.delete(id);
        }
      }

      if (status === 'completed' && STRUCTURAL_PHOTO_TASKS.has(type)) {
        structuralCompletions += 1;
      }
    }

    if (updated.size) analysisUpdates.value = [...updated];
    if (structuralCompletions > 0) {
      const cutoff = now - SCAN_BURST_WINDOW_MS;
      const pruned = recentStructuralTimestamps.value.filter(ts => ts >= cutoff);
      for (let i = 0; i < Math.min(structuralCompletions, 10); i++) {
        pruned.push(now);
      }
      recentStructuralTimestamps.value = pruned;
      // Enter burst mode immediately if >= 3 structural tasks finish inside 12s
      // or an active folder scan is running.
      if (pruned.length >= 3 || activeScanTaskIds.size > 0) {
        burstHoldUntil.value = Math.max(burstHoldUntil.value, now + SCAN_BURST_QUIET_MS);
        scheduleBurstDecay(now);
      }
    } else if (activeScanTaskIds.size > 0) {
      burstHoldUntil.value = Math.max(burstHoldUntil.value, now + SCAN_BURST_QUIET_MS);
      scheduleBurstDecay(now);
    }
  }

  function setSseConnected(connected: boolean) {
    sseConnected.value = connected;
  }

  function reset() {
    const base = Date.now();
    for (const domain of ALL_DOMAINS) {
      revisions[domain] = Math.max(revisions[domain] + 1, base);
    }
    activeScanTaskIds.clear();
    analysisUpdates.value = [];
    recentStructuralTimestamps.value = [];
    burstHoldUntil.value = 0;
    if (burstClearTimer !== null) {
      clearTimeout(burstClearTimer);
      burstClearTimer = null;
    }
  }

  // Register global lightweight hook so request.ts can notify mutations without adding
  // module imports that break isolated Node VM request unit test sandboxes.
  const registerGlobalHooks = () => {
    const g = globalThis as any;
    g.__tsNotifyMutationUrl = (url?: string) => {
      const domains = inferDomainsFromMutationUrl(url);
      if (domains.length > 0) {
        bumpLocalDomains(domains);
      }
    };
    g.__tsIsScanBurstActive = () => isScanBurstActive.value;
  };
  registerGlobalHooks();

  return {
    revisions,
    analysisUpdates,
    sseConnected,
    isScanBurstActive,
    applyServerRevisions,
    bumpLocalDomains,
    observeTaskEvents,
    setSseConnected,
    reset,
  };
});
