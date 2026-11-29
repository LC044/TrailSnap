<template>
  <Transition
    name="metadata-sheet"
    :css="!mobileDragging && !mobileSettling"
    @after-leave="destroyPreviewMap"
  >
  <div
    v-if="visible"
    data-testid="photo-metadata-panel"
    class="photo-metadata-panel w-80 flex-shrink-0 bg-white dark:bg-gray-900 border-l border-gray-200 dark:border-gray-800 h-full overflow-y-auto z-[103] shadow-2xl"
    :class="{ 'is-mobile-dragging': mobileDragging, 'is-mobile-settling': mobileSettling }"
    :style="mobilePanelStyle"
    @click.stop
    @touchstart.passive="startSheetTouch"
    @touchmove="moveSheetTouch"
    @touchend="endSheetTouch"
    @touchcancel="cancelSheetTouch"
  >
    <!-- Header -->
    <div class="metadata-sheet-header p-4 border-b border-gray-100 dark:border-gray-800 flex items-center justify-between sticky top-0 bg-white/95 dark:bg-gray-900/95 backdrop-blur z-10">
        <span class="metadata-drag-handle md:hidden absolute top-2 left-1/2 -translate-x-1/2 w-10 h-1 rounded-full bg-gray-300 dark:bg-gray-600"></span>
        <h3 class="font-bold text-gray-900 dark:text-white">照片信息</h3>
        <button @click="$emit('close')" aria-label="关闭照片信息" class="ts-icon-button ts-button-ghost rounded-full bg-gray-100 dark:bg-gray-800 hover:bg-gray-200 dark:hover:bg-gray-700 text-gray-500 dark:text-gray-200">
            <X class="w-4 h-4 md:hidden" />
            <PanelRightClose v-if="visible" class="hidden md:block w-4 h-4" />
            <PanelRightOpen v-else class="w-4 h-4" />
        </button>
    </div>

    <div v-if="$slots.actions" class="px-4 pt-3"><slot name="actions" /></div>

    <div v-if="loading" class="p-8 flex justify-center">
        <Loader2 class="w-6 h-6 animate-spin text-primary-500" />
    </div>

    <div v-else-if="metadata || canRevealPhoto" class="metadata-content p-4 space-y-6">
      <div class="space-y-1">
        <div v-if="metadata" class="metadata-summary-card md:hidden space-y-3 rounded-2xl bg-gray-50 dark:bg-gray-800 p-4">
            <div class="flex items-start gap-2">
                <p class="flex-1 text-base font-semibold text-gray-900 dark:text-white">{{ formatTime(captureTimestamp) }}</p>
                <button v-if="allowEdit" @click="openBasicEditDialog" class="text-primary-500 p-1" aria-label="编辑基本信息"><Pencil class="w-4 h-4" /></button>
            </div>
            <p class="text-sm text-gray-600 dark:text-gray-300 break-all">名称：{{ image?.filename || '无文件名' }}</p>
            <p class="metadata-file-path text-sm text-gray-600 dark:text-gray-300" data-testid="photo-metadata-file-path">路径：{{ metadata.file_path || image?.file_path || '无路径信息' }}</p>
            <div class="flex flex-wrap gap-2 border-t border-gray-200 dark:border-gray-700 pt-3">
                <span v-if="image?.width && image?.height" class="metadata-fact">{{ image.width }} × {{ image.height }}</span>
                <span class="metadata-fact">{{ formatSize(image?.size) }}</span>
                <span v-if="metadata.model" class="metadata-fact">{{ metadata.model }}</span>
            </div>
            <p v-if="metadata.shooting_params" class="text-sm text-gray-600 dark:text-gray-300">{{ formatShootingParams(metadata.shooting_params) }}</p>
            <button @click="showExifDialog = true" class="text-sm font-medium text-primary-500 bg-transparent p-0">查看完整 EXIF</button>
        </div>
        <!-- File Name & Info -->
        <div v-if="metadata" class="hidden md:block space-y-1">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <Info class="w-3.5 h-3.5" />
                    <span>基本信息</span>
                </div>
                <button v-if="allowEdit" @click="openBasicEditDialog" class="p-1 rounded-md text-gray-400 bg-transparent hover:text-primary-500 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="编辑">
                    <Pencil class="w-3.5 h-3.5" />
                </button>
            </div>
            <!-- 文件名过长时自动换行 -->
            <p class="text-sm text-gray-900 dark:text-gray-200 font-mono break-all font-bold">
                {{ image?.filename || '无文件名' }}
            </p>
             <div class="text-xs text-gray-500 flex gap-2">
                <span v-if="image?.width && image?.height">{{ image.width }} x {{ image.height }}</span>
                <span>{{ formatSize(image?.size) }}</span>
            </div>
            <!-- 文件路径过长时显示省略号，鼠标悬浮显示完整路径 -->
            <p class="text-xs text-gray-500 overflow-hidden whitespace-nowrap text-ellipsis break-all" :title="metadata.file_path">
                {{ metadata.file_path }}
            </p>
            <button @click="showExifDialog = true" class="text-xs text-primary-500 hover:text-primary-400 hover:underline pt-1 dark:bg-gray-800">
                查看文件 EXIF 信息
            </button>
        </div>
        <button
            v-if="canRevealPhoto"
            type="button"
            :disabled="revealingPhoto"
            class="inline-flex items-center gap-1.5 bg-transparent py-1 text-xs text-primary-500 dark:text-primary-400 hover:underline disabled:opacity-50"
            @click="revealPhoto"
        >
            <FolderOpen class="h-3.5 w-3.5" aria-hidden="true" />
            打开所在文件夹
        </button>
      </div>
      <template v-if="metadata">
        <!-- Date & Time -->
        <div class="hidden md:block space-y-1">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <CalendarDays class="w-3.5 h-3.5" />
                    <span>拍摄时间</span>
                </div>
                <button v-if="allowEdit" @click="openBasicEditDialog" class="p-1 rounded-md text-gray-400 bg-transparent hover:text-primary-500 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="编辑">
                    <Pencil class="w-3.5 h-3.5" />
                </button>
            </div>
            <p class="text-sm text-gray-900 dark:text-gray-200 font-mono">
                {{ formatTime(captureTimestamp) }}
            </p>
        </div>
        <!-- Camera Info -->
        <div class="hidden md:block space-y-1" v-if="metadata.make || metadata.model">
            <div class="flex items-center gap-2 text-gray-500 text-xs font-medium uppercase tracking-wider">
                <Camera class="w-3.5 h-3.5" />
                <span>{{ metadata.make}}</span>
            </div>
            <p class="text-sm text-gray-900 dark:text-gray-200 font-mono">
                {{ metadata.model || '无型号' }}
            </p>
            <p v-if="metadata.shooting_params" class="text-sm text-gray-900 dark:text-gray-200 font-mono">
                {{ formatShootingParams(metadata.shooting_params) }}
            </p>
        </div>
        <!-- Location -->
        <div class="metadata-section-card space-y-2 rounded-2xl bg-gray-50 dark:bg-gray-800 p-4 md:bg-transparent md:dark:bg-transparent md:p-0">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <MapPin class="w-3.5 h-3.5" />
                    <span>地理位置</span>
                </div>
                <button v-if="allowEdit" @click="openLocationEditDialog" class="p-1 rounded-md text-gray-400 bg-transparent hover:text-primary-500 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="编辑位置">
                    <Pencil class="w-3.5 h-3.5" />
                </button>
            </div>
            <p class="text-sm text-gray-900 dark:text-gray-200">
                {{
                    metadata.address || '无位置信息'
                }}
            </p>
            <div v-if="hasPhotoCoordinates" :class="{ 'min-h-44': previewMapError }" class="relative h-32 md:h-36 rounded-xl overflow-hidden bg-gray-100 dark:bg-gray-800">
                <div id="photo-metadata-map" class="w-full h-full"></div>
                <MapUnavailable v-if="previewMapError" :error="previewMapError" class="absolute inset-0" />
                <div v-if="previewMapLoading" class="absolute inset-0 flex items-center justify-center bg-gray-100/80 dark:bg-gray-800/80"><Loader2 class="w-5 h-5 animate-spin text-primary-500" /></div>
            </div>
            <p v-if="hasPhotoCoordinates" class="text-xs text-gray-500 dark:text-gray-400">{{ metadata.latitude?.toFixed(6) }}, {{ metadata.longitude?.toFixed(6) }}</p>
        </div>

        <!-- Tags -->
        <div class="metadata-section-card space-y-2">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <Tags class="w-3.5 h-3.5" />
                    <span>标签</span>
                </div>
                <button
                    v-if="allowEdit && !isEditing"
                    @click="startEdit"
                    class="p-1 rounded-md text-gray-400 bg-transparent hover:text-primary-500 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="编辑"
                >
                    <Pencil class="w-3.5 h-3.5" />
                </button>
            </div>

            <div v-if="isEditing" class="space-y-2">
                <div class="flex flex-wrap gap-2 mb-2">
                    <span v-for="(tag, idx) in editForm.tags" :key="idx" class="bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 px-2.5 py-1 rounded-full text-xs">
                        {{ tag.tag_name }}
                        <button @click="removeTag(idx, tag.id)" class="hover:text-red-500 dark:text-red-400 bg-transparent border-0 outline-none"><X class="w-3 h-3" /></button>
                    </span>
                </div>
                <input 
                    v-model="newTagInput"
                    @keydown.enter.prevent="addTag"
                    type="text"
                    class="w-full px-3 py-2 bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg text-sm focus:ring-2 focus:ring-primary-500 outline-none"
                    placeholder="添加标签 (回车)..."
                />
            </div>
            <div v-else class="flex flex-wrap gap-2">
                <span v-if="(!metadata.tags || metadata.tags.length === 0)" class="text-sm text-gray-400 italic">无标签</span>
                <a  target="_blank" :href="`/album/classification/${encodeURIComponent(tag.tag_name)}`"  v-for="tag in metadata.tags" :key="tag.id" class="bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 px-2.5 py-1 rounded-full text-xs">
                    {{ tag.tag_name }}
                </a>
            </div>
        </div>

        <!-- Faces -->
        <div class="metadata-section-card space-y-2">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <User class="w-3.5 h-3.5" />
                    <span>人脸</span>
                </div>
            </div>
            <div class="flex flex-wrap gap-2">
                <span v-if="(!metadata.faces_identities || metadata.faces_identities.length === 0)" class="text-sm text-gray-400 italic">无人脸信息</span>
                <a 
                    target="_blank" 
                    :href="`/album/people/${face.id}`" 
                    v-for="(face, idx) in metadata.faces_identities" 
                    :key="idx" 
                    class="text-gray-600 dark:text-gray-300 rounded-full text-xs flex flex-col items-center transition-colors"
                    @mouseenter="$emit('highlight-face', { face: face.cover_photo, name: face.identity_name })"
                    @mouseleave="$emit('highlight-face', null)"
                >
                    <PersonAvatar :person="face" />
                    <span class="font-medium">{{ face.identity_name || 'Unknown' }}</span>
                </a>
            </div>
        </div>

        <!-- Albums -->
        <div class="metadata-section-card space-y-2">
            <div class="flex items-center justify-between text-gray-500 text-xs font-medium uppercase tracking-wider">
                <div class="flex items-center gap-2">
                    <User class="w-3.5 h-3.5" />
                    <span>相册</span>
                </div>
            </div>
            <div class="flex flex-wrap gap-2">
                <span v-if="(!metadata.albums || metadata.albums.length === 0)" class="text-sm text-gray-400 italic">无相册信息</span>
                <a v-for="(album, idx) in metadata.albums" target="_blank" :key="idx" :href="`/album/${album.id}`" class="bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 px-2.5 py-1 rounded-full text-xs">
                    {{ album.name || 'Unknown' }}
                </a>
            </div>
        </div>

        <!-- Actions -->
        <div v-if="isEditing" class="flex items-center gap-2 pt-4 border-t border-gray-100 dark:border-gray-800">
            <button
                @click="saveEdit"
                class="flex-1 bg-primary-500 hover:bg-primary-600 text-white py-2 rounded-lg text-sm font-medium transition-colors flex items-center justify-center gap-2"
                :disabled="saving"
            >
                <Loader2 v-if="saving" class="w-4 h-4 animate-spin" />
                <span v-else>保存</span>
            </button>
            <button
                @click="cancelEdit"
                class="flex-1 bg-gray-100 hover:bg-gray-200 dark:bg-gray-800 dark:hover:bg-gray-700 text-gray-700 dark:text-gray-300 py-2 rounded-lg text-sm font-medium transition-colors"
                :disabled="saving"
            >
                取消
            </button>
        </div>

         <div v-if="allowDelete && !isEditing" class="pt-4 border-t border-gray-100 dark:border-gray-800">
            <button 
                 @click="handleDelete"
                 class="w-full flex items-center justify-center gap-2 text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 py-2 rounded-lg transition-colors text-sm dark:text-red-300 dark:bg-gray-800"
            >
                 <Trash2 class="w-4 h-4" />
                 <span>删除照片</span>
            </button>
         </div>

      </template>
    </div>
    <div v-if="!loading && !metadata">
         <span class="text-sm text-gray-400 italic">无元数据信息，请等待元数据处理完成之后再试</span>
         <RouterLink to="/settings#tasks"  class="text-sm text-primary-500 hover:underline">点击查看后台任务</RouterLink>
    </div>
  </div>
  </Transition>

  <!-- EXIF Dialog -->
  <el-dialog
    v-model="showExifDialog"
    title="EXIF 详细信息"
    width="500px"
    align-center
    append-to-body
  >
    <div v-if="parsedExif.length > 0" class="max-h-[60vh] overflow-y-auto border border-gray-100 dark:border-gray-800 rounded-lg">
        <table class="w-full text-sm text-left">
            <tbody class="divide-y divide-gray-100 dark:divide-gray-800">
                <tr v-for="(item, index) in parsedExif" :key="index" class="hover:bg-gray-50 dark:hover:bg-gray-800/50">
                    <td class="px-4 py-3 font-medium text-gray-500 bg-gray-50/50 dark:bg-gray-900/50 w-1/3">{{ item.label }}</td>
                    <td class="px-4 py-3 text-gray-900 dark:text-gray-200 font-mono break-all">{{ item.value }}</td>
                </tr>
            </tbody>
        </table>
    </div>
    <div v-else class="text-center text-gray-500 py-8">
        暂无 EXIF 信息
    </div>
  </el-dialog>

  <!-- Basic Edit Dialog -->
  <el-dialog
    v-model="showBasicEditDialog"
    title="编辑基本信息"
    width="400px"
    align-center
    append-to-body
  >
    <div class="space-y-4 py-2">
      <div class="space-y-2">
        <label class="text-sm font-medium text-gray-700 dark:text-gray-300">文件名</label>
        <el-input v-model="basicEditForm.filename" placeholder="请输入文件名" />
      </div>
      <div class="space-y-2">
        <label class="text-sm font-medium text-gray-700 dark:text-gray-300">拍摄时间</label>
        <UnifiedDatePicker
          v-model="basicEditForm.photoTime"
          type="datetime"
          placeholder="选择拍摄时间"
          format="YYYY-MM-DD HH:mm:ss"
          value-format="YYYY-MM-DD HH:mm:ss"
          class="!w-full"
        />
      </div>
      <div class="pt-2">
        <el-checkbox v-model="basicEditForm.modifyOriginalFile">
          同步修改原文件
        </el-checkbox>
        <p class="text-xs text-gray-500 mt-1 pl-6">勾选后将同步修改原文件的文件名和系统修改时间（EXIF 暂不支持修改）</p>
      </div>
    </div>
    <template #footer>
      <span class="dialog-footer">
        <el-button @click="showBasicEditDialog = false" :disabled="savingBasic">取消</el-button>
        <el-button type="primary" @click="saveBasicEdit" :loading="savingBasic">
          保存
        </el-button>
      </span>
    </template>
  </el-dialog>

  <!-- Location Edit Dialog -->
  <el-dialog
    v-model="showLocationEditDialog"
    title="编辑位置"
    width="720px"
    class="photo-location-edit-dialog"
    destroy-on-close
    align-center
    append-to-body
    @opened="initLocationMap"
    @closed="destroyLocationMap"
  >
    <div class="photo-location-edit-content flex gap-4">
      <div class="photo-location-edit-map flex-1 h-[360px] rounded-lg overflow-hidden border border-gray-200 dark:border-gray-700 bg-gray-100 relative">
        <div id="location-edit-map" class="w-full h-full"></div>
        <div v-if="locationMapLoading" class="absolute inset-0 flex items-center justify-center bg-gray-100/80 dark:bg-gray-800/80">
          <Loader2 class="w-6 h-6 animate-spin text-primary-500" />
        </div>
        <div v-if="locationMapError" class="absolute inset-0 flex items-center justify-center bg-gray-100 dark:bg-gray-800">
          <MapUnavailable :error="locationMapError" retryable @retry="initLocationMap" />
        </div>
      </div>
      <div class="photo-location-edit-controls w-52 flex flex-col gap-3">
        <el-autocomplete
          v-model="locationSearchQuery"
          :fetch-suggestions="handleLocationSearch"
          placeholder="搜索地点"
          @select="handleLocationSelect"
          class="w-full"
          :trigger-on-focus="false"
        >
          <template #default="{ item }">
            <div class="flex flex-col leading-tight py-1">
              <span class="font-medium text-sm">{{ item.value }}</span>
              <span class="text-xs text-gray-500">{{ item.address }}</span>
            </div>
          </template>
        </el-autocomplete>
        <div class="text-xs text-gray-500 space-y-1">
          <p>经度: {{ locationMapHasMarker ? currentMapLng.toFixed(6) : '--' }}</p>
          <p>纬度: {{ locationMapHasMarker ? currentMapLat.toFixed(6) : '--' }}</p>
        </div>
        <el-input v-model="locationForm.address" placeholder="详细地址" size="small" />
        <el-checkbox v-model="locationWriteToFile" class="location-write-file">
          <span class="text-xs">写入原文件</span>
        </el-checkbox>
        <p v-if="locationWriteToFile" class="text-xs text-amber-600 dark:text-amber-400 -mt-2">
          会把新位置写入原文件（EXIF / QuickTime 元数据），下载到其他设备后位置仍会保留
        </p>
        <p class="text-xs" :class="locationLookupFailed ? 'text-red-500 dark:text-red-400' : 'text-gray-400 dark:text-gray-500'">
          {{ resolvingLocation ? '正在解析位置...' : locationLookupFailed ? '位置解析失败，请重新选择地图位置' : '拖拽地图标记可更新经纬度' }}
        </p>
      </div>
    </div>
    <template #footer>
      <span class="dialog-footer">
        <el-button @click="showLocationEditDialog = false" :disabled="savingLocation">取消</el-button>
        <el-button type="primary" @click="saveLocationEdit" :loading="savingLocation" :disabled="!locationMapReady || !locationMapHasMarker || resolvingLocation || locationLookupFailed">
          保存
        </el-button>
      </span>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import MapUnavailable from '@/components/MapUnavailable.vue'
import UnifiedDatePicker from '@/components/ui/UnifiedDatePicker.vue'
import { ref, reactive, computed, watch, nextTick } from 'vue'
import {
    X, CalendarDays, MapPin, Tags, PanelRightClose, PanelRightOpen,
    Loader2, Trash2, Info, User, Camera, Pencil, FolderOpen
} from 'lucide-vue-next'
import { format } from 'date-fns'
import { albumService } from '@/api/album'
import { revealDesktopPhoto } from '@/api/desktopDataDirectory'
import { isTauriApp } from '@/config/server'
import PersonAvatar from '@/components/PersonAvatar.vue'
import type { PhotoMetadata, AlbumImage, CoverPhotoInfo, Tag } from '@/types/album'
import { ElMessage } from 'element-plus'
import { usePhotoStore } from '@/stores/photoStore'
import { useLocationMap, type LocationDetail } from '@/composables/useLocationMap'

interface Props {
  visible: boolean
  image: AlbumImage | null
  metadata: PhotoMetadata | null
  loading: boolean
  allowEdit?: boolean
  allowDelete?: boolean
  forceOpenLocationEdit?: boolean
  mobileProgress?: number
  mobileDragging?: boolean
  mobileSettling?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  mobileProgress: 1,
  mobileDragging: false,
  mobileSettling: false,
})
const emit = defineEmits([
  'close',
  'delete',
  'update',
  'highlight-face',
  'mobile-drag-start',
  'mobile-drag-move',
  'mobile-drag-end',
])
const mobilePanelStyle = computed(() => ({
    '--mobile-details-translate': `${((1 - props.mobileProgress) * 100).toFixed(3)}%`,
}))
const canRevealPhoto = computed(() => isTauriApp() && !!props.image)
const revealingPhoto = ref(false)

const revealPhoto = async () => {
    const photo = props.image
    if (!photo || !canRevealPhoto.value || revealingPhoto.value) return
    revealingPhoto.value = true
    try {
        const metadataPath = props.metadata?.photo_id === photo.id ? props.metadata.file_path : undefined
        const path = metadataPath || photo.file_path || (await albumService.getMetadata(photo.id)).file_path
        if (!path) throw new Error('无法获取照片原文件路径')
        await revealDesktopPhoto(path)
    } catch (error) {
        ElMessage.error(error instanceof Error ? error.message : String(error))
    } finally {
        revealingPhoto.value = false
    }
}

const hasPhotoCoordinates = computed(() => props.metadata?.latitude != null && props.metadata?.longitude != null
    && Number.isFinite(props.metadata.latitude) && Number.isFinite(props.metadata.longitude)
    && Math.abs(props.metadata.latitude) <= 90 && Math.abs(props.metadata.longitude) <= 180)
const previewMapLoading = ref(false)
const { initMap: initPreviewMap, destroy: destroyPreviewMap, mapError: previewMapError } = useLocationMap()
let previewGeneration = 0
watch(() => [props.visible, props.loading, props.image?.id, props.metadata?.latitude, props.metadata?.longitude] as const, async () => {
    const generation = ++previewGeneration
    if (!props.visible || props.loading || !hasPhotoCoordinates.value) return
    destroyPreviewMap()
    previewMapLoading.value = true
    await nextTick()
    if (generation !== previewGeneration) return
    await initPreviewMap({
        containerId: 'photo-metadata-map',
        initialLat: props.metadata!.latitude,
        initialLng: props.metadata!.longitude,
        initialZoom: 15
    })
    if (generation === previewGeneration) previewMapLoading.value = false
}, { immediate: true })

let sheetTouchY = 0
let sheetTouchCanClose = false
let sheetTouchDragging = false
const startSheetTouch = (event: TouchEvent) => {
    sheetTouchY = event.touches[0]?.clientY || 0
    const target = event.target as HTMLElement
    sheetTouchCanClose = window.matchMedia('(max-width: 767px)').matches
        && (event.currentTarget as HTMLElement).scrollTop <= 0
        && !target.closest('#photo-metadata-map, button, a, input, textarea')
    sheetTouchDragging = false
}
const moveSheetTouch = (event: TouchEvent) => {
    if (!sheetTouchCanClose || event.touches.length !== 1) return
    const clientY = event.touches[0]?.clientY || sheetTouchY
    if (clientY - sheetTouchY <= 6) return
    if (event.cancelable) event.preventDefault()
    if (!sheetTouchDragging) {
        sheetTouchDragging = true
        emit('mobile-drag-start', sheetTouchY)
    }
    emit('mobile-drag-move', clientY)
}
const endSheetTouch = (event: TouchEvent) => {
    if (sheetTouchDragging) emit('mobile-drag-end')
    else if (sheetTouchCanClose && (event.changedTouches[0]?.clientY || sheetTouchY) - sheetTouchY > 70) emit('close')
    sheetTouchCanClose = false
    sheetTouchDragging = false
}
const cancelSheetTouch = () => {
    if (sheetTouchDragging) emit('mobile-drag-end')
    sheetTouchCanClose = false
    sheetTouchDragging = false
}

// Location edit state
const showLocationEditDialog = ref(false)
const savingLocation = ref(false)
const locationMapLoading = ref(false)
const locationSearchQuery = ref('')
const locationWriteToFile = ref(true)

const locationForm = reactive({
  latitude: 0 as number,
  longitude: 0 as number,
  address: '',
  province: '',
  city: '',
  district: '',
  country: ''
})

const {
  currentLat: currentMapLat,
  currentLng: currentMapLng,
  resolvingLocation,
  locationLookupFailed,
  mapReady: locationMapReady,
  hasMarker: locationMapHasMarker,
  mapError: locationMapError,
  initMap: initLocationMapComposable,
  setMarker: setLocationMarker,
  enableMarkerDrag,
  searchLocation: searchLocationOnMap,
  searchAndSelect,
  destroy: destroyLocationMapComposable
} = useLocationMap({
  onPositionChange: (lat: number, lng: number, detail?: LocationDetail) => {
    locationForm.latitude = lat
    locationForm.longitude = lng
    if (detail) {
      locationForm.address = detail.address
      locationForm.province = detail.province
      locationForm.city = detail.city
      locationForm.district = detail.district
      locationForm.country = detail.country
    } else {
      locationForm.address = ''
      locationForm.province = ''
      locationForm.city = ''
      locationForm.district = ''
      locationForm.country = ''
    }
  }
})

watch(() => props.forceOpenLocationEdit, (val) => {
  if (val && props.visible && props.allowEdit) {
    nextTick(() => openLocationEditDialog())
  }
}, { immediate: true })

// State
const showExifDialog = ref(false)
const showBasicEditDialog = ref(false)
const savingBasic = ref(false)
const saving = ref(false)
const isEditing = ref(false)
const newTagInput = ref('')

const basicEditForm = reactive({
    filename: '',
    photoTime: '',
    modifyOriginalFile: true
})

const editForm = reactive({
    location: '',
    tags: [] as Tag[]
})

// Computed
const parsedExif = computed(() => {
    if (!props.metadata?.exif_info) return []
    const info = props.metadata.exif_info
    
    // Attempt to parse as JSON first
    try {
        if (info.trim().startsWith('{')) {
             const obj = JSON.parse(info)
             return Object.entries(obj).map(([k, v]) => ({ label: k, value: String(v) }))
        }
    } catch (e) {
        // Ignore JSON error
    }

    // Fallback to line-based parsing
    return info.split('\n')
        .map(line => {
            const idx = line.indexOf(':')
            if (idx === -1) return null
            return {
                label: line.slice(0, idx).trim(),
                value: line.slice(idx + 1).trim()
            }
        })
        .filter((item): item is { label: string, value: string } => item !== null && item.label !== '' && item.value !== '')
})

const captureTimestamp = computed(() => {
  if (props.image?.photoTime !== undefined) return props.image.photoTime ? new Date(props.image.photoTime).getTime() : NaN
  if (props.image?.hasPhotoTime === true) return metadata.value?.photo_time ? new Date(metadata.value.photo_time).getTime() : NaN
  return props.image?.timestamp
})

// Methods
const formatTime = (ts?: number) => {
    if (ts === undefined || !Number.isFinite(ts)) return '--'
    return format(new Date(ts), 'yyyy-MM-dd HH:mm:ss')
}

const formatShootingParams = (params: any) => {
    if (!params) return ''
    const parts = []
    if (params.f_number) parts.push(`f/${params.f_number}`)
    // 小于 1 的曝光时间改成 1/xxx, 保留整数部分
    if (params.exposure_time) parts.push(params.exposure_time.startsWith('0.') ? `1/${Math.round(1 / parseFloat(params.exposure_time))}s` : `${params.exposure_time}s`)
    if (params.iso) parts.push(`ISO ${params.iso}`)
    if (params.focal_length) parts.push(`${params.focal_length}mm (35mm equivalent: ${params.focal_length_35mm}mm)`)
    return parts.join('  ')
}

const formatSize = (bytes?: number) => {
    if (bytes === undefined) return '--'
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
}

const openBasicEditDialog = () => {
    if (!props.image) return
    basicEditForm.filename = props.image.filename || ''
    if (captureTimestamp.value !== undefined && Number.isFinite(captureTimestamp.value)) {
        basicEditForm.photoTime = format(new Date(captureTimestamp.value), 'yyyy-MM-dd HH:mm:ss')
    } else {
        basicEditForm.photoTime = ''
    }
    basicEditForm.modifyOriginalFile = true
    showBasicEditDialog.value = true
}

const saveBasicEdit = async () => {
    if (!props.image) return
    savingBasic.value = true
    try {
        const updates = {
            filename: basicEditForm.filename,
            photo_time: basicEditForm.photoTime ? basicEditForm.photoTime : undefined,
            modify_original_file: basicEditForm.modifyOriginalFile
        }
        
        const updated = await albumService.updatePhoto(props.image.id, updates)
        
        const photoStore = usePhotoStore()
        const imageRef = photoStore.images.find(img => img.id === props.image!.id)
        if (imageRef) {
            imageRef.filename = updated.filename
            if (updated.photo_time) {
                // 后端返回的可能是 "YYYY-MM-DDTHH:mm:ss"，需要正确解析为本地时间戳
                imageRef.timestamp = new Date(updated.photo_time).getTime()
                imageRef.photoTime = updated.photo_time
                imageRef.hasPhotoTime = true
            }
        }
        
        // Emit update to keep PhotoLightbox in sync if it needs
        emit('update', { 
            id: props.image.id, 
            filename: updated.filename, 
            photo_time: updated.photo_time 
        })
        
        ElMessage.success('基本信息保存成功')
        showBasicEditDialog.value = false
    } catch (error) {
        console.error("Failed to update photo basic info", error)
        ElMessage.error('保存失败')
    } finally {
        savingBasic.value = false
    }
}

const startEdit = () => {
    if (!props.metadata) return
    editForm.location = typeof props.metadata.location === 'string' ? props.metadata.location : (props.metadata.location?.formatted_address || '')
    editForm.tags = Array.isArray(props.metadata.tags) ? [...props.metadata.tags] : []
    isEditing.value = true
}

const cancelEdit = () => {
    isEditing.value = false
    newTagInput.value = ''
}

const addTag = async () => {
    const tag = newTagInput.value.trim()
    if (!tag || !props.image) return
    
    // Check if tag already exists in current edit form
    if (editForm.tags.some(t => t.tag_name === tag)) {
        ElMessage.warning('标签已存在')
        return
    }

    try {
        const newTag = await albumService.addPhotoTag(props.image.id, tag, 1.0)
        
        // Update local state
        if (!editForm.tags.find(t => t.id === newTag.id)) {
            editForm.tags.push(newTag)
        }
        
        // Emit update to parent to keep sync (optional, but good for consistency)
        // Since we are editing, we don't necessarily update parent metadata until save, 
        // BUT for tags, the API is called immediately. So we SHOULD update parent.
        // We construct a new metadata object with updated tags.
        if (props.metadata) {
             const updatedTags = props.metadata.tags ? [...props.metadata.tags] : []
             if (!updatedTags.find(t => t.id === newTag.id)) {
                 updatedTags.push(newTag)
             }
             emit('update', { id: props.image.id, tags: updatedTags })
        }
        
        newTagInput.value = ''
        ElMessage.success('标签添加成功')
    } catch (error) {
        console.error("Failed to add tag", error)
        ElMessage.error('添加标签失败')
    }
}

const removeTag = async (index: number, tagId: string) => {
    if (!props.image) return
    try {
        await albumService.deletePhotoTag(props.image.id, tagId)
        
        editForm.tags = editForm.tags.filter(t => t.id !== tagId)
        
        if (props.metadata && props.metadata.tags) {
             const updatedTags = props.metadata.tags.filter(t => t.id !== tagId)
             emit('update', { id: props.image.id, tags: updatedTags })
        }
        ElMessage.success('标签删除成功')
    } catch (error) {
        console.error("Failed to delete tag", error)
        ElMessage.error('删除标签失败')
    }
}

const saveEdit = async () => {
    if (!props.image || !props.metadata) return
    saving.value = true
    try {
        const updates: Partial<PhotoMetadata> = {
            location: editForm.location,
            // Tags are handled separately via immediate API calls
        }
        const updated = await albumService.updateMetadata(props.image.id, updates)
        
        // Construct the full metadata object to pass back
        // We use the updated metadata from server (which has location) and our local tags
        const newMetadata = { ...updated, tags: editForm.tags } 
        
        isEditing.value = false
        // Emit update with the new metadata
        emit('update', { id: props.image.id, ...newMetadata })
    } catch (error) {
        console.error("Failed to update metadata", error)
    } finally {
        saving.value = false
    }
}

const handleDelete = () => {
    if (props.image && props.allowDelete) emit('delete', props.image.id)
}

// Location edit methods
const openLocationEditDialog = () => {
    if (!props.metadata) return
    locationForm.latitude = props.metadata.latitude ?? 0
    locationForm.longitude = props.metadata.longitude ?? 0
    locationForm.address = props.metadata.address || ''
    locationForm.province = props.metadata.province || ''
    locationForm.city = props.metadata.city || ''
    locationForm.district = props.metadata.district || ''
    locationForm.country = props.metadata.country || ''
    locationSearchQuery.value = ''
    locationWriteToFile.value = true
    showLocationEditDialog.value = true
}

const initLocationMap = async () => {
    locationMapLoading.value = true
    await initLocationMapComposable({
        containerId: 'location-edit-map',
        initialLat: hasPhotoCoordinates.value ? locationForm.latitude : undefined,
        initialLng: hasPhotoCoordinates.value ? locationForm.longitude : undefined,
        enableDrag: true
    })
    locationMapLoading.value = false
}

const destroyLocationMap = () => {
    destroyLocationMapComposable()
}

const handleLocationSearch = (query: string, cb: (results: any[]) => void) => {
    searchLocationOnMap(query, cb)
}

const handleLocationSelect = (item: any) => {
    searchAndSelect(item.value)
}

const saveLocationEdit = async () => {
    if (!props.image || !locationMapHasMarker.value || resolvingLocation.value || locationLookupFailed.value) return
    savingLocation.value = true
    try {
        const updates: Partial<PhotoMetadata> & { write_to_file?: boolean } = {
            latitude: currentMapLat.value,
            longitude: currentMapLng.value,
            address: locationForm.address,
            province: locationForm.province,
            city: locationForm.city,
            district: locationForm.district,
            country: locationForm.country,
            write_to_file: locationWriteToFile.value,
        }
        const { data: updated, msg } = await albumService.updateMetadataWithResult(props.image.id, updates)
        emit('update', { id: props.image.id, ...updated })
        // The backend reports written / skipped / failed through `msg`. Never
        // claim the file was written just because the switch was checked: an
        // unsupported format or a failed write only updates the database.
        if (msg && msg !== 'success') {
            if (msg.includes('失败') || msg.includes('不支持') || msg.includes('缺失')) {
                ElMessage.warning(msg)
            } else {
                ElMessage.success(msg)
            }
        } else {
            ElMessage.success('位置更新成功')
        }
        showLocationEditDialog.value = false
    } catch (error) {
        console.error('Failed to update location', error)
        ElMessage.error('位置更新失败')
    } finally {
        savingLocation.value = false
    }
}
</script>

<style>
.photo-metadata-panel { background: var(--ts-glass-panel); border-color: var(--ts-color-border); }
.metadata-sheet-header { background: var(--ts-glass-panel); }

@media (max-width: 767px) {
  .photo-metadata-panel {
    position: fixed;
    inset: 42dvh 0 0;
    width: 100%;
    height: 58dvh;
    border-left: 0;
    border-radius: 24px 24px 0 0;
    padding-bottom: var(--ts-safe-area-bottom);
    overscroll-behavior: contain;
    transform: translate3d(0, var(--mobile-details-translate, 0%), 0);
    box-shadow: 0 -12px 36px rgb(0 0 0 / 18%);
    will-change: transform;
  }

  .photo-metadata-panel.is-mobile-settling {
    transition: transform 380ms cubic-bezier(0.16, 1, 0.3, 1);
  }

  .metadata-sheet-header {
    min-height: 56px;
    padding: 12px 16px 8px;
    padding-top: 16px;
    font-size: 14px;
  }

  .metadata-content { padding: 12px; }
  .metadata-content > :not([hidden]) ~ :not([hidden]) { margin-top: 12px; }
  .metadata-content .text-base { font-size: 14px; line-height: 20px; }
  .metadata-content .text-sm { font-size: 13px; line-height: 18px; }
  .metadata-summary-card { padding: 12px; }
  .metadata-summary-card > :not([hidden]) ~ :not([hidden]) { margin-top: 6px; }
  .metadata-summary-card > .flex.flex-wrap { gap: 6px; padding-top: 8px; }
  .metadata-file-path {
    overflow-wrap: anywhere;
    user-select: text;
  }

  .metadata-drag-handle {
    transition: width 160ms ease, opacity 160ms ease;
  }

  .photo-metadata-panel.is-mobile-dragging .metadata-drag-handle {
    width: 52px;
    opacity: 0.8;
  }

  .metadata-summary-card,
  .metadata-section-card {
    border: 1px solid rgb(226 232 240 / 70%);
    background: rgb(248 250 252 / 88%);
  }

  .dark .metadata-summary-card,
  .dark .metadata-section-card {
    border-color: rgb(51 65 85 / 70%);
    background: rgb(30 41 59 / 72%);
  }

  .metadata-section-card {
    border-radius: 16px;
    padding: 12px;
  }
  .metadata-section-card > :not([hidden]) ~ :not([hidden]) { margin-top: 6px; }

  .metadata-fact {
    border-radius: 999px;
    background: rgb(226 232 240 / 75%);
    padding: 2px 7px;
    font-size: 12px;
    line-height: 16px;
    color: rgb(71 85 105);
  }

  .dark .metadata-fact {
    background: rgb(51 65 85 / 80%);
    color: rgb(203 213 225);
  }

  .photo-location-edit-dialog.el-dialog {
    width: 100vw !important;
    height: 100dvh;
    margin: 0 !important;
    border-radius: 0;
    display: flex;
    flex-direction: column;
  }
  .photo-location-edit-dialog .el-dialog__header { flex: none; }
  .photo-location-edit-dialog .el-dialog__body { flex: 1; min-height: 0; padding: 8px 12px; }
  .photo-location-edit-dialog .el-dialog__footer { flex: none; padding-bottom: max(12px, var(--ts-safe-area-bottom)); }
  .photo-location-edit-content { height: 100%; flex-direction: column; gap: 8px; }
  .photo-location-edit-map { flex: 1; min-height: 0; }
  .photo-location-edit-controls { width: 100%; flex: none; gap: 6px; }
}
@media (prefers-reduced-motion: reduce) {
  .metadata-sheet-enter-active.photo-metadata-panel,
  .metadata-sheet-leave-active.photo-metadata-panel,
  .photo-metadata-panel.is-mobile-settling { transition-duration: 0ms; }
}
</style>
