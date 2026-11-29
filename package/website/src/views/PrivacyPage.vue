<template>
  <div>
    <PageHeader title="私密空间" size="wide" large>
      <template #leading><BackButton to="/" label="返回首页" /></template>
      <template v-if="canBrowse" #actions>
        <IconButton :label="passwordTitle" :disabled="busy" @click="passwordDialog = true">
          <KeyRound class="h-5 w-5" aria-hidden="true" />
        </IconButton>
        <IconButton v-if="grant" label="立即上锁" @click="lock">
          <LockKeyhole class="h-5 w-5" aria-hidden="true" />
        </IconButton>
      </template>
    </PageHeader>

    <AppPage size="wide" class="space-y-5 py-5 md:py-6">
      <div v-if="passwordRequired === null && busy" class="flex items-center justify-center gap-2 py-12 ts-muted" role="status">
        <LoaderCircle class="h-5 w-5 animate-spin" aria-hidden="true" />正在读取私密空间
      </div>
      <EmptyState v-else-if="passwordRequired === null" title="无法打开私密空间" :description="error">
        <template #icon><FolderLock class="h-7 w-7" aria-hidden="true" /></template>
        <template #actions><PrimaryButton variant="secondary" @click="loadStatus">重试</PrimaryButton></template>
      </EmptyState>

      <SurfaceCard v-else-if="!canBrowse" class="mx-auto mt-3 max-w-md md:mt-10" padding="lg">
        <SectionHeader title="解锁私密空间">
          <template #icon><LockKeyhole class="h-5 w-5" aria-hidden="true" /></template>
        </SectionHeader>
        <form class="mt-5 space-y-4" @submit.prevent="unlock">
          <label class="block space-y-2 text-sm font-medium">
            <span>私密空间口令</span>
            <input v-model="password" class="ts-input w-full" type="password" required minlength="6" maxlength="72" autocomplete="current-password">
          </label>
          <p v-if="error" role="alert" class="text-sm text-red-600 dark:text-red-400">{{ error }}</p>
          <PrimaryButton type="submit" block :loading="busy">解锁</PrimaryButton>
          <PrimaryButton variant="ghost" block :disabled="busy" @click="error = ''; recoveryDialog = true">忘记私密空间口令</PrimaryButton>
        </form>
      </SurfaceCard>

      <template v-else>
        <div class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 md:flex" aria-label="私密相册工具栏">
          <div class="min-w-0 md:flex-1">
            <SectionHeader :title="albumTitle || '全部私密照片'" />
          </div>
          <el-select v-if="albums.length" id="private-album" :model-value="albumId"
            class="col-span-2 row-start-2 !w-full md:!w-48" aria-label="相册" :empty-values="[null, undefined]"
            :disabled="busy || gallery?.isSelectionMode" @change="selectAlbum">
            <el-option value="" label="全部私密照片" />
            <el-option v-for="album in albums" :key="album.id" :value="album.id" :label="album.name" />
          </el-select>
          <div class="col-start-2 row-start-1 flex shrink-0 items-center gap-1">
            <PrimaryButton v-if="items.length && !gallery?.isSelectionMode" variant="ghost" @click="gallery?.enterSelectionMode()">选择</PrimaryButton>
            <div v-if="!gallery?.isSelectionMode">
              <IconButton label="相册管理" aria-haspopup="menu" :aria-expanded="albumMenu" :disabled="busy" @click="albumMenu = !albumMenu">
                <MoreHorizontal class="h-5 w-5" aria-hidden="true" />
              </IconButton>
              <AdaptiveMenu v-model="albumMenu" title="相册管理" close-on-action>
                <button type="button" class="ts-action-row" @click="albumDialog = true"><FolderPlus aria-hidden="true" />新建相册</button>
                <button v-if="albumId" type="button" class="ts-action-row danger" @click="removeAlbum"><Trash2 aria-hidden="true" />删除相册</button>
              </AdaptiveMenu>
            </div>
          </div>
        </div>

        <p v-if="items.length && error && !viewerImage && !passwordDialog && !albumDialog" class="text-sm text-red-600 dark:text-red-400" role="alert">{{ error }}</p>
        <div v-if="busy && !items.length" class="flex items-center justify-center gap-2 py-12 ts-muted" role="status">
          <LoaderCircle class="h-5 w-5 animate-spin" aria-hidden="true" />正在加载照片
        </div>
        <EmptyState
          v-else-if="!items.length"
          :title="error ? '无法加载照片' : albumId ? '相册暂无照片' : '暂无私密照片'"
          :description="error ? error : albumId ? '在全部私密照片中选择照片，即可添加到相册。' : '可从照片详情、图库或人物相册移入照片。'"
        >
          <template #icon><ImageOff class="h-7 w-7" aria-hidden="true" /></template>
          <template #actions>
            <PrimaryButton v-if="error" variant="secondary" @click="reloadPhotos">重试</PrimaryButton>
            <PrimaryButton v-else-if="albumId" variant="secondary" @click="selectAlbum('')">查看全部私密照片</PrimaryButton>
            <RouterLink v-else to="/photos" class="ts-button ts-button-secondary">前往图库</RouterLink>
          </template>
        </EmptyState>
        <template v-else>
          <PhotoGallery
            ref="gallery" :key="albumId" :photos="galleryImages" :timeline-stats="timelineStats"
            :show-action-bar="false" :selection-action-columns="Number(availableAlbums.length > 0) + Number(Boolean(albumId)) + 1"
            :load-thumbnail="loadThumbnail" layout-mode="grid" class="!min-h-0"
            @click-photo="openPhoto" @selection-change="selectedIds = $event"
          >
            <template #selection-actions>
              <button v-if="availableAlbums.length" type="button" class="ts-icon-button ts-button-ghost"
                :disabled="busy || !selectedIds.length" @click="albumPicker = true">
                <ImagePlus class="h-5 w-5" aria-hidden="true" /><span>加入相册</span>
              </button>
              <button v-if="albumId" type="button" class="ts-icon-button ts-button-ghost"
                :disabled="busy || !selectedIds.length" @click="removePhotos">
                <ImageMinus class="h-5 w-5" aria-hidden="true" /><span>移出相册</span>
              </button>
              <button type="button" class="ts-icon-button ts-button-ghost"
                :disabled="busy || !selectedIds.length" @click="restorePhotos">
                <RotateCcw class="h-5 w-5" aria-hidden="true" /><span>恢复到图库</span>
              </button>
            </template>
          </PhotoGallery>
        </template>
        <div v-if="hasMore" ref="pageEnd" class="flex min-h-6 items-center justify-center gap-2">
          <div v-if="loadingNext" class="flex items-center gap-2 text-sm ts-muted" role="status">
            <LoaderCircle class="h-4 w-4 animate-spin" aria-hidden="true" />正在加载照片
          </div>
          <template v-else-if="nextPageError">
            <span class="text-sm text-red-600 dark:text-red-400" role="alert">{{ nextPageError }}</span>
            <PrimaryButton variant="ghost" :disabled="busy" @click="loadNextPage">重试</PrimaryButton>
          </template>
        </div>
      </template>
    </AppPage>

    <ResponsiveDialog v-model="albumPicker" title="加入相册" max-width="26rem">
      <button v-for="album in availableAlbums" :key="album.id" type="button" class="ts-action-row"
        :disabled="busy" @click="albumPicker = false; addToAlbum(album.id)">
        <Images aria-hidden="true" /><span>{{ album.name }}</span>
      </button>
    </ResponsiveDialog>

    <ResponsiveDialog v-model="albumDialog" title="新建相册" max-width="26rem" @close="albumName = ''; error = ''">
      <form id="private-album-form" @submit.prevent="addAlbum">
        <label class="block space-y-2 text-sm font-medium">
          <span>相册名称</span>
          <input v-model.trim="albumName" class="ts-input w-full" maxlength="100" required>
        </label>
        <p v-if="error" role="alert" class="mt-3 text-sm text-red-600 dark:text-red-400">{{ error }}</p>
      </form>
      <template #footer>
        <div class="flex justify-end gap-2">
          <PrimaryButton variant="secondary" @click="albumDialog = false; albumName = ''; error = ''">取消</PrimaryButton>
          <PrimaryButton type="submit" form="private-album-form" :disabled="!albumName" :loading="busy">创建相册</PrimaryButton>
        </div>
      </template>
    </ResponsiveDialog>

    <ResponsiveDialog v-model="passwordDialog" :title="passwordTitle" max-width="26rem" @close="resetPasswordForm(); error = ''">
      <form id="private-password-form" class="space-y-4" @submit.prevent="changePassword(newPassword)">
        <label v-if="passwordRequired" class="block space-y-2 text-sm font-medium">
          <span>当前口令</span>
          <input v-model="password" class="ts-input w-full" type="password" autocomplete="current-password" minlength="6" maxlength="72" required>
        </label>
        <label class="block space-y-2 text-sm font-medium">
          <span>新口令</span>
          <input v-model="newPassword" class="ts-input w-full" type="password" autocomplete="new-password" minlength="6" maxlength="72" required>
        </label>
        <p v-if="error" role="alert" class="text-sm text-red-600 dark:text-red-400">{{ error }}</p>
      </form>
      <template #footer>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <PrimaryButton v-if="passwordRequired" variant="ghost" :disabled="busy || password.length < 6" @click="removePassword">移除口令</PrimaryButton>
          <PrimaryButton type="submit" form="private-password-form" :loading="busy">保存口令</PrimaryButton>
        </div>
      </template>
    </ResponsiveDialog>

    <ResponsiveDialog v-model="recoveryDialog" title="重置私密空间口令" max-width="26rem" @close="resetRecoveryForm">
      <p class="ts-muted mb-4 text-sm">使用当前账号的登录密码验证身份，然后设置新口令。</p>
      <form id="private-recovery-form" class="space-y-4" @submit.prevent="recoverPassword">
        <label class="block space-y-2 text-sm font-medium">
          <span>账号登录密码</span>
          <input v-model="accountPassword" class="ts-input w-full" type="password" autocomplete="current-password" required maxlength="72">
        </label>
        <label class="block space-y-2 text-sm font-medium">
          <span>新私密空间口令</span>
          <input v-model="recoveryPassword" class="ts-input w-full" type="password" autocomplete="new-password" required minlength="6" maxlength="72">
        </label>
        <p v-if="error" role="alert" class="text-sm text-red-600 dark:text-red-400">{{ error }}</p>
      </form>
      <template #footer>
        <PrimaryButton type="submit" form="private-recovery-form" block :loading="busy">重置口令</PrimaryButton>
      </template>
    </ResponsiveDialog>

    <PhotoLightbox
      v-if="canBrowse" :visible="Boolean(viewerImage)" :image="viewerImage" :images="galleryImages"
      :current-index="viewerIndex" :has-prev="viewerIndex > 0"
      :has-next="viewerIndex >= 0 && (viewerIndex < galleryImages.length - 1 || hasMore)"
      private-media :allow-add-to-person="false" :metadata-loader="loadMetadata" :original-loader="loadOriginal"
      @close="clearPreview" @prev="navigatePhoto(-1)" @next="navigatePhoto(1)"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useIntersectionObserver } from '@vueuse/core'
import { FolderLock, FolderPlus, ImageMinus, ImageOff, ImagePlus, Images, KeyRound, LoaderCircle, LockKeyhole, MoreHorizontal, RotateCcw, Trash2 } from 'lucide-vue-next'
import { ElMessage, ElMessageBox } from 'element-plus'
import AdaptiveMenu from '@/components/ui/AdaptiveMenu.vue'
import { formatVideoDuration } from '@/utils/videoDuration'
import BackButton from '@/components/ui/BackButton.vue'
import { AppPage, EmptyState, IconButton, PageHeader, PrimaryButton, ResponsiveDialog, SectionHeader, SurfaceCard } from '@/components/ui'
import PhotoGallery from '@/components/PhotoGallery.vue'
import PhotoLightbox from '@/components/PhotoLightbox.vue'
import { timelineParts } from '@/utils/photoTimeline'
import type { AlbumImage, TimelineStats } from '@/types/album'
import { privacyApi, type PrivatePhoto, type PrivateAlbum } from '@/api/privacy'
import { usePrivacyStore } from '@/stores/privacy'

const privacy = usePrivacyStore()
const passwordRequired = ref<boolean | null>(null)
const grant = ref('')
const password = ref('')
const newPassword = ref('')
const albums = ref<PrivateAlbum[]>([])
const albumId = ref('')
const albumName = ref('')
const items = ref<PrivatePhoto[]>([])
const busy = ref(false)
const error = ref('')
const hasMore = ref(false)
const pageEnd = ref<HTMLElement | null>(null)
const loadingNext = ref(false)
const nextPageError = ref('')
let nextPageRequest: Promise<void> | undefined
const gallery = ref<InstanceType<typeof PhotoGallery> | null>(null)
const selectedIds = ref<string[]>([])
const viewerImage = ref<AlbumImage | null>(null)
let viewerRequest: AbortController | undefined
const viewerUrls: string[] = []
const albumDialog = ref(false)
const albumMenu = ref(false)
const albumPicker = ref(false)
const availableAlbums = computed(() => albums.value.filter(album => album.id !== albumId.value))
const passwordDialog = ref(false)
const recoveryDialog = ref(false)
const accountPassword = ref('')
const recoveryPassword = ref('')
const galleryImages = computed<AlbumImage[]>(() => items.value.map(photo => ({
  id: photo.id,
  filename: photo.filename || '未命名照片',
  file_type: photo.file_type,
  photoTime: photo.photo_time,
  uploadTime: photo.upload_time,
  timestamp: photo.photo_time ? new Date(photo.photo_time).getTime() : NaN,
  hasPhotoTime: Boolean(photo.photo_time),
  width: photo.width ?? undefined,
  height: photo.height ?? undefined,
  size: photo.size ?? undefined,
  duration: photo.file_type === 'video' ? formatVideoDuration(photo.duration) : undefined,
  albumIds: albumId.value ? [albumId.value] : [],
  url: '', thumbnail: '', preview: '', srcset: '',
})))
const timelineStats = computed<TimelineStats>(() => {
  const days = new Map<string, TimelineStats['timeline'][number]>()
  for (const photo of galleryImages.value) {
    const { year, month, day, dayKey } = timelineParts(photo.timestamp)
    const entry = days.get(dayKey)
    if (entry) entry.count++
    else days.set(dayKey, { year, month, day, count: 1 })
  }
  return { total_photos: items.value.length, time_range: { start: null, end: null }, timeline: [...days.values()] }
})
const viewerIndex = computed(() => galleryImages.value.findIndex(photo => photo.id === viewerImage.value?.id))
const canBrowse = computed(() => passwordRequired.value === false || Boolean(grant.value))
const albumTitle = computed(() => albums.value.find(album => album.id === albumId.value)?.name || '')
const passwordTitle = computed(() => passwordRequired.value ? '口令设置' : '设置口令')
let lockTimer: number | undefined
let active = true

// Re-observe after each request, including when another page still fits in the viewport.
const pageEndTarget = computed(() => (
  canBrowse.value && hasMore.value && !busy.value && !loadingNext.value && !nextPageError.value &&
  !viewerImage.value && !albumDialog.value && !albumMenu.value && !albumPicker.value && !passwordDialog.value
    ? pageEnd.value
    : null
))
const pageScrollRoot = computed(() => {
  const main = pageEnd.value?.closest('main')
  return main && window.getComputedStyle(main).overflowY === 'auto' ? main : null
})
useIntersectionObserver(pageEndTarget, ([entry]) => {
  if (entry?.isIntersecting && entry.target === pageEndTarget.value) void loadNextPage()
}, { root: pageScrollRoot, rootMargin: '0px 0px 640px' })

const loadThumbnail = (id: string, signal: AbortSignal) => privacyApi.preview(grant.value, id, signal)
const loadMetadata = (id: string) => privacyApi.metadata(grant.value, id)
const loadOriginal = (id: string, signal?: AbortSignal) => privacyApi.original(grant.value, id, signal)

function clearPreview() {
  viewerRequest?.abort()
  viewerRequest = undefined
  viewerImage.value = null
  for (const url of viewerUrls.splice(0)) URL.revokeObjectURL(url)
}

function clearGrant() {
  window.clearTimeout(lockTimer)
  grant.value = ''
  password.value = ''
  newPassword.value = ''
  albums.value = []
  albumId.value = ''
  gallery.value?.exitSelectionMode()
  selectedIds.value = []
  albumDialog.value = false
  albumMenu.value = false
  albumPicker.value = false
  passwordDialog.value = false
  recoveryDialog.value = false
  accountPassword.value = ''
  recoveryPassword.value = ''
  albumName.value = ''
  items.value = []
  hasMore.value = false
  nextPageError.value = ''
  clearPreview()
}

async function run(action: () => Promise<void>, errorTarget = error) {
  if (busy.value) return
  busy.value = true
  errorTarget.value = ''
  try {
    await action()
  } catch (cause) {
    const failure = cause as { response?: { status?: number; data?: { detail?: string } }; msg?: string }
    if (failure.response?.status === 423) {
      clearGrant()
      passwordRequired.value = null
      try {
        await initialize()
        return
      } catch {
        passwordRequired.value = null
      }
    }
    errorTarget.value = failure.msg || failure.response?.data?.detail || '操作失败，请重试'
  } finally {
    busy.value = false
  }
}

async function refresh(reset: boolean) {
  const ticket = grant.value
  const album = albumId.value
  const cursor = reset ? undefined : items.value[items.value.length - 1]
  if (reset) nextPageError.value = ''
  const page = await privacyApi.photos(ticket, cursor, album || undefined)
  if (!active || ticket !== grant.value || album !== albumId.value) return
  items.value = reset ? page : [...items.value, ...page]
  hasMore.value = page.length === 50
}

const reloadPhotos = () => run(() => refresh(true))

function loadNextPage() {
  if (nextPageRequest) return nextPageRequest
  if (busy.value || !hasMore.value) return
  loadingNext.value = true
  nextPageRequest = run(() => refresh(false), nextPageError).finally(() => {
    nextPageRequest = undefined
    loadingNext.value = false
  })
  return nextPageRequest
}

function selectAlbum(id: string) {
  gallery.value?.exitSelectionMode()
  selectedIds.value = []
  albumId.value = id
  items.value = []
  hasMore.value = false
  return reloadPhotos()
}
async function loadSpace() {
  const ticket = grant.value
  const result = await privacyApi.albums(ticket)
  if (!active || ticket !== grant.value) return
  albums.value = result
  await refresh(true)
}

async function initialize() {
  let status = await privacyApi.status()
  if (!status.exists) {
    await privacyApi.setup(null)
    status = await privacyApi.status()
  }
  if (!active) return
  passwordRequired.value = status.password_required
  if (!status.password_required) await loadSpace()
}

const loadStatus = () => run(initialize)
onMounted(loadStatus)

function unlock() {
  return run(async () => {
    try {
      const nextGrant = await privacyApi.unlock(password.value)
      if (!active) {
        await privacyApi.lock()
        return
      }
      grant.value = nextGrant
      lockTimer = window.setTimeout(() => void lock(), 15 * 60 * 1000)
      await loadSpace()
    } finally {
      password.value = ''
    }
  })
}

async function lock() {
  clearGrant()
  try { await privacyApi.lock() } catch { error.value = '本页已上锁，服务端授权将在到期时失效' }
}

function addAlbum() {
  return run(async () => {
    await privacyApi.createAlbum(grant.value, albumName.value)
    albums.value = await privacyApi.albums(grant.value)
    albumDialog.value = false
    albumName.value = ''
  })
}

async function removeAlbum() {
  try { await ElMessageBox.confirm('删除后照片仍保留在私密空间。', '删除私密相册') } catch { return }
  return run(async () => {
    await privacyApi.deleteAlbum(grant.value, albumId.value)
    albumId.value = ''
    albums.value = await privacyApi.albums(grant.value)
    await refresh(true)
  })
}

async function applySelection(action: (ids: string[]) => Promise<unknown>) {
  const ids = [...selectedIds.value]
  // Respect the existing API's bounded write batches.
  let completed = 0
  try {
    for (let start = 0; start < ids.length; start += 500) {
      const batch = ids.slice(start, start + 500)
      await action(batch)
      completed += batch.length
    }
  } finally {
    if (completed) {
      gallery.value?.exitSelectionMode()
      if (completed < ids.length) ElMessage.warning(`已处理 ${completed} 项，其余未完成`)
    }
  }
}

function addToAlbum(target: string) {
  if (!target || !selectedIds.value.length) return
  return run(async () => {
    await applySelection(ids => privacyApi.moveIntoAlbum(grant.value, target, ids))
    ElMessage.success('已添加到相册')
  })
}

async function restorePhotos() {
  try { await ElMessageBox.confirm('恢复后，原有相册和分享可能重新显示这些照片。', '恢复到图库') } catch { return }
  return run(async () => {
    try {
      await applySelection(ids => privacyApi.restore(grant.value, ids))
    } finally {
      privacy.invalidatePhotos()
      await refresh(true)
    }
  })
}

function removePhotos() {
  return run(async () => {
    try {
      await applySelection(ids => privacyApi.removeFromAlbum(grant.value, albumId.value, ids))
    } finally {
      await refresh(true)
    }
  })
}

async function openPhoto(photo: AlbumImage) {
  viewerRequest?.abort()
  const request = new AbortController()
  viewerRequest = request
  error.value = ''
  const { signal } = request
  try {
    const thumbnail = loadThumbnail(photo.id, signal).catch(() => undefined)
    const video = photo.file_type === 'video' ? loadOriginal(photo.id, signal) : undefined
    const live = photo.file_type === 'live_photo' ? privacyApi.liveVideo(grant.value, photo.id, signal).catch(() => undefined) : undefined
    const [preview, videoFile, liveVideo] = await Promise.all([thumbnail, video, live])
    const original = videoFile || (!preview ? await loadOriginal(photo.id, signal) : undefined)
    if (signal.aborted) return
    const makeUrl = (blob?: Blob) => {
      if (!blob) return ''
      const url = URL.createObjectURL(blob)
      viewerUrls.push(url)
      return url
    }
    const previous = viewerUrls.splice(0)
    const previewUrl = makeUrl(preview)
    const liveUrl = makeUrl(liveVideo)
    viewerImage.value = { ...photo, preview: previewUrl, thumbnail: previewUrl, url: makeUrl(original), live_photo_video_url: liveUrl, has_live_video: Boolean(liveUrl) }
    for (const url of previous) URL.revokeObjectURL(url)
  } catch {
    if (!signal.aborted) ElMessage.error('照片无法打开，请重试')
  }
}

async function navigatePhoto(delta: number) {
  const next = viewerIndex.value + delta
  if (next >= galleryImages.value.length && hasMore.value) await loadNextPage()
  const photo = galleryImages.value[next]
  if (photo && viewerImage.value) await openPhoto(photo)
}

function resetPasswordForm() {
  password.value = ''
  newPassword.value = ''
}

function resetRecoveryForm() {
  accountPassword.value = ''
  recoveryPassword.value = ''
  error.value = ''
}

function recoverPassword() {
  return run(async () => {
    await privacyApi.recoverPassword(accountPassword.value, recoveryPassword.value)
    clearGrant()
    passwordRequired.value = true
    ElMessage.success('口令已重置，请使用新口令解锁')
  })
}

async function removePassword() {
  try { await ElMessageBox.confirm('移除口令后，登录此账号即可打开私密空间。', '移除口令') } catch { return }
  return changePassword(null)
}

function changePassword(next: string | null) {
  return run(async () => {
    try {
      await privacyApi.changePassword(passwordRequired.value ? password.value : null, next)
      clearGrant()
      passwordRequired.value = next !== null
      if (next === null) await loadSpace()
      ElMessage.success(next === null ? '已移除口令' : '已保存口令')
    } finally {
      password.value = ''
      newPassword.value = ''
    }
  })
}

onUnmounted(() => {
  active = false
  const hadGrant = Boolean(grant.value)
  clearGrant()
  if (hadGrant) void privacyApi.lock().catch(() => undefined)
})
</script>
