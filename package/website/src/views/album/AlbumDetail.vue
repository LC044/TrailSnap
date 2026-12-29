<template>
  <UnifiedPhotoPage
    class="album-spread-page"
    :title="album?.title || '相册详情'"
    :subtitle="`${album?.count || 0} 个项目`"
    :loading="photoStore.loading"
    :allow-upload="false"
    :photos="images"
    :timeline-stats="photoStore.timelineStats"
    :timeline-items="timelineItems"
    :delete-label="isUserAlbum ? '从相册中移除' : '删除'"
    :remove-label="isUserAlbum ? '从相册中移除' : ''"
    :pending-remove-ids="pendingRemoveIds"
    :has-more="photoStore.hasMore"
    :update-available="photoStore.dataStale"
    update-message="相册内容已更新，点击刷新"
    @back="goBack"
    @load-more="loadMorePhotos"
    @retry="photoStore.loadAlbumPhotos(albumId, true)"
    @confirm-delete="handleConfirmDelete"
    @confirm-remove-association="handleConfirmRemoveAssociation"
    @remove-from-album="handleBatchRemoveFromAlbum"
    @photo-update="handlePhotoUpdate"
    @set-cover="setCover"
    :refresh-data="refreshAlbumData"
  >
    <template #intro>
      <section v-if="album" class="album-spread" aria-label="相册封面">
        <div class="album-spread-copy">
          <span class="album-spread-type"><BookOpen />{{ albumKindLabel }}</span>
          <p class="album-spread-title">{{ album.title }}</p>
          <p v-if="album.description" class="album-spread-description">{{ album.description }}</p>
          <span class="album-spread-count">{{ album.count.toLocaleString('zh-CN') }} 个项目</span>
        </div>
        <div class="album-spread-visual" aria-hidden="true">
          <img v-if="album.cover.id && coverSrc !== brokenCover" :src="coverSrc" alt="" fetchpriority="high" @error="brokenCover = coverSrc" />
          <Images v-else class="album-spread-placeholder" />
        </div>
      </section>
    </template>
    <template #empty>
      <div class="album-spread-empty">
        <Images aria-hidden="true" />
        <p>这个相册还没有照片</p>
        <button v-if="isUserAlbum" type="button" class="ts-button ts-button-secondary" @click="showPhotoSelector = true">添加照片</button>
      </div>
    </template>
    <template #header-actions>
      <button
        v-if="album?.type === 'custom' || album?.type === 'user'"
        @click="showPhotoSelector = true"
        class="ts-glass-button sm:px-4 font-medium text-sm"
        title="添加照片"
      >
        <ImagePlus class="w-5 h-5" />
        <span class="hidden sm:inline">添加照片</span>
      </button>
      <div v-if="isUserAlbum && album?.ownerId === userStore.userInfo?.id" class="relative">
        <button type="button" class="ts-glass-button" aria-label="批量处理此相册" :aria-expanded="showToolMenu" @click="showToolMenu = !showToolMenu">
          <Wrench class="h-5 w-5" />
        </button>
        <AdaptiveMenu v-model="showToolMenu" title="处理此相册" close-on-action mobile-presentation="popover">
          <button type="button" class="ts-action-row" @click="router.push({ path: '/toolbox/organize', query: { album: albumId } })"><Folder class="h-[18px] w-[18px]" />整理这些影像</button>
          <button type="button" class="ts-action-row" @click="router.push({ path: '/toolbox/rename', query: { album: albumId } })"><Tag class="h-[18px] w-[18px]" />批量重命名</button>
        </AdaptiveMenu>
      </div>
      <el-dropdown
        v-if="album && album.type !== 'system'"
        trigger="click"
        @command="handleMenuCommand"
      >
        <button
          type="button"
          class="ts-glass-button"
          title="更多操作"
          aria-label="更多操作"
        >
          <MoreVertical class="w-5 h-5" />
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="edit">
              <Edit2 class="mr-2 inline h-4 w-4" />
              <span>编辑相册</span>
            </el-dropdown-item>
            <el-dropdown-item command="cover">
              <ImageIcon class="mr-2 inline h-4 w-4" />
              <span>更换封面</span>
            </el-dropdown-item>
            <el-dropdown-item command="delete" divided>
              <Trash2 class="mr-2 inline h-4 w-4 text-red-500" />
              <span class="text-red-500">删除相册</span>
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </template>
    <template #after-content><TicketContextSection v-if="album && album.ownerId === userStore.userInfo?.id" kind="album" :context-id="albumId" :editable="isUserAlbum" class="mx-[var(--ts-page-gutter)] mt-4 mb-4" /></template>
    <template #extra-modals>
      <PhotoSelectorDialog
        v-model="showPhotoSelector"
        :store="selectionStore"
        :title="'添加到 ' + (album?.title || '')"
        @select="handleAddPhotosToAlbum"
      />

      <!-- Edit Album Modal (简化版:仅支持 name + description,适用于 user/custom 相册) -->
      <el-dialog
        v-model="showEditModal"
        title="编辑相册"
        :width="editDialogWidth"
        class="rounded-xl"
        destroy-on-close
      >
        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">相册名称</label>
            <input
              v-model="editForm.name"
              type="text"
              class="w-full px-3 py-2 border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:ring-2 focus:ring-primary-500 outline-none transition-all"
              placeholder="请输入相册名称"
            />
          </div>
          <div>
            <label class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">描述 (可选)</label>
            <textarea
              v-model="editForm.description"
              rows="3"
              class="w-full px-3 py-2 border border-gray-300 dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:ring-2 focus:ring-primary-500 outline-none transition-all resize-none"
              placeholder="相册描述..."
            ></textarea>
          </div>
        </div>
        <template #footer>
          <div class="flex justify-end gap-3">
            <button
              @click="showEditModal = false"
              class="px-4 py-2 text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 rounded-lg transition-colors"
            >
              取消
            </button>
            <button
              @click="submitEdit"
              class="px-4 py-2 bg-primary-500 hover:bg-primary-600 text-white rounded-lg shadow-lg shadow-primary-500/20 transition-all active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed"
              :disabled="!editForm.name.trim() || editLoading"
            >
              {{ editLoading ? '保存中...' : '保存' }}
            </button>
          </div>
        </template>
      </el-dialog>

      <PhotoSelectorDialog
        v-model="showCoverSelector"
        :store="coverPickerStore"
        :album-id="albumId"
        :title="'选择 ' + (album?.title || '') + ' 的封面'"
        single-select
        @select="handleCoverSelected"
      />
    </template>
  </UnifiedPhotoPage>
</template>

<script setup lang="ts">
import TicketContextSection from '@/views/ticket/components/TicketContextSection.vue'
import { useUserStore } from '@/stores/user'
import { ref, computed, onMounted, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAppBack } from '@/composables/useAppBack'
import { useOverlayStack } from '@/composables/useOverlayStack'
import { useWindowSize } from '@vueuse/core'
import { useAlbumStore } from '@/stores/albumStore'
import { usePhotoStore } from '@/stores/photoStore'
import { useSelectionStore } from '@/stores/selectionStore'
import { useAlbumCoverPickerStore } from '@/stores/albumCoverPickerStore'
import { albumService } from '@/api/album'
import { BookOpen, Folder, ImagePlus, Images, MoreVertical, Edit2, Trash2, Wrench, Tag, Image as ImageIcon } from 'lucide-vue-next'
import AdaptiveMenu from '@/components/ui/AdaptiveMenu.vue'
import UnifiedPhotoPage from '@/components/UnifiedPhotoPage.vue'
import PhotoSelectorDialog from '@/components/PhotoSelectorDialog.vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const route = useRoute()
const router = useRouter()
const goBack = useAppBack('/album')
const albumStore = useAlbumStore()
const userStore = useUserStore()
const photoStore = usePhotoStore()
const selectionStore = useSelectionStore()
// 封面只能从本相册照片中选：独立 store，避免与“添加照片”（全部照片）共用上下文
const coverPickerStore = useAlbumCoverPickerStore()
const albumId = route.params.id as string

// State
const album = computed(() => albumStore.getAlbumDetails(albumId))
const coverSrc = computed(() => album.value?.cover.preview || album.value?.cover.thumbnail || '')
const brokenCover = ref('')
const albumKindLabel = computed(() => {
  if (album.value?.type === 'smart') return '智能相册'
  if (album.value?.type === 'conditional') return '条件相册'
  return '相册'
})
const images = computed(() => photoStore.images)
// 当前后端创建的普通相册类型为 user；兼容已有的 legacy custom 数据。
const isUserAlbum = computed(() => album.value?.type === 'user' || album.value?.type === 'custom')

// UI State
const showPhotoSelector = ref(false)
const showToolMenu = ref(false)

const pendingRemoveIds = ref(new Set<string>())

// 编辑相册(简化弹窗:仅 name + description)
const showEditModal = ref(false)
const editLoading = ref(false)
const editForm = reactive({ name: '', description: '' })
useOverlayStack(showEditModal, () => { showEditModal.value = false })

// 更换封面
const showCoverSelector = ref(false)


const { width } = useWindowSize()
const editDialogWidth = computed(() => width.value < 640 ? 'calc(100% - 24px)' : '480px')

// Used by UnifiedPhotoPage for sidebar
const timelineItems = computed(() => photoStore.timelineStats?.timeline || [])

// Actions
const handleAddPhotosToAlbum = async (ids: string[]) => {
    if (ids.length === 0) return
    try {
        await albumStore.addPhotosToAlbum(ids, 'add_to_album', albumId)
        ElMessage.success(`成功添加 ${ids.length} 张照片`)
        showPhotoSelector.value = false
        photoStore.resetAll()
        albumStore.fetchAlbums()
        photoStore.loadAlbumPhotos(albumId, true)
    } catch (e) {
        console.error(e)
        ElMessage.error('添加失败')
    }
}

const loadMorePhotos = () => {
    photoStore.loadAlbumPhotos(albumId)
}

const handlePhotoUpdate = (event: { id: string, location?: string, tags?: string[] }) => {
    const img = photoStore.images.find(i => i.id === event.id)
}

const refreshAlbumData = async () => {
    try {
        await Promise.all([
            albumStore.fetchAlbums(),
            photoStore.refreshCurrentContext(),
        ])
        return true
    } catch (error) {
        console.error('刷新相册失败', error)
        return false
    }
}

const setCover = async (ids: string[]) => {
  try {
    await albumService.setAlbumCover(albumId, ids[0])
    ElMessage.success('封面已更新')
  } catch (e) {
    ElMessage.error('封面更新失败')
  }
}

// 菜单命令:edit / cover / delete
const openEditModal = () => {
  if (!album.value) return
  editForm.name = album.value.title || album.value.name || ''
  editForm.description = album.value.description || ''
  showEditModal.value = true
}

const submitEdit = async () => {
  if (!album.value || !editForm.name.trim()) return
  editLoading.value = true
  try {
    await albumStore.updateAlbum(albumId, {
      name: editForm.name.trim(),
      description: editForm.description,
      type: album.value.type,
    })
    await albumStore.fetchAlbums()
    showEditModal.value = false
    ElMessage.success('相册已更新')
  } catch (e) {
    console.error(e)
    ElMessage.error('更新失败')
  } finally {
    editLoading.value = false
  }
}

const openCoverSelector = () => {
  if (album.value?.count === 0) {
    ElMessage.warning('相册内暂无照片,无法更换封面')
    return
  }
  showCoverSelector.value = true
}

const handleCoverSelected = async (ids: string[]) => {
  if (ids.length === 0) return
  try {
    await albumStore.setAlbumCover(albumId, ids[0])
    await albumStore.fetchAlbums()
    showCoverSelector.value = false
    ElMessage.success('封面已更新')
  } catch (e) {
    console.error(e)
    ElMessage.error('封面更新失败')
  }
}

const deleteCurrentAlbum = async () => {
  if (!album.value) return
  try {
    await ElMessageBox.confirm(
      `确定要删除相册 "${album.value.title}" 吗?相册内的照片不会被删除。`,
      '删除相册',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
    await albumStore.deleteAlbum(albumId)
    ElMessage.success('相册已删除')
    router.push('/album')
  } catch (e) {
    if (e !== 'cancel') {
      console.error(e)
      ElMessage.error('删除失败')
    }
  }
}

const handleMenuCommand = (command: string) => {
  if (command === 'edit') openEditModal()
  else if (command === 'cover') openCoverSelector()
  else if (command === 'delete') deleteCurrentAlbum()
}

// 仅解除相册关联，照片本体保留
const detachPhotos = async (ids: string[], callback: (success: boolean) => void) => {
    try {
        await albumStore.removePhotosFromAlbum(albumId, ids)
        photoStore.removeLocalPhotos(ids)
        ElMessage.success('已移出相册')
        callback(true)
        void albumStore.fetchAlbums()
    } catch (e) {
        console.error(e)
        ElMessage.error('移出失败')
        callback(false)
    }
}

// 主删除按钮：删除照片本体，移入回收站
const deletePhotosGlobally = async (ids: string[], callback: (success: boolean) => void) => {
    try {
        await photoStore.deletePhotos(ids)
        ElMessage.success(`已删除 ${ids.length} 张照片，可在回收站恢复`)
        callback(true)
        void albumStore.fetchAlbums()
    } catch (e) {
        console.error(e)
        ElMessage.error('删除失败')
        callback(false)
    }
}

// 批量主按钮 = 默认删除；灯箱沿用原有语义（普通相册只移出，系统相册真删除）
const handleConfirmDelete = (
    ids: string[],
    callback: (success: boolean) => void,
    source: 'batch' | 'lightbox' = 'lightbox',
) => {
    if (source === 'batch' || !isUserAlbum.value) return deletePhotosGlobally(ids, callback)
    return detachPhotos(ids, callback)
}

const handleConfirmRemoveAssociation = detachPhotos

const handleBatchRemoveFromAlbum = async (ids: string[]) => {
    if (ids.length === 0) return
    if (album.value?.type !== 'user') {
        ElMessage.warning('仅普通相册支持批量移出')
        return
    }
    // Optimistic UI: Mark as pending remove (shrink animation)
    ids.forEach(id => pendingRemoveIds.value.add(id))

    // Timeout Promise (3s)
    const timeout = new Promise((_, reject) => 
        setTimeout(() => reject(new Error('Timeout')), 3000)
    )

    try {
        await Promise.race([
            albumStore.removePhotosFromAlbum(albumId, ids),
            timeout
        ])

        photoStore.removeLocalPhotos(ids)
        ElMessage.success('已移出相册')

        // Clear pending IDs after successful removal and reload
        // We delay slightly to ensure the list update has processed
        setTimeout(() => {
             ids.forEach(id => pendingRemoveIds.value.delete(id))
        }, 500)
    } catch (e: any) {
        if (e.message === 'Timeout') {
            ElMessage.warning('操作超时，标记为待删除')
            // Keep in pendingRemoveIds to maintain visual state
        } else {
            ElMessage.error('移出失败')
            // Revert optimistic update on error
            ids.forEach(id => pendingRemoveIds.value.delete(id))
        }
    }
}

onMounted(() => {
    photoStore.resetAll()
    albumStore.fetchAlbums()
    photoStore.loadAlbumPhotos(albumId, true)
})

</script>

<style scoped>
.album-spread {
  display: grid;
  grid-template-columns: minmax(0, .9fr) minmax(0, 1fr);
  min-height: 230px;
  margin: 12px 0 24px;
  overflow: hidden;
  border: 1px solid var(--ts-color-border);
  border-radius: 22px;
  background: var(--ts-journal-rail);
}
.album-spread-copy { display: flex; flex-direction: column; gap: 11px; justify-content: center; padding: clamp(18px, 3vw, 42px); min-width: 0; }
.album-spread-type, .album-spread-count { display: flex; align-items: center; gap: 7px; font-size: 12px; color: var(--ts-color-text-secondary); }
.album-spread-type svg { width: 15px; }
.album-spread-title { font: 700 clamp(30px, 4.5vw, 60px)/1.13 var(--ts-journal-serif); overflow-wrap: anywhere; letter-spacing: -.045em; }
.album-spread-description { color: var(--ts-color-text-secondary); line-height: 1.55; font-size: 14px; overflow-wrap: anywhere; }
.album-spread-visual { position: relative; display: grid; place-items: center; background: #273449; min-height: 100%; }
.album-spread-visual img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.album-spread-placeholder { width: 48px; height: 48px; color: var(--ts-journal-on-image); stroke-width: 1; }
.album-spread-empty { display: grid; justify-items: center; gap: 13px; padding: 38px 16px; color: var(--ts-color-text-secondary); border: 1px dashed var(--ts-color-border); border-radius: 16px; }
@media (max-width: 639px) {
  .album-spread { margin: 8px 0 16px; grid-template-columns: minmax(0, 1fr); min-height: 0; }
  .album-spread-copy { grid-row: 2; padding-block: 15px 18px; gap: 7px; }
  .album-spread-title { font-size: clamp(27px, 7vw, 39px); }
  .album-spread-visual { min-height: 0; aspect-ratio: 2.05; }
}
</style>
