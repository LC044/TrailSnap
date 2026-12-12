// src/stores/albumStore.ts
// 定义相册相关的状态管理

import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useStorage } from '@vueuse/core'
import { albumService, type SmartAlbumOverview } from '@/api/album'
import { mapPhotoToImage } from '@/stores/photoStore'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import type { ApiAlbum, Album, AlbumImage } from '@/types/album'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

export const useAlbumStore = defineStore('album', () => {
  const sectionDefaults = [
    { id: 'mine', title: '我的相册' }, { id: 'memories', title: '回忆' }, { id: 'tickets', title: '票夹' },
    { id: 'people', title: '人物相册' }, { id: 'location', title: '位置相册' },
    { id: 'classification', title: '智能分类' },
  ]
  const sectionOrder = useStorage<string[]>('ts-album-section-order', sectionDefaults.map(section => section.id))
  if (!sectionOrder.value.includes('tickets')) {
    const oldDefault = ['mine', 'memories', 'people', 'location', 'classification']
    sectionOrder.value = sectionOrder.value.join(',') === oldDefault.join(',') ? ['mine', 'memories', 'tickets', 'people', 'location', 'classification'] : [...sectionOrder.value, 'tickets']
  }
  const hiddenSections = useStorage<string[]>('ts-album-hidden-sections', [])
  const collapsedSections = useStorage<Record<string, boolean>>('ts-album-collapsed', {})
  const sections = computed(() => [...sectionDefaults].sort((a, b) => {
    const rank = (id: string) => { const index = sectionOrder.value.indexOf(id); return index < 0 ? sectionDefaults.length : index }
    return rank(a.id) - rank(b.id)
  }))
  const moveSection = (id: string, direction: number) => {
    const ids = sections.value.map(section => section.id)
    const index = ids.indexOf(id), target = index + direction
    if (index < 0 || target < 0 || target >= ids.length) return
    ;[ids[index], ids[target]] = [ids[target]!, ids[index]!]
    sectionOrder.value = ids
  }
  const toggleSection = (id: string) => {
    hiddenSections.value = hiddenSections.value.includes(id) ? hiddenSections.value.filter(value => value !== id) : [...hiddenSections.value, id]
  }
  const sectionLoading = ref<Record<string, boolean>>({})
  const sectionErrors = ref<Record<string, boolean>>({})
  const loadMoreSection = async (kind: keyof SmartAlbumOverview) => {
    const section = smartAlbumOverview.value?.[kind]
    if (!section || sectionLoading.value[kind] || section.representatives.length >= section.item_count) return
    sectionLoading.value[kind] = true
    sectionErrors.value[kind] = false
    try {
      const data = await albumService.getSmartAlbumOverview(section.representatives.length, 12)
      const nextItems = Array.isArray(data?.[kind]?.representatives) ? data[kind].representatives : []
      const seen = new Set(section.representatives.map(item => item.entity_id))
      section.representatives.push(...nextItems.filter(item => !seen.has(item.entity_id)))
    } catch { sectionErrors.value[kind] = true }
    finally { sectionLoading.value[kind] = false }
  }
  // --- 状态 ---
  const revisionStore = useDataRevisionStore()
  const apiAlbums = ref<ApiAlbum[]>([])
  const ALBUMS_CACHE_TTL_MS = 60 * 1000
  let albumsFetchedAt = 0
  let syncedAlbumsRevision = -1
  let albumsRequest: Promise<void> | null = null

  const currentAlbumsDomainRevision = () =>
      Math.max(revisionStore.revisions.albums, revisionStore.revisions.photos)

  const currentSmartOverviewDomainRevision = () =>
      Math.max(
          revisionStore.revisions.albums,
          revisionStore.revisions.photos,
          revisionStore.revisions.faces,
          revisionStore.revisions.locations,
      )

  // 智能相册概览只需要支撑首页展示，短时间内允许使用缓存，避免每次进入相册页都触发聚合查询。
  const SMART_ALBUM_OVERVIEW_CACHE_TTL_MS = 120 * 1000
  const smartAlbumOverview = ref<SmartAlbumOverview | null>(null)
  const smartAlbumOverviewFetchedAt = ref(0)
  let syncedSmartOverviewRevision = -1
  let smartAlbumOverviewRequest: Promise<SmartAlbumOverview | null> | null = null
  // --- 动作 ---
  const fetchAlbums = async (options?: { force?: boolean }) => {
      const targetRev = currentAlbumsDomainRevision()
      if (!options?.force && albumsFetchedAt > 0 && syncedAlbumsRevision === targetRev) {
          if (revisionStore.sseConnected || Date.now() - albumsFetchedAt < ALBUMS_CACHE_TTL_MS) {
              return
          }
      }
      if (albumsRequest) {
          return albumsRequest
      }
      const req = (async () => {
          const revAtStart = currentAlbumsDomainRevision()
          try {
              const albums: ApiAlbum[] = []
              let page: ApiAlbum[]
              do {
                  const res = await albumService.getAlbums(albums.length, 100)
                  page = Array.isArray(res) ? res : []
                  albums.push(...page)
              } while (page.length === 100)
              apiAlbums.value = albums;
              albumsFetchedAt = Date.now()
              syncedAlbumsRevision = revAtStart
          } catch (e) {
              console.error("获取相册失败", e)
          }
      })()
      albumsRequest = req
      try {
          await req
      } finally {
          if (albumsRequest === req) albumsRequest = null
      }
  }

  const hasFreshSmartAlbumOverview = () => {
      if (!smartAlbumOverview.value || smartAlbumOverviewFetchedAt.value <= 0) return false
      const targetRev = currentSmartOverviewDomainRevision()
      if (syncedSmartOverviewRevision !== targetRev) return false
      if (revisionStore.sseConnected) return true
      return Date.now() - smartAlbumOverviewFetchedAt.value < SMART_ALBUM_OVERVIEW_CACHE_TTL_MS
  }

  const fetchSmartAlbumOverview = async (options?: { force?: boolean }) => {
      if (!options?.force && hasFreshSmartAlbumOverview()) {
          return smartAlbumOverview.value
      }
      if (smartAlbumOverviewRequest) {
          return smartAlbumOverviewRequest
      }

      const request = (async () => {
          const revAtStart = currentSmartOverviewDomainRevision()
          const raw = await albumService.getSmartAlbumOverview()
          const data = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : null
          smartAlbumOverview.value = data
          smartAlbumOverviewFetchedAt.value = Date.now()
          syncedSmartOverviewRevision = revAtStart
          return data
      })()
      smartAlbumOverviewRequest = request
      try {
          return await request
      } finally {
          if (smartAlbumOverviewRequest === request) {
              smartAlbumOverviewRequest = null
          }
      }
  }

  const createCustomAlbum = async (title: string, description?: string, photoIds?: string[]) => {
      const newAlbum = await albumService.createAlbum({ name: title, description: description || '', photo_ids: photoIds });
      apiAlbums.value.push(newAlbum);
      return newAlbum.id;
  }

  const deleteAlbum = async (albumId: string) => {
      await albumService.deleteAlbum(albumId);
      apiAlbums.value = apiAlbums.value.filter(a => a.id !== albumId);
  }

  const updateAlbum = async (albumId: string, payload: Parameters<typeof albumService.updateAlbum>[1]) => {
      const updated = await albumService.updateAlbum(albumId, payload);
      const idx = apiAlbums.value.findIndex(a => a.id === albumId);
      if (idx >= 0) apiAlbums.value[idx] = updated;
      return updated;
  }

  const setAlbumCover = async (albumId: string, photoId: string) => {
      const updated = await albumService.setAlbumCover(albumId, photoId);
      const idx = apiAlbums.value.findIndex(a => a.id === albumId);
      if (idx >= 0) apiAlbums.value[idx] = updated;
      return updated;
  }

  const addPhotoToAlbum = async (albumId: string, file: File) => {
      await albumService.uploadPhoto(file, albumId);
      albumsFetchedAt = 0;
  }

  const removePhotoFromAlbum = async (albumId: string, photoId: string) => {
      await albumService.removePhotoFromAlbum(albumId, photoId);
      albumsFetchedAt = 0;
  }

  const removePhotosFromAlbum = async (albumId: string, photoIds: string[]) => {
      await albumService.batchUpdatePhotos({
          photo_ids: photoIds,
          action: 'remove_from_album',
          album_id: albumId
      });
      albumsFetchedAt = 0;
  }

  const addPhotosToAlbum = async (photoIds: string[], action: 'add_to_album', targetAlbumId: string) => {
    await albumService.batchUpdatePhotos({
      photo_ids: photoIds,
      action,
      album_id: targetAlbumId
    })
    albumsFetchedAt = 0;
  }

  // --- 计算属性相册 ---
  const allAlbums = computed<Album[]>(() => {
    return apiAlbums.value.map(album => {
      const cover: AlbumImage = album.cover ? mapPhotoToImage(album.cover) : {
        id: '',
        // Empty covers are rendered by the component fallback.  A data URL
        // keeps the native app fully local instead of leaking to placehold.co.
        url: 'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        thumbnail: 'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        preview: 'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        srcset: '',
        timestamp: Date.now(),
        albumIds: [],
        width: 400,
        height: 300,
        size: 0,
        filename: '',
        file_type: 'image',
        duration: '00:00'
      }

      return {
        id: album.id,
        ownerId: album.owner_id,
        name: album.name,
        title: album.name,
        type: album.type,
        cover,
        count: album.num_photos,
        description: album.description || `${album.num_photos}张照片`,
        createdAt: new Date(album.create_time).getTime(),
        condition: album.condition,
        threshold: album.threshold !== undefined ? album.threshold : 0.25
      }
    })
  })

  // --- 获取器 ---
  const getAlbumDetails = (albumId: string): Album | undefined => {
    return allAlbums.value.find(a => a.id === albumId)
  }

  return {
    sections, hiddenSections, collapsedSections, moveSection, toggleSection, sectionLoading, sectionErrors, loadMoreSection,
    allAlbums,
    smartAlbumOverview,
    hasFreshSmartAlbumOverview,
    fetchSmartAlbumOverview,
    fetchAlbums,
    createCustomAlbum,
    deleteAlbum,
    updateAlbum,
    setAlbumCover,
    addPhotoToAlbum,
    getAlbumDetails,
    removePhotoFromAlbum,
    removePhotosFromAlbum,
    addPhotosToAlbum
  }
})
