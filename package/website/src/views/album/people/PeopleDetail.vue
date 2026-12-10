<template>
  <UnifiedPhotoPage
    :title="identity?.identity_name || '人物相册'"
    :loading="loading"
    :photos="images"
    :timeline-items="timeline"
    :timeline-stats="{ timeline }"
    :allow-upload="false"
    delete-label="从人物中移除"
    remove-label="从人物中移除"
    :pending-remove-ids="pendingRemoveIds"
    @back="goBack"
    @confirm-delete="handleConfirmDelete"
    @confirm-remove-association="handleConfirmRemoveAssociation"
    @set-cover="handleSetCover"
    @photo-update="handlePhotoUpdate"
    @viewer-close="refreshChangedFaces"
  >
    <template #hero>
      <div class="relative -mx-[var(--ts-page-gutter)] h-[90vw] min-h-[320px] max-h-[520px] overflow-hidden bg-gray-200 dark:bg-gray-800 sm:mx-0 sm:h-[420px] sm:rounded-b-3xl">
        <img
          v-if="coverPhotoId"
          :src="thumbnailUrl(coverPhotoId, 'medium')"
          :alt="`${identity?.identity_name || '人物'}的封面`"
          class="h-full w-full object-cover"
          :style="{ objectPosition: coverPosition }"
        />
        <div v-else class="flex h-full items-center justify-center bg-primary-50 text-primary-300 dark:bg-primary-900/30 dark:text-primary-700">
          <UserRoundIcon class="h-20 w-20" aria-hidden="true" />
        </div>
        <div class="pointer-events-none absolute inset-x-0 top-0 h-32 bg-gradient-to-b from-black/55 to-transparent"></div>
      </div>
    </template>
    <template #header-left="{ scrolled }">
      <AlbumDetailTitle :title="identity?.identity_name || '人物相册'" :scrolled="scrolled" overlay back-label="返回人物相册" @back="goBack" />
    </template>
    <template #intro>
      <section class="mb-5 bg-white px-1 pb-4 pt-5 dark:bg-gray-900 sm:rounded-2xl sm:px-6 sm:py-6">
        <div class="flex items-center gap-2 sm:gap-4">
          <PersonAvatar v-if="identity" :person="identity" class="!w-12 shrink-0 sm:!w-20" />
          <div v-else class="h-12 w-12 shrink-0 animate-pulse rounded-full bg-gray-200 dark:bg-gray-800 sm:h-20 sm:w-20"></div>
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <h1 class="journal-page-title truncate">{{ identity?.identity_name || '人物相册' }}</h1>
              <button type="button" class="shrink-0 rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 hover:text-gray-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-200" title="编辑人物信息" aria-label="编辑人物信息" :disabled="!identity" @click="editDialogVisible = true">
                <PencilIcon class="h-4 w-4" />
              </button>
            </div>
            <p class="mt-1 truncate text-sm text-gray-500 dark:text-gray-400">{{ identity?.tags?.length ? `${identity.tags.join(' · ')} ｜ ` : '' }}{{ images.length }} 张照片</p>
          </div>
          <div class="ml-auto inline-flex shrink-0 rounded-xl bg-gray-100 p-1 sm:mr-20 dark:bg-gray-800" role="tablist" aria-label="人物详情视图">
            <button role="tab" :aria-selected="true" class="rounded-lg bg-white px-3 py-2 text-sm font-semibold text-primary-600 shadow-sm dark:bg-gray-700 dark:text-primary-300 sm:px-5">照片</button>
            <button role="tab" :aria-selected="false" class="rounded-lg px-3 py-2 text-sm text-gray-600 dark:text-gray-300 sm:px-5" @click="router.push(`/album/people/${identityId}/timeline`)">时光线</button>
          </div>
        </div>
      </section>
    </template>
    <template #header-actions>
      <RouterLink :to="{ path: '/explore/relations', query: { root: `person:${identityId}` } }" title="关联" aria-label="关联" class="ts-glass-button sm:w-auto sm:px-4 text-sm font-medium"><Link2Icon class="h-5 w-5 sm:hidden" /><span class="hidden sm:inline">关联</span></RouterLink>
      <el-dropdown trigger="click" placement="bottom-end" @command="handlePersonCommand">
        <button
          type="button"
          class="ts-glass-button"
          title="人物操作"
          aria-label="人物操作"
          :disabled="!identity"
        >
          <MoreVerticalIcon class="h-5 w-5" />
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="timeline">
              <div class="flex items-center gap-2">
                <HistoryIcon class="h-4 w-4" />
                <span>AI 解读时光线</span>
              </div>
            </el-dropdown-item>
            <el-dropdown-item command="edit">
              <div class="flex items-center gap-2">
                <PencilIcon class="h-4 w-4" />
                <span>编辑人物信息</span>
              </div>
            </el-dropdown-item>
            <el-dropdown-item command="rescan">
              <div class="flex items-center gap-2">
                <RefreshCwIcon class="h-4 w-4" />
                <span>查找此人的更多照片</span>
              </div>
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </template>

    <template #batch-actions="{ selectedIds, clearSelection }">
      <button
          v-if="selectedIds.size === 1"
          type="button"
          class="ts-action-row"
          @click="handleSetCover(Array.from(selectedIds)); clearSelection()"
      >
          <div class="flex items-center gap-2">
            <ImageIcon class="w-4 h-4" />
            <span>设为封面</span>
          </div>
      </button>
    </template>
  </UnifiedPhotoPage>

  <IdentityEditDialog
    v-model:visible="editDialogVisible"
    :identity="identity"
    @saved="(updated: FaceIdentity) => identity = mergeIdentityPatch(identity, updated)"
    @cover-changed="(updated: FaceIdentity) => identity = mergeIdentityPatch(identity, updated)"
  />

  <FaceRescanDialog
    v-model:visible="rescanDialogVisible"
    :identity="identity"
    @applied="handleRescanApplied"
  />
</template>

<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAppBack } from '@/composables/useAppBack'
import { faceApi, mergeIdentityPatch, peekCachedIdentity } from '@/api/face'
import type { FaceIdentity } from '@/types/album'

import UnifiedPhotoPage from '@/components/UnifiedPhotoPage.vue'
import AlbumDetailTitle from '@/components/AlbumDetailTitle.vue'
import PersonAvatar from '@/components/PersonAvatar.vue'
import IdentityEditDialog from '@/components/IdentityEditDialog.vue'
import FaceRescanDialog from '@/components/FaceRescanDialog.vue'
import { History as HistoryIcon, ImageIcon, Link2 as Link2Icon, MoreVertical as MoreVerticalIcon, Pencil as PencilIcon, RefreshCw as RefreshCwIcon, UserRound as UserRoundIcon } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import { usePhotoStore } from '@/stores/photoStore'
import { useUiStore } from '@/stores/uiStore'
import type { AlbumImage } from '@/types/album'
import { thumbnailUrl } from '@/utils/mediaUrl'

const photoStore = usePhotoStore()
const uiStore = useUiStore()

const route = useRoute()
const router = useRouter()
const goBack = useAppBack('/album/people')
const identityId = route.params.id as string

// State：优先从列表缓存恢复人物信息，实现首帧零等待渲染真实封面与人脸焦点；
// 直接刷新 URL 无缓存时，在单人物详情返回前不回退到 images[0]，避免先闪现第一张照片再切回封面图。
const cachedInitialIdentity = peekCachedIdentity(identityId)
const identity = ref<FaceIdentity | null>(cachedInitialIdentity)
const identityLoading = ref(!cachedInitialIdentity)
const images = ref<AlbumImage[]>([])
const loading = ref(true)
const editDialogVisible = ref(false)
const rescanDialogVisible = ref(false)
const facesChanged = ref(false)
const timeline = ref<any[]>([])
const pendingRemoveIds = ref(new Set<string>())
const coverPhotoId = computed(() => {
  if (identity.value?.cover_photo?.photo_id) return identity.value.cover_photo.photo_id
  if (identityLoading.value) return null
  return images.value[0]?.id || null
})
const coverPosition = computed(() => {
  const rect = identity.value?.cover_photo?.face_rect
  if (!rect || rect.length !== 4) return 'center'
  const x = Math.min(85, Math.max(15, (rect[0] + rect[2]) * 50))
  const y = Math.min(80, Math.max(20, (rect[1] + rect[3]) * 50))
  return `${x}% ${y}%`
})

const fetchIdentity = async () => {
  try {
    identity.value = await faceApi.getIdentity(identityId)
  } catch (e) {
    console.error('Failed to fetch identity info', e)
  } finally {
    identityLoading.value = false
  }
}

const calculateTimelineStats = (photos: AlbumImage[]) => {
  const stats = new Map<string, { year: number, month: number, day: number, count: number }>()

  photos.forEach(photo => {
    const date = new Date(photo.timestamp)
    const year = date.getFullYear()
    const month = date.getMonth() + 1
    const day = date.getDate()
    const key = `${year}-${month}-${day}`

    if (!stats.has(key)) {
      stats.set(key, { year, month, day, count: 0 })
    }
    stats.get(key)!.count++
  })

  timeline.value = Array.from(stats.values()).sort((a, b) => {
    if (a.year !== b.year) return b.year - a.year
    if (a.month !== b.month) return b.month - a.month
    return b.day - a.day
  })
}

const fetchAllPhotos = async () => {
  loading.value = true
  images.value = []

  try {
    let page = 1
    const limit = 500
    let hasNext = true
    const accumulated: AlbumImage[] = []

    while (hasNext) {
      const photos = await faceApi.getIdentityPhotos(identityId, page, limit)
      if (photos.length === 0) break

      const newImages = photos.map(photoStore.mapPhotoToImage)
      accumulated.push(...newImages)
      const sorted = [...accumulated].sort((a, b) => b.timestamp - a.timestamp)
      images.value = sorted
      calculateTimelineStats(sorted)

      // 服务端已按拍摄时间倒序返回，首屏分页就绪后立即解除骨架屏，后续页静默追加
      if (page === 1) {
        loading.value = false
      }

      if (photos.length < limit) hasNext = false
      page++
    }
  } catch (e) {
    console.error(e)
    ElMessage.error('加载照片失败')
  } finally {
    loading.value = false
  }
}

const removeFromLocal = (ids: string[]) => {
  images.value = images.value.filter(img => !ids.includes(img.id))
  calculateTimelineStats(images.value)
}

// 仅解除照片与人物的关联，照片本体保留
const detachPhotos = async (ids: string[], callback: (success: boolean) => void) => {
  try {
    ids.forEach(id => pendingRemoveIds.value.add(id))
    await faceApi.removePhotos(identityId, ids)
    removeFromLocal(ids)
    ElMessage.success('移除成功')
    callback(true)
    void fetchIdentity()
  } catch (e) {
    console.error(e)
    ElMessage.error('移除失败')
    callback(false)
  } finally {
    ids.forEach(id => pendingRemoveIds.value.delete(id))
  }
}

// 主删除按钮：删除照片本体，移入回收站
const deletePhotosGlobally = async (ids: string[], callback: (success: boolean) => void) => {
  try {
    ids.forEach(id => pendingRemoveIds.value.add(id))
    await photoStore.deletePhotos(ids)
    removeFromLocal(ids)
    ElMessage.success(`已删除 ${ids.length} 张照片，可在回收站恢复`)
    callback(true)
    void fetchIdentity()
  } catch (e) {
    console.error(e)
    ElMessage.error('删除失败')
    callback(false)
  } finally {
    ids.forEach(id => pendingRemoveIds.value.delete(id))
  }
}

// 批量主按钮 = 默认删除；灯箱沿用原有的「从人物中移除」语义
const handleConfirmDelete = (
  ids: string[],
  callback: (success: boolean) => void,
  source: 'batch' | 'lightbox' = 'lightbox',
) => source === 'batch' ? deletePhotosGlobally(ids, callback) : detachPhotos(ids, callback)

const handleConfirmRemoveAssociation = detachPhotos

const handleSetCover = async (ids: string[]) => {
  if (!ids.length) return
  const photoId = ids[0]
  try {
    await faceApi.setCover(identityId, photoId)
    ElMessage.success('已设为封面')
    await fetchIdentity()
  } catch (e) {
    ElMessage.error('设置封面失败')
  }
}

const handleRescanApplied = async () => {
  await Promise.all([fetchIdentity(), fetchAllPhotos()])
}

const handlePhotoUpdate = (event: { facesChanged?: boolean }) => {
  if (event.facesChanged) facesChanged.value = true
}

const refreshChangedFaces = async () => {
  if (!facesChanged.value) return
  // Keep the viewer and undo action alive until the user finishes reviewing.
  facesChanged.value = false
  await handleRescanApplied()
}

const handlePersonCommand = (command: string) => {
  if (command === 'edit') {
    editDialogVisible.value = true
  } else if (command === 'rescan') {
    rescanDialogVisible.value = true
  } else if (command === 'timeline') {
    startPersonTimeline()
  }
}

const startPersonTimeline = () => {
  if (!identity.value) return
  uiStore.openAgentWithPrompt(
    `请加载 person-timeline Skill，为人物“${identity.value.identity_name}”生成只读时光机概览，identity_id=${identity.value.id}。先调用 get_person_timeline 展示跨年份分布和最多 5 个代表事件，再让我选择想深入查看的年份或经历；不要臆测人物关系，也不要修改人物或照片。`,
    true,
  )
}

onMounted(() => {
  fetchIdentity()
  fetchAllPhotos()
})
</script>

<style scoped>
/* Scoped styles */
</style>
