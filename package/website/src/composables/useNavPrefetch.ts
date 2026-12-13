import { onBeforeUnmount } from 'vue'
import {
  HomePage,
  PhotosPage,
  AlbumList,
  TicketPage,
  PeopleList,
  LocationList,
  MemoryList,
  ChapterList,
  RelationsPage,
} from '@/router/commonPages'
import { useAlbumStore } from '@/stores/albumStore'
import { usePhotosPageStore } from '@/stores/photoStore'
import { useTicketWalletStore } from '@/stores/ticketWalletStore'
import { useUserStore } from '@/stores/user'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import { faceApi } from '@/api/face'
import { locationService } from '@/api/location'

interface NetworkConnectionLike {
  saveData?: boolean
  effectiveType?: string
  downlink?: number
  rtt?: number
}

/**
 * Guardrail for explicit user-intent prefetching (hover >= 70ms or pointerdown on nav items).
 * Unlike background idle preloading, intent prefetching is allowed on Safari/Firefox/Tauri
 * where `navigator.connection` is undefined, while still blocking offline, Save-Data, 2g/3g,
 * and active folder-scan bursts.
 */
export function canPrefetchOnIntent(): boolean {
  if ((globalThis as any).__tsIsScanBurstActive?.()) return false
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return false
  const conn =
    typeof navigator !== 'undefined'
      ? (navigator as Navigator & { connection?: NetworkConnectionLike }).connection
      : undefined
  if (!conn) return true
  if (conn.saveData) return false
  if (conn.effectiveType && ['slow-2g', '2g', '3g'].includes(conn.effectiveType)) return false
  if (conn.downlink !== undefined && conn.downlink < 1.2) return false
  if (conn.rtt !== undefined && conn.rtt > 450) return false
  return true
}

const ROUTE_CHUNK_LOADERS: Record<string, () => Promise<unknown>> = {
  '/': HomePage,
  '/photos': PhotosPage,
  '/album': AlbumList,
  '/ticket': TicketPage,
  '/album/people': PeopleList,
  '/album/location': LocationList,
  '/memories': MemoryList,
  '/chapters': ChapterList,
  '/explore/relations': RelationsPage,
}

const lastIntentPrefetchRev = new Map<string, number>()

export function prefetchRouteTarget(rawHref?: string, forceClickIntent = false): void {
  if (!rawHref) return
  if (!forceClickIntent && !canPrefetchOnIntent()) return
  if (forceClickIntent && typeof navigator !== 'undefined' && navigator.onLine === false) return
  const path = rawHref.split('?')[0]?.split('#')[0] || ''
  if (!path) return

  const chunkLoader = ROUTE_CHUNK_LOADERS[path]
  if (chunkLoader) {
    void chunkLoader().catch(() => {})
  }

  const userStore = useUserStore()
  if (!userStore.token) return

  const revisionStore = useDataRevisionStore()
  if (!forceClickIntent && revisionStore.isScanBurstActive) return

  if (path === '/photos') {
    const rev = revisionStore.revisions.photos
    if (lastIntentPrefetchRev.get(path) === rev) return
    const photosPageStore = usePhotosPageStore()
    const hasFilters = Object.values(photosPageStore.selectedFilters).some(v =>
      Array.isArray(v) ? v.length > 0 : Boolean(v),
    )
    if (!hasFilters && (!photosPageStore.timelineStats?.timeline?.length || photosPageStore.dataStale)) {
      if (!photosPageStore.browseEnabled) {
        let saved: { view?: string; time?: string } = {}
        try {
          saved = JSON.parse(
            localStorage.getItem(`photo-timeline-preferences:${userStore.userInfo?.id ?? 'anonymous'}`) || '{}',
          )
        } catch {
          /* ignore */
        }
        photosPageStore.browseEnabled = true
        photosPageStore.browseGranularity =
          saved.view === 'year' || saved.view === 'month' ? saved.view : 'day'
        photosPageStore.timeField = saved.time === 'upload_time' ? 'upload_time' : 'photo_time'
      }
      lastIntentPrefetchRev.set(path, rev)
      void photosPageStore.loadPhotos(false).catch(() => {})
    }
    return
  }

  if (path === '/album') {
    const rev = Math.max(
      revisionStore.revisions.albums,
      revisionStore.revisions.photos,
      revisionStore.revisions.faces,
      revisionStore.revisions.locations,
    )
    if (lastIntentPrefetchRev.get(path) === rev) return
    lastIntentPrefetchRev.set(path, rev)
    const albumStore = useAlbumStore()
    void albumStore.fetchAlbums().catch(() => {})
    void albumStore.fetchSmartAlbumOverview().catch(() => {})
    return
  }

  if (path === '/ticket') {
    const rev = revisionStore.revisions.tickets
    if (lastIntentPrefetchRev.get(path) === rev) return
    lastIntentPrefetchRev.set(path, rev)
    const ticketWalletStore = useTicketWalletStore()
    void ticketWalletStore.ensureLoaded().catch(() => {})
    return
  }

  if (path === '/album/people') {
    const rev = Math.max(revisionStore.revisions.faces, revisionStore.revisions.photos)
    if (lastIntentPrefetchRev.get(path) === rev) return
    lastIntentPrefetchRev.set(path, rev)
    void faceApi.prefetchPeopleDefaultView().catch(() => {})
    return
  }

  if (path === '/album/location') {
    const rev = Math.max(revisionStore.revisions.locations, revisionStore.revisions.photos)
    if (lastIntentPrefetchRev.get(path) === rev) return
    lastIntentPrefetchRev.set(path, rev)
    void locationService.getYears().catch(() => {})
    void locationService.getStatistics().catch(() => {})
  }
}

export function useNavPrefetch(hoverIntentDelayMs = 70) {
  let hoverTimer: ReturnType<typeof setTimeout> | null = null

  const cancelHoverPrefetch = () => {
    if (hoverTimer !== null) {
      clearTimeout(hoverTimer)
      hoverTimer = null
    }
  }

  const onNavPointerEnter = (href?: string) => {
    cancelHoverPrefetch()
    if (!href) return
    hoverTimer = setTimeout(() => {
      hoverTimer = null
      prefetchRouteTarget(href)
    }, hoverIntentDelayMs)
  }

  const onNavPointerDown = (href?: string) => {
    cancelHoverPrefetch()
    if (!href) return
    prefetchRouteTarget(href, true)
  }

  onBeforeUnmount(cancelHoverPrefetch)

  return {
    onNavPointerEnter,
    onNavPointerLeave: cancelHoverPrefetch,
    onNavPointerDown,
  }
}
