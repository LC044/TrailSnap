// src/stores/photoStore.ts
// 定义照片相关的状态管理

import { defineStore } from 'pinia'
import { ref, shallowRef, shallowReactive, reactive, watch, computed } from 'vue'
import { albumService } from '@/api/album'
import searchService, { type TextSearchRequest } from '@/api/search'
import type { Photo, TimelineStats, TimelineCover, AlbumImage, TimelineItem, FilterOptions, FilterState } from '@/types/album'
import { toServerUrl } from '@/config/server'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { normalizeMediaTypeFilters } from '@/utils/mediaTypeFilters'
import { formatVideoDuration } from '@/utils/videoDuration'

// --- 缓存工具 ---
const CACHE_PREFIX = 'trailsnap:';
const CACHE_TTL = 24 * 60 * 60 * 1000; // 24小时

interface CacheRecord<T> {
  timestamp: number;
  data: T;
}

const getLocalCache = <T>(key: string): T | null => {
  try {
    const json = localStorage.getItem(CACHE_PREFIX + key);
    if (!json) return null;
    const record = JSON.parse(json) as CacheRecord<T>;
    if (Date.now() - record.timestamp > CACHE_TTL) {
      localStorage.removeItem(CACHE_PREFIX + key);
      return null;
    }
    return record.data;
  } catch (e) {
    return null;
  }
}

const setLocalCache = <T>(key: string, data: T) => {
  try {
    const record: CacheRecord<T> = {
      timestamp: Date.now(),
      data
    };
    localStorage.setItem(CACHE_PREFIX + key, JSON.stringify(record));
  } catch (e) {
    // QuotaExceededError
    if (e instanceof DOMException && e.name === 'QuotaExceededError') {
       try {
           // 清理所有相关缓存
           Object.keys(localStorage).forEach(k => {
               if (k.startsWith(CACHE_PREFIX)) localStorage.removeItem(k);
           });
           // 重试一次
           const recordToStore: CacheRecord<T> = {
               timestamp: Date.now(),
               data
           };
           localStorage.setItem(CACHE_PREFIX + key, JSON.stringify(recordToStore));
       } catch (retryErr) {
           console.warn('缓存写入失败', retryErr);
       }
    }
  }
}

export const mapPhotoToImage = (photo: TimelineCover): AlbumImage => {
    // 新 API 在 url 和 thumbnail_url 字段中返回相对地址
    const url = toServerUrl(`/api/medias/${photo.id}/file`);
    const ready = Boolean(photo.width && photo.height);
    const thumbnail = ready ? thumbnailUrl(photo.id, 'small', photo.owner_id)
        : 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
    // const thumbnail = `https://picsum.photos/seed/${photo.id}/400/600`
    const preview = ready ? thumbnailUrl(photo.id, 'medium', photo.owner_id) : thumbnail;

    // 优先使用 photo_time，其次 upload_time，最后取当前时间
    let timestamp = Date.now();
    let hasPhotoTime = false;
    if (photo.photo_time) {
        timestamp = new Date(photo.photo_time).getTime();
        hasPhotoTime = true;
    } else if (photo.upload_time) {
        timestamp = new Date(photo.upload_time).getTime();
    }

    // 尝试从 location 或 tags 中解析城市
    let city = 'Unknown';

    // Construct live photo video URL if applicable
    let live_photo_video_url = undefined;
    if (photo.file_type === 'live_photo') {
        live_photo_video_url = toServerUrl(`/api/medias/${photo.id}/video`);
    }

    return {
      id: photo.id,
      ownerId: photo.owner_id,
      panorama_projection: photo.panorama_projection,
      panorama_override: photo.panorama_override,
      url,
      thumbnail,
      preview,
      srcset: '', // 暂不分发多尺寸，后端按需动态处理
      timestamp,
      hasPhotoTime,
      photoTime: photo.photo_time,
      uploadTime: photo.upload_time,
      albumIds: photo.album_ids || [],
      width: photo.width || 300,
      height: photo.height || 300,
      size: photo.size || 0,
      filename: photo.filename || '',
      file_type: photo.file_type || 'image',
      duration: formatVideoDuration(photo.duration),
      live_photo_video_url,
      has_live_video: live_photo_video_url !== undefined,
      file_path: photo.file_path || '',
      deleted_at: photo.deleted_at
    }
  }

const createPhotoStore = (persistFilters = true) => {
  const timeField = ref<'photo_time' | 'upload_time'>('photo_time')
  const browseEnabled = ref(false)
  const browseGranularity = ref<'year' | 'month' | 'day'>('day')
  const mapTimelinePhoto = (photo: TimelineCover): AlbumImage => {
      const image = mapPhotoToImage(photo)
      if (browseEnabled.value) {
          // Keep already-cached and older-server responses usable. A present
          // `time: null` is meaningful and must not fall through to the other
          // timestamp dimension.
          const raw = 'time' in photo
            ? photo.time
            : timeField.value === 'upload_time' ? photo.upload_time : photo.photo_time
          image.timestamp = raw ? new Date(raw).getTime() : NaN
          image.photoTime = timeField.value === 'photo_time' ? (raw ?? null) : undefined
          image.hasPhotoTime = photo.has_photo_time ?? (timeField.value === 'photo_time' && Boolean(raw))
      }
      return image
  }
  const compareImages = (a: AlbumImage, b: AlbumImage) =>
      (Number.isFinite(b.timestamp) ? b.timestamp : -Infinity) - (Number.isFinite(a.timestamp) ? a.timestamp : -Infinity)
      || (a.id < b.id ? 1 : a.id > b.id ? -1 : 0)
  const monthFilters = (year: number, month: number, filters = cleanFilters()) => browseEnabled.value
      ? { ...filters, browse_year: year, ...(year ? { browse_month: month } : {}) }
      : { ...filters, start_time: `${year}-${String(month).padStart(2, '0')}-01 00:00:00`,
          end_time: `${year}-${String(month).padStart(2, '0')}-${new Date(year, month, 0).getDate()} 23:59:59.999999` }
  // --- 状态 ---
  const images = shallowRef<AlbumImage[]>([])
  const loading = ref(false)
  const hasMore = ref(true)
  const error = ref<string | null>(null)
  const isSearchMode = ref(false)
  const currentContext = ref<{ type: 'all' | 'album' | 'search', id?: string }>({ type: 'all' })
  const timelineStats = ref<TimelineStats>()
  const availableFilters = ref<FilterOptions | null>(null);
  const dataRevision = ref(0);
  const globalStaleRevision = ref(0);
  const albumStaleRevisions = reactive<Record<string, number>>({});
  const refreshedContextRevisions = reactive<Record<string, number>>({});
  const staleTaskTypes = ref<string[]>([]);
  // 文件夹浏览模式：设置后，timeline 统计与按月加载都会自动按该文件夹过滤（Issue #78）
  const folderPath = ref<string | null>(null);
  // 仅看「本层直属」照片（不含子目录）
  const folderDirect = ref<boolean>(false);
  // 瞬时省份过滤（不持久化）：拼图手动选择器默认只展示当前省份照片，
  // 与 selectedFilters 解耦，避免污染全局筛选缓存。置空则不过滤。
  const provinceFilter = ref<string | null>(null);
  // Search conditions apply equally to counts, covers and every loaded month.
  const searchFilters = ref<Record<string, string>>({});
  const selectedFilters = reactive<FilterState>({
      years: [],
      cities: [],
      makes: [],
      models: [],
      people: [],
      categories: [],
      image_types: [],
      file_types: []
  });

  const getContextKey = () => {
      if (currentContext.value.type === 'album' && currentContext.value.id) {
          return `album:${currentContext.value.id}`;
      }
      if (currentContext.value.type === 'search') return 'search';
      return `all:${folderPath.value || ''}:${folderDirect.value ? 'direct' : 'recursive'}`;
  }

  const getRequiredRevision = () => {
      const albumRevision = currentContext.value.type === 'album' && currentContext.value.id
          ? albumStaleRevisions[currentContext.value.id] || 0
          : 0;
      return Math.max(globalStaleRevision.value, albumRevision);
  }

  const dataStale = computed(() =>
      (refreshedContextRevisions[getContextKey()] || 0) < getRequiredRevision()
  );

  const acknowledgeContextRevision = (contextKey: string, revision: number) => {
      refreshedContextRevisions[contextKey] = Math.max(
          refreshedContextRevisions[contextKey] || 0,
          revision
      );
      if (!dataStale.value) staleTaskTypes.value = [];
  }

  // Task completion only signals that the data may have changed. Check the
  // visible context before rebuilding the gallery, since metadata tasks do
  // not necessarily add or remove photos.
  let pendingVerifiedStats: {
      contextKey: string;
      filterKey: string;
      stats: TimelineStats;
  } | null = null;

  const buildMonthSignatureMap = (stats?: TimelineStats): Map<string, string> => {
      const sigs = new Map<string, string>();
      if (!stats?.timeline) return sigs;
      const byMonth = new Map<string, Array<string>>();
      for (const item of stats.timeline) {
          const mKey = `${item.year}-${String(item.month).padStart(2, '0')}`;
          let arr = byMonth.get(mKey);
          if (!arr) {
              arr = [];
              byMonth.set(mKey, arr);
          }
          arr.push(`${item.day}:${item.count}`);
      }
      const coverByMonth = new Map<string, string>();
      if (Array.isArray(stats.months)) {
          for (const m of stats.months) {
              const mKey = `${m.year}-${String(m.month).padStart(2, '0')}`;
              coverByMonth.set(mKey, `${m.count}:${m.cover?.id ?? ''}`);
          }
      }
      for (const [mKey, days] of byMonth.entries()) {
          days.sort();
          const coverPart = coverByMonth.has(mKey) ? `|${coverByMonth.get(mKey)}` : '';
          sigs.set(mKey, `${days.join(',')}${coverPart}`);
      }
      return sigs;
  };

  const isSameAlbumImage = (prev: AlbumImage, next: AlbumImage): boolean => (
      prev.timestamp === next.timestamp &&
      prev.hasPhotoTime === next.hasPhotoTime &&
      prev.width === next.width &&
      prev.height === next.height &&
      prev.thumbnail === next.thumbnail &&
      prev.preview === next.preview &&
      prev.filename === next.filename &&
      prev.file_type === next.file_type &&
      prev.duration === next.duration &&
      prev.panorama_projection === next.panorama_projection &&
      prev.panorama_override === next.panorama_override
  );

  const hasUnreadyPlaceholderInList = (list?: AlbumImage[]): boolean =>
      Boolean(list && list.some(img => img.thumbnail.startsWith('data:')));

  const hasCurrentContextPhotoCountChanged = async (): Promise<boolean> => {
      if (currentContext.value.type === 'search' || !timelineStats.value) return false;
      const contextKey = getContextKey();
      const targetRevision = getRequiredRevision();
      const prevStats = timelineStats.value;
      const albumId = currentContext.value.type === 'album' ? currentContext.value.id : undefined;
      const filters = cleanFilters();
      const filterKey = JSON.stringify(filters);
      const stats = await albumService.getTimelineStats(albumId, filters);
      if (getContextKey() !== contextKey || JSON.stringify(cleanFilters()) !== filterKey) return false;

      const prevSigs = buildMonthSignatureMap(prevStats);
      const nextSigs = buildMonthSignatureMap(stats);
      let timelineOrCoversChanged = stats.total_photos !== prevStats.total_photos || prevSigs.size !== nextSigs.size;
      if (!timelineOrCoversChanged) {
          for (const [mKey, sig] of nextSigs.entries()) {
              if (prevSigs.get(mKey) !== sig) {
                  timelineOrCoversChanged = true;
                  break;
              }
          }
      }
      const needsThumbnailUpgrade =
          staleTaskTypes.value.includes('PROCESS_BASIC') &&
          hasUnreadyPlaceholderInList(images.value);

      if (timelineOrCoversChanged || needsThumbnailUpgrade) {
          pendingVerifiedStats = { contextKey, filterKey, stats };
          return true;
      }
      acknowledgeContextRevision(contextKey, targetRevision);
      return false;
  }

  // 筛选条件持久化到 trailsnap:selectedFilters，刷新/重开后恢复（P1 2.1.9 回归用例依赖）。
  if (persistFilters) {
      const FILTER_CACHE_KEY = 'selectedFilters'
      const cached = getLocalCache<FilterState & { is_panorama?: boolean }>(FILTER_CACHE_KEY)
      if (cached) {
          const { is_panorama, ...filters } = cached
          Object.assign(selectedFilters, filters, {
              file_types: normalizeMediaTypeFilters(filters.file_types, is_panorama),
          })
      }
      watch(selectedFilters, (val) => {
          setLocalCache(FILTER_CACHE_KEY, { ...val })
      }, { deep: true })
  }

  // --- 辅助函数 ---
  // mapPhotoToImage 已在文件顶部导出（避免重复实现导致列表/详情数据不一致）

  // --- 动作 ---
  const FILTERS_CACHE_TTL_MS = 60 * 1000
  let filtersFetchedAt = 0
  let filtersRequest: Promise<void> | null = null
  const invalidateFiltersCache = () => {
      filtersFetchedAt = 0
  }
  const fetchAvailableFilters = async (options?: { force?: boolean }) => {
      if (!options?.force && filtersFetchedAt > 0 && Date.now() - filtersFetchedAt < FILTERS_CACHE_TTL_MS) {
          return
      }
      if (filtersRequest) {
          return filtersRequest
      }
      const req = (async () => {
          try {
              availableFilters.value = await albumService.getFilterOptions();
              filtersFetchedAt = Date.now()
          } catch (e) {
              console.error("Failed to fetch filter options", e);
          }
      })()
      filtersRequest = req
      try {
          await req
      } finally {
          if (filtersRequest === req) filtersRequest = null
      }
  }

  const cleanFilters = () => {
      const filters = { ...selectedFilters, ...searchFilters.value } as any;
      for (const key in filters) {
          if (Array.isArray(filters[key]) && filters[key].length === 0) {
              delete filters[key];
          }
      }
      // 文件夹浏览模式下注入 folder 过滤条件
      if (folderPath.value !== null) {
          filters.folder = folderPath.value;
      }
      if (folderDirect.value) {
          filters.folder_direct = true;
      }
      // 瞬时省份过滤（拼图手动选择器用），后端 /api/photos 已支持 province 参数
      if (provinceFilter.value) {
          filters.province = provinceFilter.value;
      }
      if (browseEnabled.value) {
          filters.time_field = timeField.value
          filters.order_by = timeField.value
          filters.include_covers = true
      }
      return filters;
  }

  let timelineRequestId = 0;
  const fetchTimelineStats = async (albumId?: string): Promise<boolean> => {
    const requestId = ++timelineRequestId;
    loading.value = true;
    error.value = null;
    try {
      const filters = cleanFilters();
      const stats = await albumService.getTimelineStats(albumId, filters)
      if (requestId !== timelineRequestId || JSON.stringify(filters) !== JSON.stringify(cleanFilters())) return false;
      // The axios ETag cache restores the exact cached payload on 304. Assigning
      // the same object to a Vue ref is a no-op, so gallery watchers would never
      // re-check visible months after a reset cancelled their in-flight loads.
      // Give consumers a fresh top-level reference while keeping nested arrays
      // (timeline / months) shared to avoid unnecessary layout recomputation.
      timelineStats.value = stats ? { ...stats } : stats
      return true;
    } catch (e) {
      if (requestId !== timelineRequestId) return false;
      console.error("获取时间轴统计失败", e)
      error.value = '加载失败，请重试';
      return false;
    } finally {
      if (requestId === timelineRequestId) loading.value = false;
    }
  }

  const activeOffsets = new Set<number>();
  const loadedDates = reactive(new Set<string>());
  const photoOffsetMap = reactive(new Map<number, AlbumImage>());
  const monthPhotosMap = shallowReactive(new Map<string, AlbumImage[]>());
  const dayPhotosMap = shallowReactive(new Map<string, AlbumImage[]>());
  const monthDayKeys = new Map<string, Set<string>>();
  const loadedPhotoIds = new Set<string>();

  const MAX_CACHED_PHOTOS = 5000;
  const MIN_CACHED_MONTHS = 6;
  // Cap initial load for ultra-large single import months (e.g. 40k+ photos under upload_time)
  // while keeping normal months (<= 1,000 photos) in a single request.
  const ULTRA_LARGE_MONTH_PAGE_SIZE = 1000;
  const monthLoadedCounts = reactive(new Map<string, number>());
  const monthTotalCounts = reactive(new Map<string, number>());
  const pendingMonthExtensions = new Map<string, Promise<void>>();

  const formatMonthKey = (year: number, month: number) => `${year}-${String(month).padStart(2, '0')}`;
  const getPhotoMonthKey = (ts: number) => {
      if (!Number.isFinite(ts)) return '0-00';
      const d = new Date(ts);
      return formatMonthKey(d.getFullYear(), d.getMonth() + 1);
  };
  const getPhotoDayKey = (ts: number) => {
      if (!Number.isFinite(ts)) return 'all';
      const d = new Date(ts);
      return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
  };
  const compareMonthKeys = (ka: string, kb: string) => {
      const ia = ka.indexOf('-');
      const ib = kb.indexOf('-');
      const ya = Number(ka.slice(0, ia));
      const ma = Number(ka.slice(ia + 1));
      const yb = Number(kb.slice(0, ib));
      const mb = Number(kb.slice(ib + 1));
      if (ya === 0 && yb === 0) return 0;
      if (ya === 0) return 1;
      if (yb === 0) return -1;
      return (yb - ya) || (mb - ma);
  };

  // 追踪活跃请求以支持取消
  let currentRequestId = 0;
  const activeRequests = new Map<number, AbortController>();
  const activeRequestDates = new Map<number, string>();
  const viewportScopedRequests = new Set<number>();
  const pendingMonthLoads = new Map<string, Promise<void>>();

  const monthOffsetIndex = computed(() => {
      const index = new Map<string, { start: number; count: number }>();
      if (!timelineStats.value?.timeline) return index;
      const sortedTimeline = [...timelineStats.value.timeline].sort((a, b) => {
          if (a.year !== b.year) return b.year - a.year;
          if (a.month !== b.month) return b.month - a.month;
          return b.day - a.day;
      });
      let currentOffset = 0;
      for (const item of sortedTimeline) {
          const key = formatMonthKey(item.year, item.month);
          const existing = index.get(key);
          if (existing) {
              existing.count += item.count;
          } else {
              index.set(key, { start: currentOffset, count: item.count });
          }
          currentOffset += item.count;
      }
      return index;
  });

  const getOffsetRangeForMonth = (year: number, month: number): { start: number, count: number } | null => {
      if (!timelineStats.value?.timeline) return null;
      const range = monthOffsetIndex.value.get(formatMonthKey(year, month));
      return range && range.count > 0 ? range : null;
  }

  const pruneCache = (centerOffset: number) => {
      const KEEP_RADIUS = 300; // 保留中心前后 300 张
      const min = centerOffset - KEEP_RADIUS;
      const max = centerOffset + KEEP_RADIUS;
      // 清理 Map
      for (const key of photoOffsetMap.keys()) {
          if (key < min || key > max) {
              photoOffsetMap.delete(key);
          }
      }
  }

  const deleteMonthFromIndex = (dateKey: string) => {
      const existing = monthPhotosMap.get(dateKey);
      if (existing) {
          for (let i = 0; i < existing.length; i++) loadedPhotoIds.delete(existing[i].id);
          monthPhotosMap.delete(dateKey);
      }
      const dKeys = monthDayKeys.get(dateKey);
      if (dKeys) {
          dKeys.forEach(dk => dayPhotosMap.delete(dk));
          monthDayKeys.delete(dateKey);
      }
  }

  const clearMonthIndex = () => {
      monthPhotosMap.clear();
      dayPhotosMap.clear();
      monthDayKeys.clear();
      loadedPhotoIds.clear();
      monthLoadedCounts.clear();
      monthTotalCounts.clear();
      pendingMonthExtensions.clear();
  }

  const setMonthPhotos = (dateKey: string, monthImages: AlbumImage[]) => {
      deleteMonthFromIndex(dateKey);
      const dayBuckets = new Map<string, AlbumImage[]>();
      const dKeys = new Set<string>();
      for (let i = 0; i < monthImages.length; i++) {
          const img = monthImages[i];
          loadedPhotoIds.add(img.id);
          const dk = getPhotoDayKey(img.timestamp);
          dKeys.add(dk);
          let bucket = dayBuckets.get(dk);
          if (!bucket) {
              bucket = [];
              dayBuckets.set(dk, bucket);
          }
          bucket.push(img);
      }
      monthDayKeys.set(dateKey, dKeys);
      dayBuckets.forEach((bucket, dk) => dayPhotosMap.set(dk, bucket));
      monthPhotosMap.set(dateKey, monthImages);
  }

  const rebuildImagesList = () => {
      const sortedKeys = [...monthPhotosMap.keys()].sort(compareMonthKeys);
      if (chunkPhotoMonths.size === 0) {
          images.value = sortedKeys.map(k => monthPhotosMap.get(k)!).flat();
          return;
      }
      const merged = new Map<string, AlbumImage>();
      for (const k of sortedKeys) {
          const list = monthPhotosMap.get(k)!;
          for (let i = 0; i < list.length; i++) merged.set(list[i].id, list[i]);
      }
      for (const chunk of photoChunks.values()) {
          for (let i = 0; i < chunk.length; i++) {
              const img = chunk[i];
              const mKey = chunkPhotoMonths.get(img.id);
              if (!mKey || !monthPhotosMap.has(mKey)) {
                  merged.set(img.id, img);
                  loadedPhotoIds.add(img.id);
              }
          }
      }
      images.value = [...merged.values()].sort(compareImages);
  }

  const pruneLoadedMonths = (keepDateKeys?: Set<string>) => {
      if (monthPhotosMap.size <= MIN_CACHED_MONTHS) return;
      let totalCached = 0;
      for (const list of monthPhotosMap.values()) totalCached += list.length;
      if (totalCached <= MAX_CACHED_PHOTOS) return;

      const inFlightDates = new Set(activeRequestDates.values());
      let evictedAny = false;
      for (const [dateKey, list] of monthPhotosMap.entries()) {
          if (monthPhotosMap.size <= MIN_CACHED_MONTHS || totalCached <= MAX_CACHED_PHOTOS) break;
          if (keepDateKeys?.has(dateKey) || inFlightDates.has(dateKey)) continue;
          totalCached -= list.length;
          deleteMonthFromIndex(dateKey);
          monthLoadedCounts.delete(dateKey);
          monthTotalCounts.delete(dateKey);
          loadedDates.delete(dateKey);
          evictedAny = true;
      }
      if (evictedAny) rebuildImagesList();
  }

  const cancelViewportLoadsOutside = (keepDateKeys: Set<string>) => {
      activeRequestDates.forEach((dateKey, reqId) => {
          if (viewportScopedRequests.has(reqId) && !keepDateKeys.has(dateKey)) {
              activeRequests.get(reqId)?.abort();
          }
      });
  }

  const isMonthLoaded = (year: number, month: number) => {
      const dateKey = formatMonthKey(year, month);
      return loadedDates.has(dateKey) && monthPhotosMap.has(dateKey);
  }

  const hasLoadedPhoto = (id: string) => loadedPhotoIds.has(id);

  const isMonthPartiallyPaged = (year: number, month: number): boolean => {
      const dateKey = formatMonthKey(year, month);
      const loaded = monthLoadedCounts.get(dateKey);
      const total = monthTotalCounts.get(dateKey);
      return loaded !== undefined && total !== undefined && loaded < total;
  }

  const getMonthLoadedCount = (year: number, month: number): number => {
      const dateKey = formatMonthKey(year, month);
      return monthLoadedCounts.get(dateKey) ?? (monthPhotosMap.get(dateKey)?.length || 0);
  }

  const ensureMonthLoadedUpTo = (
      year: number,
      month: number,
      neededCount: number,
      albumId?: string,
  ): Promise<void> => {
      const dateKey = formatMonthKey(year, month);
      const loaded = monthLoadedCounts.get(dateKey);
      const total = monthTotalCounts.get(dateKey);
      if (loaded === undefined || total === undefined || loaded >= total || neededCount <= loaded) {
          return Promise.resolve();
      }
      const existingPending = pendingMonthExtensions.get(dateKey);
      if (existingPending) return existingPending;

      const contextKey = getContextKey();
      const filters = cleanFilters();
      const filterKey = JSON.stringify(filters);
      const queryFilters = monthFilters(year, month, filters);
      const stepPages = Math.max(
          1,
          Math.min(2, Math.ceil((neededCount - loaded) / ULTRA_LARGE_MONTH_PAGE_SIZE)),
      );
      const fetchLimit = Math.min(total - loaded, stepPages * ULTRA_LARGE_MONTH_PAGE_SIZE);
      const offsetInfo = getOffsetRangeForMonth(year, month);

      const req = (async () => {
          try {
              const morePhotos = albumId
                  ? await albumService.getPhotos(albumId, loaded, fetchLimit, queryFilters)
                  : await albumService.getAllPhotos(loaded, fetchLimit, queryFilters);
              if (getContextKey() !== contextKey || JSON.stringify(cleanFilters()) !== filterKey) return;
              if (!loadedDates.has(dateKey) || !morePhotos.length) {
                  if (!morePhotos.length) monthTotalCounts.set(dateKey, loaded);
                  return;
              }
              const currentList = monthPhotosMap.get(dateKey) || [];
              const existingIds = new Set(currentList.map(img => img.id));
              const existingById = new Map(currentList.map(img => [img.id, img]));
              const appended: AlbumImage[] = [];
              for (const rawPhoto of morePhotos) {
                  const mapped = mapTimelinePhoto(rawPhoto);
                  const prev = existingById.get(mapped.id);
                  if (prev && isSameAlbumImage(prev, mapped)) continue;
                  if (!existingIds.has(mapped.id)) {
                      existingIds.add(mapped.id);
                      appended.push(mapped);
                  }
              }
              const nextLoaded = Math.min(total, loaded + morePhotos.length);
              monthLoadedCounts.set(dateKey, nextLoaded);
              if (morePhotos.length < fetchLimit) {
                  monthTotalCounts.set(dateKey, loaded + morePhotos.length);
              }
              if (appended.length > 0) {
                  const combined = [...currentList, ...appended].sort(compareImages);
                  if (offsetInfo) {
                      combined.forEach((img, idx) => {
                          photoOffsetMap.set(offsetInfo.start + idx, img);
                      });
                  }
                  setMonthPhotos(dateKey, combined);
                  rebuildImagesList();
              }
          } catch (err) {
              console.error('渐进加载超大月份分块失败', err);
          } finally {
              if (pendingMonthExtensions.get(dateKey) === req) {
                  pendingMonthExtensions.delete(dateKey);
              }
          }
      })();

      pendingMonthExtensions.set(dateKey, req);
      return req;
  }

  const loadPhotosByMonthImpl = async (year: number, month: number, albumId?: string, refresh = false, viewportScoped = false) => {
    const dateKey = formatMonthKey(year, month);
    // Check if already loaded or loading
    if (loadedDates.has(dateKey) && !refresh) {
        // Touch LRU order if already cached
        const cached = monthPhotosMap.get(dateKey);
        if (cached) {
            monthPhotosMap.delete(dateKey);
            monthPhotosMap.set(dateKey, cached);
        }
        return;
    }

    // Get offset info for the whole month
    const offsetInfo = getOffsetRangeForMonth(year, month);
    if (!offsetInfo || offsetInfo.count === 0) return;

    const totalMonthCount = offsetInfo.count;
    const initialFetchCount = totalMonthCount > ULTRA_LARGE_MONTH_PAGE_SIZE
        ? ULTRA_LARGE_MONTH_PAGE_SIZE
        : totalMonthCount;

    const filterKey = JSON.stringify(cleanFilters());
    const processPhotos = (photos: Photo[]) => {
        const prevMonthList = monthPhotosMap.get(dateKey);
        const prevById = prevMonthList ? new Map(prevMonthList.map(img => [img.id, img])) : null;
        const newImages = photos.map(raw => {
            const mapped = mapTimelinePhoto(raw);
            const prev = prevById?.get(mapped.id);
            return prev && isSameAlbumImage(prev, mapped) ? prev : mapped;
        }).sort(compareImages);

        // Populate PhotoOffsetMap
        newImages.forEach((img, index) => {
            photoOffsetMap.set(offsetInfo.start + index, img);
        });

        // Clear any partial chunks superseded by full month load
        if (partialMonths.delete(dateKey)) {
            for (const [photoId, mKey] of chunkPhotoMonths.entries()) {
                if (mKey === dateKey) chunkPhotoMonths.delete(photoId);
            }
        }

        if (totalMonthCount > ULTRA_LARGE_MONTH_PAGE_SIZE && photos.length >= initialFetchCount) {
            monthLoadedCounts.set(dateKey, newImages.length);
            monthTotalCounts.set(dateKey, totalMonthCount);
        } else {
            monthLoadedCounts.delete(dateKey);
            monthTotalCounts.delete(dateKey);
        }

        setMonthPhotos(dateKey, newImages);
        rebuildImagesList();
        // Prune cache around the loaded area
        pruneCache(offsetInfo.start + newImages.length / 2);
    };

    loading.value = true;
    error.value = null;
    loadedDates.add(dateKey);

    const requestId = ++currentRequestId;
    const controller = new AbortController();
    activeRequests.set(requestId, controller);
    activeRequestDates.set(requestId, dateKey);
    if (viewportScoped) viewportScopedRequests.add(requestId);

    try {
        let photosData: Photo[] = [];
        
        const filters = monthFilters(year, month);

        const count = initialFetchCount;
        if (albumId) {
             photosData = await albumService.getPhotos(albumId, 0, count, filters, { signal: controller.signal });
        } else {
             photosData = await albumService.getAllPhotos(0, count, filters, { signal: controller.signal });
        }

        if (controller.signal.aborted || !activeRequests.has(requestId) || filterKey !== JSON.stringify(cleanFilters())) {
            if (controller.signal.aborted) loadedDates.delete(dateKey);
            return;
        }
        processPhotos(photosData);

    } catch (err: any) {
        if (!activeRequests.has(requestId) || filterKey !== JSON.stringify(cleanFilters())) return;
        loadedDates.delete(dateKey);
        if (
            controller.signal.aborted ||
            err?.name === 'AbortError' ||
            err?.name === 'CanceledError' ||
            err?.code === 'ERR_CANCELED'
        ) {
           // Cancelled viewport request; do not mark gallery as errored.
        } else {
           console.error("按月获取照片失败", err);
           error.value = '加载失败，请重试';
        }
    } finally {
        activeRequests.delete(requestId);
        activeRequestDates.delete(requestId);
        viewportScopedRequests.delete(requestId);
        if (activeRequests.size === 0) {
            loading.value = false;
        }
    }
  }

  const loadPhotosByMonth = (
      year: number,
      month: number,
      albumId?: string,
      refresh = false,
      options?: { viewportScoped?: boolean }
  ): Promise<void> => {
      const dateKey = formatMonthKey(year, month)
      const key = JSON.stringify([year, month, albumId, cleanFilters()])
      const pending = pendingMonthLoads.get(key)
      if (pending) {
          if (!options?.viewportScoped) {
              activeRequestDates.forEach((dKey, reqId) => {
                  if (dKey === dateKey) viewportScopedRequests.delete(reqId)
              })
          }
          return pending
      }
      const request = loadPhotosByMonthImpl(year, month, albumId, refresh, Boolean(options?.viewportScoped)).finally(() => {
          if (pendingMonthLoads.get(key) === request) pendingMonthLoads.delete(key)
      })
      pendingMonthLoads.set(key, request)
      return request
  }

  const photoChunks = reactive(new Map<string, AlbumImage[]>())
  const pendingChunks = new Map<string, Promise<boolean>>()
  const partialMonths = new Set<string>()
  const chunkPhotoMonths = new Map<string, string>()

  const clearPartialMonths = () => {
      partialMonths.clear()
      chunkPhotoMonths.clear()
  }

  const resetPhotoChunks = () => {
      pendingChunks.clear()
      photoChunks.clear()
  }

  watch(timelineStats, resetPhotoChunks, { flush: 'sync' })

  const isPartialPhotoMonth = (year: number, month: number) => {
      const key = `${year}-${String(month).padStart(2, '0')}`
      return partialMonths.has(key) && !loadedDates.has(key)
  }

  const loadPhotoChunk = (year: number, month: number, skip: number, count: number): Promise<boolean> => {
      const key = `${year}-${month}:${skip}`
      if (photoChunks.has(key)) return Promise.resolve(true)
      const pending = pendingChunks.get(key)
      if (pending) return pending

      const contextKey = getContextKey()
      const baseFilters = cleanFilters()
      const filterKey = JSON.stringify(baseFilters)
      const albumId = currentContext.value.type === 'album' ? currentContext.value.id : undefined
      const filters = {
          ...baseFilters,
          album_id: albumId,
          order_by: browseEnabled.value ? timeField.value : 'photo_time',
          browse_year: year,
          ...(year ? { browse_month: month } : {}),
      }
      const isCurrent = () => pendingChunks.get(key) === request
          && contextKey === getContextKey() && filterKey === JSON.stringify(cleanFilters())
      const request: Promise<boolean> = Promise.resolve().then(async () => {
          try {
              if (!isCurrent()) return false
              const photos = await albumService.getAllPhotos(skip, count, filters)
              if (!isCurrent() || !photos.length) return false
              const chunk = photos.map(mapTimelinePhoto)
              const monthKey = formatMonthKey(year, month)
              partialMonths.add(monthKey)
              for (const image of chunk) {
                  chunkPhotoMonths.set(image.id, monthKey)
              }
              photoChunks.set(key, chunk)
              rebuildImagesList()
              return true
          } catch (err) {
              if (isCurrent()) console.error('分块加载照片失败', err)
              return false
          } finally {
              if (pendingChunks.get(key) === request) pendingChunks.delete(key)
          }
      })
      pendingChunks.set(key, request)
      return request
  }

  const cancelAllPendingLoads = () => {
      resetPhotoChunks();
      activeRequests.forEach(controller => controller.abort());
      activeRequestDates.forEach(dateKey => {
          if (!monthPhotosMap.has(dateKey)) loadedDates.delete(dateKey);
      });
      activeRequestDates.clear();
      viewportScopedRequests.clear();
      activeRequests.clear();
      pendingMonthLoads.clear();
      activeOffsets.clear();
      loading.value = false;
  }

  const loadPhotos = async (reset: boolean = false) => {
      // Placeholder if needed, but loadPhotosByMonth is the main driver now
      if (reset) {
          cancelAllPendingLoads();
          images.value = [];
          photoOffsetMap.clear();
          loadedDates.clear();
          clearMonthIndex();
          clearPartialMonths();
          currentContext.value = { type: 'all' };
      }
      const contextKey = getContextKey();
      const targetRevision = getRequiredRevision();
      if (await fetchTimelineStats()) acknowledgeContextRevision(contextKey, targetRevision);
      // Logic to load initial view could go here
  }

  const loadAlbumPhotos = async (albumId: string, reset: boolean = false) => {
      if (reset) {
          cancelAllPendingLoads();
          images.value = [];
          photoOffsetMap.clear();
          loadedDates.clear();
          clearMonthIndex();
          clearPartialMonths();
      }
      currentContext.value = { type: 'album', id: albumId };
      const contextKey = getContextKey();
      const targetRevision = getRequiredRevision();
      if (await fetchTimelineStats(albumId)) acknowledgeContextRevision(contextKey, targetRevision);
  }

  const loadFolderPhotos = async (folder: string, reset: boolean = false, direct: boolean = false) => {
      if (reset) {
          cancelAllPendingLoads();
          images.value = [];
          photoOffsetMap.clear();
          loadedDates.clear();
          clearMonthIndex();
          clearPartialMonths();
      }
      folderPath.value = folder;
      folderDirect.value = direct;
      // 文件夹模式复用「全部照片」上下文（albumId 为空），由 cleanFilters 注入 folder 过滤
      currentContext.value = { type: 'all' };
      const contextKey = getContextKey();
      const targetRevision = getRequiredRevision();
      await fetchTimelineStats();
      acknowledgeContextRevision(contextKey, targetRevision);
  }

  /**
   * Refresh loaded months atomically, keeping the current gallery visible
   * while requests run. Preserve months loaded during the refresh as well.
   */
  const refreshCurrentContext = async () => {
      if (currentContext.value.type === 'search') return;

      const context = { ...currentContext.value };
      const contextKey = getContextKey();
      const targetRevision = getRequiredRevision();
      const monthsToReload = [...loadedDates];
      const filters = cleanFilters();
      const filterKey = JSON.stringify(filters);
      const prevStats = timelineStats.value;

      let stats: TimelineStats;
      if (
          pendingVerifiedStats &&
          pendingVerifiedStats.contextKey === contextKey &&
          pendingVerifiedStats.filterKey === filterKey
      ) {
          stats = pendingVerifiedStats.stats;
          pendingVerifiedStats = null;
      } else {
          stats = await albumService.getTimelineStats(
              context.type === 'album' ? context.id : undefined,
              filters
          );
      }

      // Month-level incremental diff: when both previous and new stats carry server month
      // cover metadata (`months`), skip re-fetching loaded months whose day counts and
      // cover photo ID are unchanged and have no unready placeholder thumbnails.
      const canDiffMonths = Boolean(
          prevStats &&
          Array.isArray(prevStats.months) &&
          Array.isArray(stats.months)
      );
      const prevMonthSigs = canDiffMonths ? buildMonthSignatureMap(prevStats) : null;
      const nextMonthSigs = canDiffMonths ? buildMonthSignatureMap(stats) : null;
      const checkPlaceholderUpgrade = staleTaskTypes.value.includes('PROCESS_BASIC');

      const existingById = new Map<string, AlbumImage>();
      for (const img of images.value) {
          existingById.set(img.id, img);
      }

      const pagedMetaUpdates = new Map<string, { loaded: number; total: number } | null>();

      const refreshed = await Promise.all(monthsToReload.map(async (dateKey) => {
          const [year, month] = dateKey.split('-').map(Number);
          const totalCount = stats.timeline.filter(day => day.year === year && day.month === month)
              .reduce((sum, day) => sum + day.count, 0);

          const cachedMonthImages = monthPhotosMap.get(dateKey);
          const wasPartiallyPaged = monthLoadedCounts.has(dateKey);
          if (
              canDiffMonths &&
              cachedMonthImages &&
              prevMonthSigs?.get(dateKey) === nextMonthSigs?.get(dateKey) &&
              !(checkPlaceholderUpgrade && hasUnreadyPlaceholderInList(cachedMonthImages))
          ) {
              if (wasPartiallyPaged) {
                  pagedMetaUpdates.set(dateKey, {
                      loaded: monthLoadedCounts.get(dateKey)!,
                      total: totalCount,
                  });
              } else {
                  pagedMetaUpdates.set(dateKey, null);
              }
              return { dateKey, images: cachedMonthImages };
          }

          const monthQuery = monthFilters(year, month, filters);
          const desiredLimit = totalCount > ULTRA_LARGE_MONTH_PAGE_SIZE
              ? Math.min(
                  totalCount,
                  Math.max(ULTRA_LARGE_MONTH_PAGE_SIZE, monthLoadedCounts.get(dateKey) || 0),
                )
              : totalCount;
          const photos = desiredLimit === 0 ? [] : context.type === 'album' && context.id
              ? await albumService.getPhotos(context.id, 0, desiredLimit, monthQuery)
              : await albumService.getAllPhotos(0, desiredLimit, monthQuery);
          const mappedImages = photos.map(raw => {
              const mapped = mapTimelinePhoto(raw);
              const prev = existingById.get(mapped.id);
              return prev && isSameAlbumImage(prev, mapped) ? prev : mapped;
          });
          if (totalCount > ULTRA_LARGE_MONTH_PAGE_SIZE && mappedImages.length < totalCount) {
              pagedMetaUpdates.set(dateKey, { loaded: mappedImages.length, total: totalCount });
          } else {
              pagedMetaUpdates.set(dateKey, null);
          }
          return { dateKey, images: mappedImages };
      }));
      if (getContextKey() !== contextKey || JSON.stringify(cleanFilters()) !== filterKey) return;

      // Keep the old gallery until every request succeeds. Publish the new
      // timeline and cache together, without an empty frame or skeleton overlay.
      cancelAllPendingLoads();
      const replacements = new Map(refreshed.map(month => [month.dateKey, month.images]));
      const retained = images.value.filter(image => {
          const dateKey = getPhotoMonthKey(image.timestamp);
          const chunkMonth = chunkPhotoMonths.get(image.id);
          return !replacements.has(dateKey) && (!chunkMonth || loadedDates.has(chunkMonth));
      });
      clearPartialMonths();
      clearMonthIndex();
      const merged = [...retained, ...refreshed.flatMap(month => month.images)];
      const nextImages = [...new Map(merged.map(image => [image.id, image])).values()].sort(compareImages);
      timelineStats.value = stats;
      photoOffsetMap.clear();
      loadedDates.clear();
      const cachedMonths = new Map<string, AlbumImage[]>();
      for (const image of nextImages) {
          const dateKey = getPhotoMonthKey(image.timestamp);
          const monthImages = cachedMonths.get(dateKey) || [];
          monthImages.push(image);
          cachedMonths.set(dateKey, monthImages);
      }
      for (const [dateKey, monthImages] of cachedMonths) {
          loadedDates.add(dateKey);
          setMonthPhotos(dateKey, monthImages);
          const pagedMeta = pagedMetaUpdates.get(dateKey);
          if (pagedMeta) {
              monthLoadedCounts.set(dateKey, pagedMeta.loaded);
              monthTotalCounts.set(dateKey, pagedMeta.total);
          }
          const [year, monthNumber] = dateKey.split('-').map(Number);
          const offset = getOffsetRangeForMonth(year, monthNumber);
          if (offset) monthImages.forEach((image, index) => photoOffsetMap.set(offset.start + index, image));
      }
      images.value = nextImages;
      acknowledgeContextRevision(contextKey, targetRevision);
  }

  let sortRequestId = 0
  const changeTimeField = async (field: 'photo_time' | 'upload_time', anchor?: AlbumImage | null, isCurrent = () => true, loadDetail = true) => {
      const request = ++sortRequestId
      const filters = { ...cleanFilters(), time_field: field, order_by: field, include_covers: true }
      const filterKey = JSON.stringify(cleanFilters())
      const [stats, anchorRows] = await Promise.all([
          albumService.getTimelineStats(undefined, filters),
          anchor && field !== timeField.value
            ? albumService.getAllPhotos(0, 1, { time_field: field, order_by: field, ids: [anchor.id] })
            : Promise.resolve([])
      ])
      const raw = field === timeField.value && anchor?.timestamp
        ? new Date(anchor.timestamp).toISOString()
        : anchorRows[0]?.time
      const stamp = raw ? new Date(raw).getTime() : NaN
      const date = new Date(stamp)
      let year = Number.isFinite(stamp) ? date.getFullYear() : 0
      let month = Number.isFinite(stamp) ? date.getMonth() + 1 : 0
      if (!anchor || !stats.timeline.some(item => item.year === year && item.month === month)) {
          const nearest = [...stats.timeline].sort((a, b) => {
              const distance = (v: typeof a) => Math.abs(new Date(v.year || 9999, (v.month || 1) - 1, v.day || 1).getTime() - (Number.isFinite(stamp) ? stamp : Date.now()))
              return distance(a) - distance(b)
          })[0]
          year = nearest?.year ?? 0; month = nearest?.month ?? 0
      }
      const totalMonthCount = stats.timeline.filter(item => item.year === year && item.month === month).reduce((n, item) => n + item.count, 0)
      const fetchCount = totalMonthCount > ULTRA_LARGE_MONTH_PAGE_SIZE
          ? ULTRA_LARGE_MONTH_PAGE_SIZE
          : totalMonthCount
      let photos: TimelineCover[]
      if (loadDetail) photos = fetchCount ? await albumService.getAllPhotos(0, fetchCount, { ...filters, browse_year: year, ...(year ? { browse_month: month } : {}) }) : []
      else {
          photos = anchorRows
          if (!photos.length) {
              const cover = stats.months?.find(item => item.year === year && item.month === month)?.cover ?? stats.months?.[0]?.cover
              photos = cover ? [cover] : []
          }
      }
      if (request !== sortRequestId || !isCurrent() || filterKey !== JSON.stringify(cleanFilters())) return false
      ++timelineRequestId
      cancelAllPendingLoads()
      loadedDates.clear()
      clearMonthIndex()
      clearPartialMonths()
      timeField.value = field
      const existingById = new Map(images.value.map(img => [img.id, img]))
      const mapped = photos.map(p => {
          const nextImg = mapTimelinePhoto(p)
          const prev = existingById.get(nextImg.id)
          return prev && isSameAlbumImage(prev, nextImg) ? prev : nextImg
      }).sort(compareImages)
      timelineStats.value = stats
      photoOffsetMap.clear()
      const dateKey = formatMonthKey(year, month)
      const offset = getOffsetRangeForMonth(year, month)
      if (loadDetail && offset) mapped.forEach((photo, i) => photoOffsetMap.set(offset.start + i, photo))
      if (loadDetail) {
          loadedDates.add(dateKey)
          setMonthPhotos(dateKey, mapped)
          if (totalMonthCount > ULTRA_LARGE_MONTH_PAGE_SIZE && mapped.length < totalMonthCount) {
              monthLoadedCounts.set(dateKey, mapped.length)
              monthTotalCounts.set(dateKey, totalMonthCount)
          }
      } else {
          for (const p of mapped) loadedPhotoIds.add(p.id)
      }
      images.value = mapped
      return true
  }

  const markDataStale = (taskType?: string, albumId?: string) => {
      dataRevision.value += 1;
      filtersFetchedAt = 0;
      if (albumId) {
          albumStaleRevisions[albumId] = dataRevision.value;
      } else {
          globalStaleRevision.value = dataRevision.value;
      }
      if (taskType && !staleTaskTypes.value.includes(taskType)) {
          staleTaskTypes.value = [...staleTaskTypes.value, taskType];
      }
  }

  const removeLocalPhotos = (photoIds: string[]) => {
      const ids = new Set(photoIds);
      const removedPhotos = images.value.filter(img => ids.has(img.id));
      if (removedPhotos.length === 0) return;

      const touchedMonths = new Set<string>();
      for (const photo of removedPhotos) {
          loadedPhotoIds.delete(photo.id);
          touchedMonths.add(getPhotoMonthKey(photo.timestamp));
      }
      for (const dateKey of touchedMonths) {
          const list = monthPhotosMap.get(dateKey);
          if (list) setMonthPhotos(dateKey, list.filter(img => !ids.has(img.id)));
      }
      for (const [chunkKey, chunk] of photoChunks.entries()) {
          if (chunk.some(img => ids.has(img.id))) {
              photoChunks.set(chunkKey, chunk.filter(img => !ids.has(img.id)));
          }
      }
      for (const id of ids) chunkPhotoMonths.delete(id);

      images.value = images.value.filter(img => !ids.has(img.id));
      for (const [key, val] of photoOffsetMap.entries()) {
          if (ids.has(val.id)) photoOffsetMap.delete(key);
      }

      // Keep the virtual timeline in sync without clearing the whole gallery.
      // A forced reload briefly collapses the virtual list and sends the user
      // back to the top after every delete.
      if (timelineStats.value) {
          const removedByDay = new Map<string, number>();
          removedPhotos.forEach((photo) => {
              const date = new Date(photo.timestamp);
              const key = Number.isFinite(photo.timestamp) ? `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}` : '0-0-0';
              removedByDay.set(key, (removedByDay.get(key) || 0) + 1);
          });

          timelineStats.value = {
              ...timelineStats.value,
              total_photos: Math.max(0, timelineStats.value.total_photos - removedPhotos.length),
              timeline: timelineStats.value.timeline
                  .map(item => ({
                      ...item,
                      count: Math.max(
                          0,
                          item.count - (removedByDay.get(`${item.year}-${item.month}-${item.day}`) || 0)
                      )
                  }))
                  .filter(item => item.count > 0)
          };
      }
  }

  const removeLocalPhoto = (photoId: string) => removeLocalPhotos([photoId])

  const deletePhoto = async (photoId: string) => {
      await deletePhotos([photoId])
  }

  const deletePhotos = async (photoIds: string[]) => {
      await albumService.batchUpdatePhotos({
          photo_ids: photoIds,
          action: 'delete'
      });
      removeLocalPhotos(photoIds);
      if (browseEnabled.value) await fetchTimelineStats();
  }
  const resetAll = () => {
      ++sortRequestId;
      ++timelineRequestId;
      pendingVerifiedStats = null;
      cancelAllPendingLoads();
      timelineStats.value = { total_photos: 0, time_range: {start: null, end: null}, timeline: [] };
      images.value = [];
      photoOffsetMap.clear();
      loadedDates.clear();
      clearMonthIndex();
      clearPartialMonths();
      currentContext.value = { type: 'all' };
      folderPath.value = null;
      folderDirect.value = false;
      provinceFilter.value = null;
      searchFilters.value = {};
  }

  const fetchThumbnail = async (photoId: string) => {
    const thumbnail = await albumService.getThumbnail(photoId);
    return thumbnail;
  }

  const searchPhotos = async (query: string) => {
    const results = await searchService.searchByText({ text: query });
    return results;
  }

  return {
    timeField, browseEnabled, browseGranularity, changeTimeField, mapTimelinePhoto,
    images,
    loading,
    hasMore,
    mapPhotoToImage,
    currentContext,
    timelineStats,
    photoOffsetMap,
    monthPhotosMap,
    dayPhotosMap,
    isMonthLoaded,
    hasLoadedPhoto,
    pruneLoadedMonths,
    cancelViewportLoadsOutside,
    availableFilters,
    dataStale,
    dataRevision,
    staleTaskTypes,
    selectedFilters,
    folderPath,
    folderDirect,
    provinceFilter,
    searchFilters,
    fetchAvailableFilters,
    invalidateFiltersCache,
    fetchTimelineStats,
    loadPhotos,
    loadAlbumPhotos,
    loadFolderPhotos,
    refreshCurrentContext,
    hasCurrentContextPhotoCountChanged,
    markDataStale,
    loadPhotosByMonth,
    isMonthPartiallyPaged,
    getMonthLoadedCount,
    ensureMonthLoadedUpTo,
    loadPhotoChunk,
    photoChunks,
    isPartialPhotoMonth,
    removeLocalPhoto,
    removeLocalPhotos,
    deletePhoto,
    deletePhotos,
    cancelAllPendingLoads,
    resetAll,
    error,
    isSearchMode,
    searchPhotos,
    getPickerSearchFilters: () => ({
      ...cleanFilters(),
      ...(currentContext.value.type === 'album' ? { album_id: currentContext.value.id } : {}),
    })
  }
}

export const photoStoreSetup = () => createPhotoStore()
export const usePhotoStore = defineStore('photo', photoStoreSetup)
// “全部照片”页长期缓存；其他照片视图使用独立的 store。
export const usePhotosPageStore = defineStore('photosPage', photoStoreSetup)
export const useSearchPhotosStore = defineStore('searchPhotos', () => createPhotoStore(false))
export const useClipReferencePhotosStore = defineStore('clipReferencePhotos', () => createPhotoStore(false))

