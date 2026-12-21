<template>
  <div class="mx-auto w-full max-w-screen-2xl ts-browse-page people-list px-[var(--ts-page-gutter)] pb-8">
    <header
      class="journal-index-header people-toolbar mb-4 md:mb-6 flex items-center justify-between gap-3"
      :class="{ 'is-selection-mode': isMergeMode }"
    >
      <div class="people-toolbar-leading flex min-w-0 items-baseline gap-2.5">
        <div class="people-title-group flex min-w-0 items-baseline gap-2.5">
          <h1 class="journal-page-title whitespace-nowrap">
            {{ isMergeMode ? `已选择 ${selectedIds.length} 项` : '人物' }}
          </h1>
          <span
            v-if="!isMergeMode && peopleHeaderCountText"
            class="people-title-count hidden sm:inline-block"
          >
            {{ peopleHeaderCountText }}
          </span>
        </div>
      </div>

      <div class="people-toolbar-controls ml-auto flex shrink-0 items-center gap-2">
        <!-- 个人 / 合影 分段式液态玻璃切换器 -->
        <div
          v-show="!isMergeMode"
          v-glass-refraction
          class="people-view-toggle ts-liquid-glass"
          role="tablist"
          aria-label="人物视图切换"
          data-testid="people-view-toggle"
        >
          <span
            class="people-view-pill"
            :style="{ transform: `translate3d(${viewLensIndex * 100}%, 0, 0)` }"
            aria-hidden="true"
          />
          <button
            v-for="opt in viewOptions"
            :key="opt.value"
            type="button"
            role="tab"
            :aria-selected="viewMode === opt.value"
            class="people-view-tab"
            :class="{ 'is-active': viewMode === opt.value }"
            @click="switchView(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>

        <div
          v-if="viewMode === 'solo'"
          v-glass-refraction="!isMergeMode"
          class="people-actions flex shrink-0 items-center justify-end"
          :class="isMergeMode ? 'is-merging' : 'ts-liquid-glass ts-glass-toolbar'"
        >
          <el-popover
            v-if="!isMergeMode"
            placement="bottom-end"
            :width="200"
            trigger="click"
          >
            <template #reference>
              <button
                type="button"
                aria-label="筛选人物"
                class="people-filter-btn ts-glass-button"
                :class="{ 'is-filter-active': hasCustomFilter }"
              >
                <FilterIcon class="w-5 h-5" />
              </button>
            </template>

            <div class="flex flex-col gap-2">
              <div class="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1 px-1">筛选显示</div>
              <el-checkbox-group v-model="filterOptions" @change="handleFilterChange" class="flex flex-col gap-2">
                <el-checkbox label="named">已添加姓名</el-checkbox>
                <el-checkbox label="unnamed">未添加姓名</el-checkbox>
                <el-checkbox label="hidden">隐藏人物</el-checkbox>
              </el-checkbox-group>
            </div>
          </el-popover>

          <div
            v-if="isMergeMode"
            class="people-bulk-actions border-gray-200/80 bg-white/85 dark:border-gray-700/80 dark:bg-gray-800/85"
          >
            <button
              type="button"
              @click="confirmMerge"
              :disabled="selectedIds.length < 2"
              class="people-bulk-btn bg-transparent text-primary-600 dark:text-primary-400 hover:bg-gray-100 dark:hover:bg-gray-700 md:bg-primary-600 md:text-white md:dark:text-white md:hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <MergeIcon class="w-4 h-4" />
              <span>合并<span class="hidden md:inline"> ({{ selectedIds.length }})</span></span>
            </button>

            <button
              type="button"
              @click="handleBulkHide"
              :disabled="selectedIds.length === 0"
              class="people-bulk-btn bg-transparent text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 md:bg-gray-100/90 md:dark:bg-gray-800 md:hover:bg-gray-200/80 md:dark:hover:bg-gray-700 disabled:opacity-50 border border-transparent md:border-gray-200/80 md:dark:border-gray-700"
            >
              <EyeOffIcon class="w-4 h-4" />
              <span>隐藏</span>
            </button>

            <button
              type="button"
              @click="handleBulkShow"
              :disabled="selectedIds.length === 0"
              class="people-bulk-btn bg-transparent text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 md:bg-gray-100/90 md:dark:bg-gray-800 md:hover:bg-gray-200/80 md:dark:hover:bg-gray-700 disabled:opacity-50 border border-transparent md:border-gray-200/80 md:dark:border-gray-700"
            >
              <EyeIcon class="w-4 h-4" />
              <span>显示</span>
            </button>

            <button
              type="button"
              @click="handleBulkDelete"
              :disabled="selectedIds.length === 0"
              class="people-bulk-btn bg-transparent text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/30 md:bg-red-50 md:dark:bg-red-900/20 md:hover:bg-red-100 md:dark:hover:bg-red-900/40 disabled:opacity-50 border border-transparent md:border-red-200 md:dark:border-red-800/30"
            >
              <TrashIcon class="w-4 h-4" />
              <span>删除</span>
            </button>
          </div>

          <button
            type="button"
            @click="toggleMergeMode"
            :aria-label="isMergeMode ? '完成批量操作' : '批量操作人物'"
            :class="[
              'people-mode-btn ts-glass-button text-sm font-medium',
              isMergeMode
                ? 'is-active-merge text-primary-600 dark:text-primary-400'
                : ''
            ]"
          >
            <EditIcon class="w-5 h-5" />
            <span>{{ isMergeMode ? '完成' : '编辑人物' }}</span>
          </button>
        </div>

        <div
          v-else-if="viewMode === 'group'"
          v-glass-refraction
          class="people-actions flex shrink-0 items-center justify-end ts-liquid-glass ts-glass-toolbar"
        >
          <div class="relative flex items-center">
            <button
              type="button"
              aria-label="筛选合影人物"
              :aria-expanded="groupFilterOpen"
              data-testid="group-filter-btn"
              class="people-filter-btn ts-glass-button"
              :class="{ 'is-filter-active': hasGroupFilter }"
              @click="groupFilterOpen = !groupFilterOpen"
            >
              <FilterIcon class="w-5 h-5" />
            </button>

            <AdaptiveMenu v-model="groupFilterOpen" title="筛选合影人物">
              <div class="group-filter-panel">
                <div class="flex items-center justify-between gap-2 px-1 pb-2 border-b border-[var(--ts-color-divider)]">
                  <span class="text-xs font-medium text-gray-500 dark:text-gray-400">
                    {{ hasGroupFilter ? `已选包含 ${groupIncludeIds.length} · 排除 ${groupExcludeIds.length}` : '勾选包含或排除的人物' }}
                  </span>
                  <button
                    v-if="hasGroupFilter"
                    type="button"
                    class="text-xs font-semibold text-primary-600 hover:text-primary-700 dark:text-primary-400 dark:hover:text-primary-300"
                    @click="clearGroupFilter"
                  >
                    清空
                  </button>
                </div>

                <div v-if="groupPeopleOptions.length > 6" class="pt-2">
                  <input
                    v-model="groupPersonQuery"
                    type="search"
                    aria-label="搜索合影人物"
                    placeholder="搜索人物姓名…"
                    class="ts-input w-full !min-h-9 !py-1.5 !text-xs"
                  />
                </div>

                <div
                  v-if="groupPeopleOptions.length === 0"
                  class="py-6 text-center text-xs text-gray-500 dark:text-gray-400"
                >
                  暂无可筛选的合影人物
                </div>
                <div
                  v-else-if="visibleGroupPeopleOptions.length === 0"
                  class="py-6 text-center text-xs text-gray-500 dark:text-gray-400"
                >
                  未找到匹配的人物
                </div>
                <div v-else class="group-filter-list mt-1.5 max-h-72 overflow-y-auto overflow-x-hidden space-y-1 pr-0.5">
                  <div
                    v-for="person in visibleGroupPeopleOptions"
                    :key="person.id"
                    class="group-filter-row flex min-w-0 items-center justify-between gap-2.5 rounded-xl px-2 py-1.5"
                  >
                    <div class="flex min-w-0 flex-1 items-center gap-2.5">
                      <PersonAvatar :person="person.avatarPerson" class="!w-9 !h-9 shrink-0 !border" />
                      <div class="min-w-0 flex-1">
                        <p class="truncate text-sm font-medium text-gray-800 dark:text-gray-100">
                          {{ person.name }}
                        </p>
                        <p class="truncate text-[11px] text-gray-500 dark:text-gray-400">
                          {{ person.groupCount }} 组合影
                        </p>
                      </div>
                    </div>
                    <div class="flex shrink-0 items-center gap-1" role="group" :aria-label="`${person.name}筛选方式`">
                      <button
                        type="button"
                        class="group-filter-pill"
                        :class="{ 'is-include': groupIncludeIds.includes(person.id) }"
                        :aria-pressed="groupIncludeIds.includes(person.id)"
                        :aria-label="`包含 ${person.name}`"
                        @click="toggleGroupInclude(person.id)"
                      >
                        包含
                      </button>
                      <button
                        type="button"
                        class="group-filter-pill"
                        :class="{ 'is-exclude': groupExcludeIds.includes(person.id) }"
                        :aria-pressed="groupExcludeIds.includes(person.id)"
                        :aria-label="`排除 ${person.name}`"
                        @click="toggleGroupExclude(person.id)"
                      >
                        排除
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </AdaptiveMenu>
          </div>
        </div>
      </div>
    </header>

    <!-- 个人：头像网格 -->
    <template v-if="viewMode === 'solo'">
      <div v-if="!soloLoaded && soloLoading" class="ts-album-grid">
        <div v-for="i in 15" :key="i" class="flex flex-col items-center">
          <div class="w-full aspect-square bg-gray-200 dark:bg-gray-800 rounded-full animate-pulse"></div>
          <div class="mt-3 w-16 h-3 bg-gray-200 dark:bg-gray-800 rounded animate-pulse"></div>
        </div>
      </div>

    <div v-else-if="identities.length === 0" class="flex flex-col items-center justify-center h-[60vh] text-gray-500 dark:text-gray-400">
      <div class="p-6 rounded-full bg-gray-100 dark:bg-gray-900 mb-4">
        <UserIcon class="w-12 h-12 opacity-20" />
      </div>
      <p class="text-lg font-medium">暂无识别到的人物</p>
      <p class="text-sm opacity-60">上传包含人脸的照片后会自动显示在此处</p>
    </div>

    <div v-else class="ts-album-grid" data-testid="people-album-grid">
      <div
        v-for="person in identities"
        :key="person.id"
        class="group flex flex-col items-center cursor-pointer transition-transform active:scale-95"
        :class="{ 'opacity-60': person.is_hidden }"
        @click="handleCardClick(person)"
      >
        <div
          class="relative w-full aspect-square rounded-full overflow-hidden border-2 transition-all duration-300 bg-gray-100 dark:bg-gray-800"
          :class="[
            selectedIds.includes(person.id)
              ? 'border-primary-500 ring-4 ring-primary-500/20'
              : (person.is_hidden ? 'border-dashed border-gray-400' : 'border-transparent group-hover:border-gray-300 dark:group-hover:border-gray-600')
          ]"
        >
          <PersonAvatar :person="person" class="w-full h-full" />

          <div v-if="person.is_hidden && !isMergeMode" class="absolute inset-0 flex items-center justify-center bg-black/10">
             <EyeOffIcon class="w-8 h-8 text-white drop-shadow-md opacity-80" />
          </div>

          <div v-if="isMergeMode" class="absolute inset-0 bg-primary-500/10 flex items-center justify-center transition-opacity">
            <div
              class="w-7 h-7 rounded-full border-2 flex items-center justify-center shadow-lg"
              :class="selectedIds.includes(person.id) ? 'bg-primary-600 border-primary-600' : 'bg-white/80 border-white'"
            >
              <CheckIcon v-if="selectedIds.includes(person.id)" class="w-4 h-4 text-white" />
            </div>
          </div>
        </div>

        <div class="mt-3 text-center w-full px-1">
          <div class="flex items-center justify-center gap-1 group/name">
            <span class="text-sm font-semibold text-gray-900 dark:text-gray-100 truncate">
              {{ person.identity_name }}
            </span>

            <button
              v-if="!isMergeMode"
              type="button"
              class="p-1 rounded-full hover:bg-gray-200 dark:hover:bg-gray-800 transition-colors"
              :aria-label="`${person.identity_name}的更多操作`"
              :aria-expanded="menuVisible && activePerson?.id === person.id"
              @click.stop="openMenu($event, person)"
            >
              <MoreVerticalIcon class="w-3.5 h-3.5 text-gray-400 group-hover/name:text-gray-600 dark:text-gray-400" />
            </button>
          </div>
          <p class="text-[11px] text-gray-500 dark:text-gray-400 mt-0.5">
            {{ person.face_count }} 个项目
          </p>
        </div>
      </div>
    </div>

    <div
      v-if="soloLoaded && hasMore && identities.length"
      ref="loadMoreSentinel"
      class="flex items-center justify-center py-6 text-sm text-gray-400 dark:text-gray-500"
      data-testid="people-load-more"
    >
      {{ loadingMore ? '加载中…' : '' }}
    </div>
    </template>

    <!-- 合影：组合相册卡片（移动端单列，封面 3:4） -->
    <template v-else>
      <div
        v-if="hasGroupFilter && groupAlbums.length > 0"
        class="mb-4 flex flex-wrap items-center gap-2"
        data-testid="group-active-filters"
      >
        <button
          v-for="id in groupIncludeIds"
          :key="`inc-${id}`"
          type="button"
          class="group-active-chip group-active-chip--include"
          :aria-label="`取消包含 ${groupPersonNameMap.get(id) || '未命名'}`"
          @click="toggleGroupInclude(id)"
        >
          <PersonAvatar :person="groupAvatarMap.get(id) || { cover_photo: null }" class="!w-5 !h-5 shrink-0 !border-0 -ml-1" />
          <span>包含：{{ groupPersonNameMap.get(id) || '未命名' }}</span>
          <XIcon class="w-3.5 h-3.5" aria-hidden="true" />
        </button>
        <button
          v-for="id in groupExcludeIds"
          :key="`exc-${id}`"
          type="button"
          class="group-active-chip group-active-chip--exclude"
          :aria-label="`取消排除 ${groupPersonNameMap.get(id) || '未命名'}`"
          @click="toggleGroupExclude(id)"
        >
          <PersonAvatar :person="groupAvatarMap.get(id) || { cover_photo: null }" class="!w-5 !h-5 shrink-0 !border-0 -ml-1" />
          <span>排除：{{ groupPersonNameMap.get(id) || '未命名' }}</span>
          <XIcon class="w-3.5 h-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="px-2 py-1 text-xs font-medium text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-100"
          @click="clearGroupFilter"
        >
          清空筛选
        </button>
      </div>

      <div v-if="!groupLoaded && groupLoading" class="group-grid">
        <div v-for="i in 6" :key="i" class="rounded-xl overflow-hidden border border-gray-200 dark:border-gray-700">
          <div class="w-full aspect-[3/4] bg-gray-200 dark:bg-gray-800 animate-pulse"></div>
          <div class="p-3"><div class="h-3 w-2/3 bg-gray-200 dark:bg-gray-800 rounded animate-pulse"></div></div>
        </div>
      </div>

      <div v-else-if="groupAlbums.length === 0" class="flex flex-col items-center justify-center h-[60vh] text-gray-500 dark:text-gray-400">
        <div class="p-6 rounded-full bg-gray-100 dark:bg-gray-900 mb-4">
          <UsersIcon class="w-12 h-12 opacity-20" />
        </div>
        <p class="text-lg font-medium">暂无合影</p>
        <p class="text-sm opacity-60">识别到多人同框的照片后会自动显示在此处</p>
      </div>

      <div v-else-if="filteredGroupAlbums.length === 0" class="flex flex-col items-center justify-center h-[50vh] text-gray-500 dark:text-gray-400">
        <div class="p-6 rounded-full bg-gray-100 dark:bg-gray-900 mb-4">
          <FilterIcon class="w-10 h-10 opacity-25" />
        </div>
        <p class="text-lg font-medium text-gray-800 dark:text-gray-200">没有符合筛选条件的合影</p>
        <p class="text-sm opacity-70 mt-1">尝试减少包含人物或取消排除条件</p>
        <button
          type="button"
          class="ts-button ts-button-secondary ts-button-sm mt-4"
          @click="clearGroupFilter"
        >
          清空筛选
        </button>
      </div>

      <div v-else class="group-grid">
        <button
          v-for="album in filteredGroupAlbums"
          :key="groupAlbumKey(album)"
          type="button"
          class="group text-left rounded-xl overflow-hidden border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 shadow-sm transition-all hover:shadow-md hover:border-gray-300 dark:hover:border-gray-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2"
          data-testid="group-album-card"
          @click="openGroupAlbum(album)"
        >
          <div class="relative w-full aspect-[3/4] overflow-hidden bg-gray-100 dark:bg-gray-800">
            <img
              :src="thumbnailUrl(album.cover.id, 'medium', album.cover.owner_id)"
              class="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
              loading="lazy"
              :alt="groupAlbumTitle(album)"
            />
            <div class="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 via-black/30 to-transparent p-3 pt-8">
              <p class="text-xs font-medium text-white drop-shadow-sm">
                {{ album.identities.length }} 人同框
              </p>
            </div>
          </div>
          <div class="p-3">
            <p class="text-sm font-medium text-gray-800 dark:text-gray-100 line-clamp-2">
              {{ groupAlbumTitle(album) }}
            </p>
            <p class="text-[11px] text-gray-500 dark:text-gray-400 mt-0.5">
              {{ album.photo_count }} 张合影
            </p>
          </div>
        </button>
      </div>
    </template>

    <IdentityEditDialog
      v-model:visible="editDialogVisible"
      :identity="currentEditingIdentity"
      @saved="handleEditSaved"
      @cover-changed="handleCoverChanged"
    />

    <FaceRescanDialog
      v-model:visible="rescanDialogVisible"
      :identity="rescanIdentity"
      @applied="handleRescanApplied"
    />


    <!-- Context Menu -->
    <Teleport to="body">
      <div 
        v-if="menuVisible" 
        class="fixed z-50 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-md shadow-lg py-1 min-w-[140px]"
        :style="{ top: `${menuPosition.top}px`, left: `${menuPosition.left}px` }"
        @click.stop
      >
        <div class="px-4 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer transition-colors" @click="handleMenuClick('rename')">
          编辑人物信息
        </div>
        <div class="px-4 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer transition-colors" @click="handleMenuClick('rescan')">
          查找此人的更多照片
        </div>
        <div 
          v-if="activePerson?.is_hidden" 
          class="px-4 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer transition-colors" 
          @click="handleMenuClick('show')"
        >
          显示人物
        </div>
        <div 
          v-else
          class="px-4 py-2 text-sm text-orange-500 hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer transition-colors" 
          @click="handleMenuClick('hide')"
        >
          隐藏人物
        </div>
        <button type="button" class="w-full px-4 py-2 text-left text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700" :disabled="movingPerson" @click="handleMenuClick('movePrivate')">
          移入私密空间
        </button>
        <div class="h-px bg-gray-200 dark:bg-gray-700 my-1 mx-2"></div>
        <div class="px-4 py-2 text-sm text-red-500 hover:bg-gray-100 dark:hover:bg-gray-700 cursor-pointer transition-colors" @click="handleMenuClick('delete')">
          删除人物
        </div>
      </div>
    </Teleport>
    
    <div v-if="menuVisible" class="fixed inset-0 z-40" @click="closeMenu"></div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onActivated, onBeforeUnmount, nextTick } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { faceApi, mergeIdentityPatch, peekCachedIdentity, peekCachedIdentitiesList, peekCachedGroupAlbums } from '@/api/face'
import { privacyApi } from '@/api/privacy'
import { usePrivacyStore } from '@/stores/privacy'
import type { FaceIdentity, CoverPhotoInfo, GroupAlbumItem } from '@/types/album'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  User as UserIcon,
  Users as UsersIcon,
  MoreVertical as MoreVerticalIcon,
  CheckSquare as CheckSquareIcon,
  Check as CheckIcon,
  Merge as MergeIcon,
  Eye as EyeIcon,
  EyeOff as EyeOffIcon,
  Filter as FilterIcon,
  Trash2 as TrashIcon,
  X as XIcon,
  EditIcon} from 'lucide-vue-next'
import AdaptiveMenu from '@/components/ui/AdaptiveMenu.vue'
import IdentityEditDialog from '@/components/IdentityEditDialog.vue'
import FaceRescanDialog from '@/components/FaceRescanDialog.vue'
import PersonAvatar from '@/components/PersonAvatar.vue'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import { thumbnailUrl } from '@/utils/mediaUrl'

defineOptions({ name: 'PeopleList' })


const router = useRouter()
const privacy = usePrivacyStore()
const revisionStore = useDataRevisionStore()
const movingPerson = ref(false)
const route = useRoute()
const soloLoading = ref(true)
const groupLoading = ref(false)
const identities = ref<FaceIdentity[]>([])
const isMergeMode = ref(false)
const selectedIds = ref<string[]>([])

// 视图切换：个人（默认）/ 合影；选择持久化到 localStorage（与 people_filter 同模式），
// 避免进入合影详情返回后组件重建又回到"个人"
type PeopleViewMode = 'solo' | 'group'
const viewOptions: { value: PeopleViewMode, label: string }[] = [
  { value: 'solo', label: '个人' },
  { value: 'group', label: '合影' }
]
const PEOPLE_VIEW_KEY = 'people_view_mode'
const loadSavedViewMode = (): PeopleViewMode => {
  try {
    const saved = localStorage.getItem(PEOPLE_VIEW_KEY)
    if (saved === 'solo' || saved === 'group') return saved
  } catch (e) {
    console.error('Failed to load view mode', e)
  }
  return 'solo'
}
const viewMode = ref<PeopleViewMode>(loadSavedViewMode())
const viewLensIndex = computed(() =>
  Math.max(0, viewOptions.findIndex(opt => opt.value === viewMode.value))
)
const groupAlbums = ref<GroupAlbumItem[]>([])
const groupLoaded = ref(false)
const groupDirty = ref(false)
const soloLoaded = ref(false)
const groupFilterOpen = ref(false)
const groupPersonQuery = ref('')
const groupIncludeIds = ref<string[]>([])
const groupExcludeIds = ref<string[]>([])
const groupAvatarIdentities = ref<FaceIdentity[]>([])
let groupAvatarFetching = false

const ensureGroupFilterAvatars = async () => {
  if (soloLoaded.value || groupAvatarFetching || groupAvatarIdentities.value.length > 0) return
  const cached = peekCachedIdentitiesList(1, 100, ['named', 'unnamed'])
  if (cached?.length) {
    groupAvatarIdentities.value = cached
    return
  }
  groupAvatarFetching = true
  try {
    groupAvatarIdentities.value = await faceApi.listIdentities(1, 200, ['named', 'unnamed'])
  } catch {
    // Fallback user icon renders cleanly if avatar prefetch fails
  } finally {
    groupAvatarFetching = false
  }
}

watch(groupFilterOpen, (open) => {
  if (open) {
    void ensureGroupFilterAvatars()
  }
})

const groupAvatarMap = computed(() => {
  const map = new Map<string, Pick<FaceIdentity, 'cover_photo'>>()
  for (const item of groupAvatarIdentities.value) {
    map.set(item.id, { cover_photo: item.cover_photo })
  }
  for (const item of identities.value) {
    map.set(item.id, { cover_photo: item.cover_photo })
  }
  return map
})

interface GroupPersonOption {
  id: string
  name: string
  groupCount: number
  avatarPerson: Pick<FaceIdentity, 'cover_photo'>
}

const groupPeopleOptions = computed<GroupPersonOption[]>(() => {
  const avatarLookup = groupAvatarMap.value
  const map = new Map<string, GroupPersonOption>()
  for (const album of groupAlbums.value) {
    for (const member of album.identities) {
      const id = member.identity_id
      const name = member.identity_name?.trim() || '未命名'
      const existing = map.get(id)
      if (existing) {
        existing.groupCount += 1
        if (existing.name === '未命名' && name !== '未命名') {
          existing.name = name
        }
      } else {
        const avatarPerson =
          avatarLookup.get(id)
          || (peekCachedIdentity(id) ? { cover_photo: peekCachedIdentity(id)!.cover_photo } : { cover_photo: null })
        map.set(id, { id, name, groupCount: 1, avatarPerson })
      }
    }
  }
  return Array.from(map.values()).sort((a, b) => {
    const aNamed = a.name !== '未命名' ? 1 : 0
    const bNamed = b.name !== '未命名' ? 1 : 0
    if (aNamed !== bNamed) return bNamed - aNamed
    if (a.groupCount !== b.groupCount) return b.groupCount - a.groupCount
    return a.name.localeCompare(b.name, 'zh-CN')
  })
})

const groupPersonNameMap = computed(() => {
  const map = new Map<string, string>()
  for (const item of groupPeopleOptions.value) {
    map.set(item.id, item.name)
  }
  return map
})

const visibleGroupPeopleOptions = computed(() => {
  const keyword = groupPersonQuery.value.trim().toLowerCase()
  if (!keyword) return groupPeopleOptions.value
  return groupPeopleOptions.value.filter(item => item.name.toLowerCase().includes(keyword))
})

const hasGroupFilter = computed(
  () => groupIncludeIds.value.length > 0 || groupExcludeIds.value.length > 0,
)

const toggleGroupInclude = (personId: string) => {
  const idx = groupIncludeIds.value.indexOf(personId)
  if (idx > -1) {
    groupIncludeIds.value.splice(idx, 1)
  } else {
    groupIncludeIds.value.push(personId)
    const exIdx = groupExcludeIds.value.indexOf(personId)
    if (exIdx > -1) groupExcludeIds.value.splice(exIdx, 1)
  }
}

const toggleGroupExclude = (personId: string) => {
  const idx = groupExcludeIds.value.indexOf(personId)
  if (idx > -1) {
    groupExcludeIds.value.splice(idx, 1)
  } else {
    groupExcludeIds.value.push(personId)
    const inIdx = groupIncludeIds.value.indexOf(personId)
    if (inIdx > -1) groupIncludeIds.value.splice(inIdx, 1)
  }
}

const clearGroupFilter = () => {
  groupIncludeIds.value = []
  groupExcludeIds.value = []
  groupPersonQuery.value = ''
}

const filteredGroupAlbums = computed(() => {
  if (!hasGroupFilter.value) return groupAlbums.value
  const include = groupIncludeIds.value
  const excludeSet = new Set(groupExcludeIds.value)
  return groupAlbums.value.filter((album) => {
    const memberIds = new Set(album.identities.map(i => i.identity_id))
    for (const reqId of include) {
      if (!memberIds.has(reqId)) return false
    }
    for (const id of memberIds) {
      if (excludeSet.has(id)) return false
    }
    return true
  })
})

// 人物列表分页：先加载一页，滚动到底部附近再加载下一页（原先固定只取前 100 条，
// 照片较少的人物永远显示不出来）。
const PEOPLE_PAGE_SIZE = 100
const loadedPages = ref(1)
const hasMore = ref(false)
const loadingMore = ref(false)
const loadMoreSentinel = ref<HTMLElement | null>(null)
const dedupeIdentities = (list: FaceIdentity[]) => {
  const seen = new Set<string>()
  return list.filter(item => (seen.has(item.id) ? false : (seen.add(item.id), true)))
}
const peopleHeaderCountText = computed(() => {
  if (viewMode.value === 'solo') {
    if (!soloLoaded.value || identities.value.length === 0) return ''
    return `共 ${identities.value.length.toLocaleString('zh-CN')}${hasMore.value ? '+' : ''} 位`
  }
  if (!groupLoaded.value || groupAlbums.value.length === 0) return ''
  if (hasGroupFilter.value) {
    return `筛选 ${filteredGroupAlbums.value.length.toLocaleString('zh-CN')} / ${groupAlbums.value.length.toLocaleString('zh-CN')} 组`
  }
  return `共 ${groupAlbums.value.length.toLocaleString('zh-CN')} 组`
})
let soloFetchSeq = 0
let groupFetchSeq = 0
let syncedSoloFacesRev = -1
let syncedGroupFacesRev = -1
const currentFacesDomainRevision = () =>
  Math.max(revisionStore.revisions.faces, revisionStore.revisions.photos)

const switchView = (mode: PeopleViewMode, persist = true) => {
  if (viewMode.value === mode) return
  viewMode.value = mode
  if (persist) {
    try {
      localStorage.setItem(PEOPLE_VIEW_KEY, mode)
    } catch (e) {
      console.error('Failed to save view mode', e)
    }
  }
  // 离开批量模式，避免残留选中态
  isMergeMode.value = false
  selectedIds.value = []
  groupFilterOpen.value = false
  if (mode === 'group') {
    if (!groupLoaded.value) {
      const cached = peekCachedGroupAlbums()
      if (cached) {
        groupAlbums.value = cached
        groupLoaded.value = true
        groupLoading.value = false
        void fetchGroupAlbums({ silent: true })
      } else {
        void fetchGroupAlbums()
      }
    } else if (groupDirty.value) {
      void fetchGroupAlbums({ silent: true })
    }
  } else if (mode === 'solo' && !soloLoaded.value) {
    const cached = peekCachedIdentitiesList(1, 100, filterOptions.value)
    if (cached) {
      identities.value = cached
      hasMore.value = cached.length >= PEOPLE_PAGE_SIZE
      soloLoaded.value = true
      soloLoading.value = false
      void fetchIdentities({ silent: true })
    } else {
      void fetchIdentities()
    }
  }
}

const fetchGroupAlbums = async ({ silent = false }: { silent?: boolean } = {}) => {
  const seq = ++groupFetchSeq
  if (!silent && !groupLoaded.value) {
    groupLoading.value = true
  }
  try {
    const list = await faceApi.listGroupAlbums()
    if (seq !== groupFetchSeq) return
    groupAlbums.value = list
    const validIds = new Set(list.flatMap(album => album.identities.map(i => i.identity_id)))
    groupIncludeIds.value = groupIncludeIds.value.filter(id => validIds.has(id))
    groupExcludeIds.value = groupExcludeIds.value.filter(id => validIds.has(id))
    groupLoaded.value = true
    groupDirty.value = false
    syncedGroupFacesRev = currentFacesDomainRevision()
  } catch (e) {
    if (seq !== groupFetchSeq) return
    console.error(e)
    if (!silent) ElMessage.error('获取合影列表失败')
  } finally {
    if (seq === groupFetchSeq) {
      groupLoading.value = false
    }
  }
}

// 合影组合相册标题：成员名字（顿号分隔）
const groupAlbumTitle = (album: GroupAlbumItem) => {
  return album.identities
    .map(i => i.identity_name?.trim() || '未命名')
    .join('、')
}

const groupAlbumKey = (album: GroupAlbumItem) => {
  return album.identities.map(i => i.identity_id).sort().join('+')
}

const openGroupAlbum = (album: GroupAlbumItem) => {
  router.push({
    name: 'GroupAlbumDetail',
    params: { ids: album.identities.map(i => i.identity_id).sort().join(',') },
    query: { names: album.identities.map(i => i.identity_name?.trim() || '未命名').join('、') }
  })
}

// Filter
const filterOptions = ref<string[]>(['named', 'unnamed'])
try {
  const saved = localStorage.getItem('people_filter')
  if (saved) {
    filterOptions.value = JSON.parse(saved)
  }
} catch (e) {
  console.error('Failed to load filter options', e)
}
const hasCustomFilter = computed(() => {
  const opts = filterOptions.value
  return opts.length !== 2 || !opts.includes('named') || !opts.includes('unnamed')
})

const editDialogVisible = ref(false)
const currentEditingIdentity = ref<FaceIdentity | null>(null)
const rescanDialogVisible = ref(false)
const rescanIdentity = ref<FaceIdentity | null>(null)

// Context Menu State
const menuVisible = ref(false)
const menuPosition = ref({ top: 0, left: 0 })
const activePerson = ref<FaceIdentity | null>(null)

const matchesFilter = (person: FaceIdentity): boolean => {
  if (person.is_hidden) {
    return filterOptions.value.includes('hidden')
  }
  const isNamed = Boolean(person.identity_name?.trim()) && person.identity_name !== '未命名'
  return isNamed
    ? filterOptions.value.includes('named')
    : filterOptions.value.includes('unnamed')
}

const upsertLocalIdentity = (updated: FaceIdentity) => {
  const idx = identities.value.findIndex(item => item.id === updated.id)
  const merged = mergeIdentityPatch(idx >= 0 ? identities.value[idx] : null, updated)
  if (!matchesFilter(merged)) {
    if (idx >= 0) identities.value.splice(idx, 1)
    return merged
  }
  if (idx >= 0) {
    identities.value[idx] = merged
  } else {
    identities.value.unshift(merged)
  }
  return merged
}

const fetchIdentities = async ({ silent = false }: { silent?: boolean } = {}) => {
  const seq = ++soloFetchSeq
  if (!silent && !soloLoaded.value) {
    soloLoading.value = true
  }
  try {
    // 一次请求重新拉取已加载的全部页，刷新时保留用户已滚动加载的范围
    const limit = loadedPages.value * PEOPLE_PAGE_SIZE
    const list = await faceApi.listIdentities(1, limit, filterOptions.value)
    if (seq !== soloFetchSeq) return
    identities.value = dedupeIdentities(list)
    hasMore.value = list.length >= limit
    soloLoaded.value = true
    syncedSoloFacesRev = currentFacesDomainRevision()
  } catch (e) {
    if (seq !== soloFetchSeq) return
    console.error(e)
    if (!silent) ElMessage.error('获取人物列表失败')
  } finally {
    if (seq === soloFetchSeq) {
      soloLoading.value = false
    }
  }
}

const loadMoreObserver: IntersectionObserver | null = typeof IntersectionObserver === 'undefined'
  ? null
  : new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) void loadMore()
    }, { rootMargin: '0px 0px 600px 0px' })

const loadMore = async () => {
  if (!hasMore.value || loadingMore.value || soloLoading.value || viewMode.value !== 'solo') return
  loadingMore.value = true
  const seq = soloFetchSeq
  try {
    const nextPage = loadedPages.value + 1
    const batch = await faceApi.listIdentities(nextPage, PEOPLE_PAGE_SIZE, filterOptions.value)
    if (seq !== soloFetchSeq) return
    loadedPages.value = nextPage
    hasMore.value = batch.length >= PEOPLE_PAGE_SIZE
    identities.value = dedupeIdentities([...identities.value, ...batch])
  } catch (e) {
    console.error(e)
    ElMessage.error('加载更多人物失败')
  } finally {
    loadingMore.value = false
  }
  // 屏幕较高时加载后哨兵仍在可视范围内，重新观察以再次触发
  await nextTick()
  if (loadMoreSentinel.value && loadMoreObserver) {
    loadMoreObserver.unobserve(loadMoreSentinel.value)
    loadMoreObserver.observe(loadMoreSentinel.value)
  }
}

watch(loadMoreSentinel, (el, old) => {
  if (old) loadMoreObserver?.unobserve(old)
  if (el) loadMoreObserver?.observe(el)
})

onBeforeUnmount(() => loadMoreObserver?.disconnect())

const handleFilterChange = () => {
  localStorage.setItem('people_filter', JSON.stringify(filterOptions.value))
  loadedPages.value = 1
  void fetchIdentities({ silent: soloLoaded.value })
}

const toggleMergeMode = () => {
  isMergeMode.value = !isMergeMode.value
  selectedIds.value = []
}

const handleCardClick = (person: FaceIdentity) => {
  if (isMergeMode.value) {
    const idx = selectedIds.value.indexOf(person.id)
    if (idx > -1) {
      selectedIds.value.splice(idx, 1)
    } else {
      selectedIds.value.push(person.id)
    }
  } else {
    router.push(`/album/people/${person.id}`)
  }
}

async function movePersonPhotos(person: FaceIdentity) {
  if (movingPerson.value) return
  movingPerson.value = true
  try {
    await ElMessageBox.confirm('将此人当前关联的照片移入私密空间。合照也会从普通图库移出。', '移入私密空间', {
      confirmButtonText: '移入',
    })
    const result = await privacyApi.movePerson(person.id)
    if (result.data) {
      privacy.invalidatePhotos()
      groupDirty.value = true
      await fetchIdentities({ silent: true })
      ElMessage.success(`已移入 ${result.data} 项`)
    } else {
      ElMessage.info('没有可移动的照片')
    }
  } catch {
    // Cancel closes the dialog. The API interceptor displays request errors.
  } finally {
    movingPerson.value = false
  }
}

const handleCommand = (cmd: string, person: FaceIdentity) => {
  if (cmd === 'rename') {
    currentEditingIdentity.value = person
    editDialogVisible.value = true
  } else if (cmd === 'hide') {
    ElMessageBox.confirm('隐藏后可通过「隐藏人物」筛选查看此人，关联照片仍留在图库。', '提示', { type: 'warning' }).then(async () => {
      try {
        const updated = await faceApi.updateIdentity(person.id, { is_hidden: true })
        upsertLocalIdentity(updated)
        groupDirty.value = true
        ElMessage.success('隐藏成功')
        void fetchIdentities({ silent: true })
      } catch (e) {
        ElMessage.error('隐藏失败')
      }
    }).catch(() => {})
  } else if (cmd === 'show') {
    faceApi.updateIdentity(person.id, { is_hidden: false }).then((updated) => {
      upsertLocalIdentity(updated)
      groupDirty.value = true
      ElMessage.success('显示成功')
      void fetchIdentities({ silent: true })
    }).catch(() => {
      ElMessage.error('显示失败')
    })
  } else if (cmd === 'movePrivate') {
    void movePersonPhotos(person)
  } else if (cmd === 'rescan') {
    rescanIdentity.value = person
    rescanDialogVisible.value = true
  } else if (cmd === 'delete') {
    ElMessageBox.confirm('确定要删除这个人物吗？删除后将无法恢复，但关联的照片不会被删除。', '删除确认', { 
      type: 'error',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    }).then(async () => {
      try {
        await faceApi.deleteIdentity(person.id)
        identities.value = identities.value.filter(item => item.id !== person.id)
        groupDirty.value = true
        ElMessage.success('删除成功')
        void fetchIdentities({ silent: true })
      } catch (e) {
        ElMessage.error('删除失败')
      }
    }).catch(() => {})
  }
}

const handleEditSaved = (updated: FaceIdentity) => {
  const merged = upsertLocalIdentity(updated)
  if (currentEditingIdentity.value?.id === merged.id) {
    currentEditingIdentity.value = merged
  }
  groupDirty.value = true
  void fetchIdentities({ silent: true })
}

const handleCoverChanged = (fresh: FaceIdentity) => {
  const merged = upsertLocalIdentity(fresh)
  if (currentEditingIdentity.value?.id === merged.id) {
    currentEditingIdentity.value = merged
  }
}

const handleRescanApplied = () => {
  groupDirty.value = true
  void fetchIdentities({ silent: true })
}

const handleBulkHide = async () => {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确定要隐藏这 ${selectedIds.value.length} 个人物吗？`, '隐藏确认', { type: 'warning' })
    const ids = [...selectedIds.value]
    for (const id of ids) {
      const updated = await faceApi.updateIdentity(id, { is_hidden: true })
      upsertLocalIdentity(updated)
    }
    groupDirty.value = true
    ElMessage.success('隐藏成功')
    isMergeMode.value = false
    selectedIds.value = []
    await fetchIdentities({ silent: true })
  } catch (e) {
    if (e !== 'cancel') ElMessage.error('隐藏失败')
  }
}

const handleBulkShow = async () => {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确定要显示这 ${selectedIds.value.length} 个人物吗？`, '显示确认', { type: 'info' })
    const ids = [...selectedIds.value]
    for (const id of ids) {
      const updated = await faceApi.updateIdentity(id, { is_hidden: false })
      upsertLocalIdentity(updated)
    }
    groupDirty.value = true
    ElMessage.success('显示成功')
    isMergeMode.value = false
    selectedIds.value = []
    await fetchIdentities({ silent: true })
  } catch (e) {
    if (e !== 'cancel') ElMessage.error('显示失败')
  }
}

const handleBulkDelete = async () => {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确定要删除这 ${selectedIds.value.length} 个人物吗？删除后将无法恢复，但关联的照片不会被删除。`, '批量删除确认', { 
      type: 'error',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
    const ids = [...selectedIds.value]
    const removedSet = new Set(ids)
    for (const id of ids) {
      await faceApi.deleteIdentity(id)
    }
    identities.value = identities.value.filter(item => !removedSet.has(item.id))
    groupDirty.value = true
    ElMessage.success('批量删除成功')
    isMergeMode.value = false
    selectedIds.value = []
    await fetchIdentities({ silent: true })
  } catch (e) {
    if (e !== 'cancel') ElMessage.error('批量删除失败')
  }
}

const openMenu = (event: MouseEvent, person: FaceIdentity) => {
  activePerson.value = person
  const target = event.currentTarget as HTMLElement
  const rect = target.getBoundingClientRect()
  
  const menuWidth = 140
  const menuHeight = 150 // Estimated height
  let left = rect.left
  let top = rect.bottom + 5

  // Adjust horizontal position
  if (left + menuWidth > window.innerWidth) {
    left = rect.right - menuWidth
  }
  if (left < 0) left = 0

  // Adjust vertical position
  if (top + menuHeight > window.innerHeight) {
    top = rect.top - menuHeight - 5
  }

  menuPosition.value = {
    top,
    left
  }
  menuVisible.value = true
}

const closeMenu = () => {
  menuVisible.value = false
}

const handleMenuClick = (cmd: string) => {
  if (activePerson.value) {
    handleCommand(cmd, activePerson.value)
  }
  closeMenu()
}

const confirmMerge = async () => {
  if (selectedIds.value.length < 2) return
  const targetId = selectedIds.value[0]
  const target = identities.value.find(i => i.id === targetId)
  // 取选中人物中第一个非“未命名”的人物名称
  const targetName = selectedIds.value
    .map(id => identities.value.find(i => i.id === id))
    .find(i => i?.identity_name?.trim() && i.identity_name !== '未命名')?.identity_name || target?.identity_name || '未命名'
  try {
    const { value } = await ElMessageBox.prompt('请输入合并后的人物名称', '合并确认', {
      inputValue: targetName,
      inputPlaceholder: '人物名称',
      inputValidator: (name: string) => !!name?.trim() && Array.from(name.trim()).length <= 500 || '请输入 1 至 500 个字符',
      confirmButtonText: '确认合并',
      cancelButtonText: '取消',
    })
    const mergedName = value.trim()
    const mergedSourceIds = new Set(selectedIds.value.filter(id => id !== targetId))
    await faceApi.mergeIdentities(targetId, selectedIds.value, mergedName)
    identities.value = identities.value.filter(item => !mergedSourceIds.has(item.id))
    if (target) {
      upsertLocalIdentity({ ...target, identity_name: mergedName })
    }
    groupDirty.value = true
    ElMessage.success('合并成功')
    isMergeMode.value = false
    selectedIds.value = []
    await fetchIdentities({ silent: true })
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error('合并失败')
  }
}

onMounted(() => {
  // ?view=solo|group 显式覆盖（如首页"快速标注"入口固定进个人视图），否则用持久化的视图；
  // 覆盖时不回写 localStorage，避免入口意图悄悄覆盖用户偏好
  const queryView = route.query.view as string | undefined
  if (queryView === 'solo' || queryView === 'group') {
    if (queryView !== viewMode.value) {
      switchView(queryView, false)
      return
    }
  }
  if (viewMode.value === 'group') {
    // 恢复持久化的"合影"视图
    const cached = peekCachedGroupAlbums()
    if (cached) {
      groupAlbums.value = cached
      groupLoaded.value = true
      groupLoading.value = false
      syncedGroupFacesRev = currentFacesDomainRevision()
      void fetchGroupAlbums({ silent: true })
    } else {
      fetchGroupAlbums()
    }
  } else {
    const cached = peekCachedIdentitiesList(1, 100, filterOptions.value)
    if (cached) {
      identities.value = cached
      hasMore.value = cached.length >= PEOPLE_PAGE_SIZE
      soloLoaded.value = true
      soloLoading.value = false
      syncedSoloFacesRev = currentFacesDomainRevision()
      void fetchIdentities({ silent: true })
    } else {
      fetchIdentities()
    }
  }
})

// 人物列表由 RouteOutlet 的 KeepAlive 缓存：从人物详情返回时保留列表与滚动位置，
// 而不是重建页面并回到顶部。主滚动容器 <main> 由各页面共用，因此在离开前记下位置，
// 重新激活时恢复（与 PhotosPage 相同）。
const getScrollContainer = () => document.querySelector('main') as HTMLElement | null
let savedScrollTop = 0
let activatedBefore = false

onBeforeRouteLeave(() => {
  savedScrollTop = getScrollContainer()?.scrollTop ?? 0
})

// 详情页里的改名、隐藏、合并、换封面要反映到缓存的列表上：后台静默刷新，
// 不切换到骨架屏，避免列表高度塌缩后丢失滚动位置。
const refreshQuietly = async () => {
  const targetRev = currentFacesDomainRevision()
  if (viewMode.value === 'group') {
    if (groupLoaded.value && (groupDirty.value || syncedGroupFacesRev !== targetRev || !revisionStore.sseConnected)) {
      await fetchGroupAlbums({ silent: true })
    }
  } else if (soloLoaded.value && (syncedSoloFacesRev !== targetRev || !revisionStore.sseConnected)) {
    await fetchIdentities({ silent: true })
  }
}

onActivated(() => {
  // 首次挂载也会触发 onActivated，此时 onMounted 已负责加载。
  if (!activatedBefore) {
    activatedBefore = true
    return
  }
  const queryView = route.query.view as string | undefined
  if ((queryView === 'solo' || queryView === 'group') && queryView !== viewMode.value) {
    // 入口显式指定了另一个视图（如首页"快速标注"），按新进入处理
    switchView(queryView, false)
    savedScrollTop = 0
  } else {
    void refreshQuietly()
  }
  void nextTick(() => {
    const container = getScrollContainer()
    if (container) container.scrollTop = savedScrollTop
  })
})
</script>

<style scoped>
.people-title-group {
  min-width: 0;
  flex-shrink: 0;
}

.people-title-count {
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* 液态玻璃分段式视图切换器（个人 · 合影），与右侧玻璃胶囊工具栏保持等高与同材质 */
.people-view-toggle {
  --glass-tint: var(--ts-glass-control);
  --people-tab-w: 56px;
  position: relative;
  display: inline-grid;
  grid-template-columns: repeat(2, var(--people-tab-w));
  align-items: center;
  flex-shrink: 0;
  height: calc(var(--ts-toolbar-control-size) + var(--ts-toolbar-padding) * 2 + 2px);
  padding: 3px;
  border-radius: var(--ts-radius-pill);
}

.people-view-pill {
  position: absolute;
  z-index: 0;
  inset: 3px auto 3px 3px;
  width: var(--people-tab-w);
  border-radius: var(--ts-radius-pill);
  background: color-mix(in srgb, var(--ts-color-surface) 90%, var(--theme-primary, #0ea5e9) 10%);
  box-shadow:
    0 2px 8px rgb(15 23 42 / 0.09),
    inset 0 0 0 1px rgba(var(--theme-rgb, 14, 165, 233), 0.18),
    inset 0 1px 0.5px var(--ts-glass-highlight);
  transition: transform 340ms var(--ts-ease-spring, cubic-bezier(0.22, 1, 0.36, 1));
}

:global(html.dark) .people-view-pill {
  background: rgba(var(--theme-rgb, 14, 165, 233), 0.24);
  box-shadow:
    0 2px 10px rgb(0 0 0 / 0.35),
    inset 0 0 0 1px rgba(var(--theme-rgb, 14, 165, 233), 0.32),
    inset 0 1px 0.5px rgb(255 255 255 / 0.18);
}

.people-view-tab {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 0 10px;
  border: 0;
  border-radius: var(--ts-radius-pill);
  background: transparent;
  color: var(--ts-color-text-secondary);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  transition: color 180ms ease;
}

.people-view-tab:hover {
  color: var(--ts-color-text);
}

.people-view-tab.is-active {
  color: var(--ts-journal-accent-text);
  font-weight: 700;
}

.people-view-tab:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}

.people-filter-btn.is-filter-active {
  color: var(--ts-journal-accent-text);
  background: var(--ts-journal-active);
}

.people-toolbar {
  position: sticky;
  top: 0;
  z-index: 30;
  margin-inline: calc(-1 * var(--ts-page-gutter));
  padding-inline: var(--ts-page-gutter);
  background: color-mix(in srgb, var(--ts-color-page) 86%, transparent);
  backdrop-filter: blur(18px) saturate(150%);
  -webkit-backdrop-filter: blur(18px) saturate(150%);
}

.people-actions.is-merging {
  gap: 0.5rem;
}

:global(.ts-desktop-menu:has(.group-filter-panel)) {
  width: min(336px, calc(100vw - 24px));
  overflow-x: hidden;
}

.group-filter-panel {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  overflow-x: hidden;
  padding: 2px 0;
}

.group-filter-row:hover {
  background: var(--ts-color-surface-muted);
}

.group-filter-pill {
  min-height: 28px;
  padding: 0 9px;
  border-radius: 9999px;
  border: 1px solid var(--ts-color-border);
  background: var(--ts-color-surface);
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  transition: all 150ms ease;
}

.group-filter-pill:hover {
  border-color: var(--ts-journal-focus);
  color: var(--ts-color-text);
}

.group-filter-pill.is-include {
  border-color: transparent;
  background: var(--ts-journal-action, var(--theme-primary));
  color: #ffffff;
}

.group-filter-pill.is-exclude {
  border-color: color-mix(in srgb, var(--ts-color-danger) 45%, transparent);
  background: color-mix(in srgb, var(--ts-color-danger) 14%, var(--ts-color-surface));
  color: var(--ts-color-danger);
}

.group-active-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 30px;
  padding: 0 11px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
  transition: opacity 150ms ease;
}

.group-active-chip:hover {
  opacity: 0.85;
}

.group-active-chip--include {
  border: 1px solid rgba(var(--theme-rgb, 14, 165, 233), 0.35);
  background: var(--ts-journal-active);
  color: var(--ts-journal-accent-text);
}

.group-active-chip--exclude {
  border: 1px solid color-mix(in srgb, var(--ts-color-danger) 35%, transparent);
  background: color-mix(in srgb, var(--ts-color-danger) 12%, var(--ts-color-surface));
  color: var(--ts-color-danger);
}

@media (min-width: 768px) {
  .people-toolbar.is-selection-mode {
    flex-wrap: wrap;
    row-gap: 0.625rem;
  }
}

.people-mode-btn.is-active-merge {
  padding-inline: 14px;
  border: 1px solid var(--ts-color-border);
  background: var(--ts-color-surface);
  box-shadow: var(--ts-shadow-card);
}

.people-mode-btn.is-active-merge:hover {
  background: var(--ts-journal-active);
}

.people-bulk-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 3px;
  border-width: 1px;
  border-radius: var(--ts-radius-pill);
  box-shadow: var(--ts-shadow-card);
}

.people-bulk-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  min-height: 36px;
  border-radius: var(--ts-radius-pill);
  padding: 0.375rem 0.875rem;
  font-size: 0.8125rem;
  font-weight: 550;
  line-height: 1.25rem;
  transition: all 180ms ease;
}

.people-bulk-btn:focus-visible {
  outline: none;
  box-shadow: 0 0 0 2px var(--theme-primary), 0 0 0 4px rgb(255 255 255 / 0.9);
}

/* 移动端普通态保持单行，进入批量态后才展开第二行操作栏。 */
@media (max-width: 767px) {
  .people-list:not(.people-immersive) {
    padding-top: var(--ts-page-top);
    padding-inline: var(--ts-page-gutter);
  }

  .people-toolbar {
    position: sticky;
    top: 0;
    z-index: 30;
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 calc(-1 * var(--ts-page-gutter)) 1.25rem;
    padding: var(--ts-header-padding) var(--ts-page-gutter);
    background: color-mix(in srgb, var(--ts-color-page) 86%, transparent);
    border-bottom: 1px solid var(--ts-color-divider);
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
  }

  .people-toolbar-leading {
    display: flex;
    min-width: 0;
    flex: 1;
    align-items: baseline;
    gap: 6px;
    flex-wrap: nowrap;
  }

  .people-toolbar-controls {
    gap: 6px;
  }

  .people-actions {
    display: flex;
    flex-shrink: 0;
    align-items: center;
    gap: var(--ts-toolbar-gap);
    flex-wrap: nowrap;
  }

  .people-view-toggle {
    --ts-toolbar-control-size: 32px;
    --people-tab-w: 46px;
  }

  .people-view-tab {
    padding: 0 6px;
    font-size: 12.5px;
  }

  .people-view-tab::after {
    content: '';
    position: absolute;
    inset: -5px -2px;
  }

  .people-filter-btn,
  .people-mode-btn {
    min-height: var(--ts-toolbar-control-size);
  }

  .people-mode-btn {
    align-self: center;
    border-radius: 9999px;
    padding: 0 10px;
  }

  .is-selection-mode .people-mode-btn :deep(svg) {
    display: none;
  }

  .is-selection-mode .people-view-toggle {
    display: none;
  }

  .people-toolbar.is-selection-mode {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px;
    padding-bottom: 10px;
  }

  .is-selection-mode .people-toolbar-leading,
  .is-selection-mode .people-toolbar-controls,
  .is-selection-mode .people-actions {
    display: contents;
  }

  .is-selection-mode .people-title-group {
    grid-column: 1;
    grid-row: 1;
  }

  .is-selection-mode .people-mode-btn {
    grid-column: 2;
    grid-row: 1;
  }

  .people-bulk-actions {
    grid-column: 1 / -1;
    grid-row: 2;
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 2px;
    width: 100%;
    padding: 4px;
    border-width: 1px;
    border-radius: 16px;
    box-shadow: 0 6px 20px rgb(15 23 42 / 0.06);
  }

  .people-bulk-actions .people-bulk-btn {
    min-width: 0;
    min-height: 44px;
    justify-content: center;
    border-radius: 12px;
    padding: 0 6px;
    box-shadow: none;
  }

  .people-bulk-actions .people-bulk-btn:active:not(:disabled) {
    transform: scale(0.96);
  }

  @media (max-width: 359px) {
    .people-view-toggle {
      --people-tab-w: 40px;
    }

    .people-mode-btn {
      width: var(--ts-control-md);
      justify-content: center;
      padding: 0;
    }

    .people-mode-btn span {
      display: none;
    }
  }
}

/* 合影网格：移动端单列，平板双列，桌面最多三列 */
.group-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 1rem;
}

@media (min-width: 640px) {
  .group-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1.5rem;
  }
}

@media (min-width: 1024px) {
  .group-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1.5rem;
  }
}

@media (min-width: 1536px) {
  .group-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.max-w-none {
  max-width: none !important;
}

.people-actions:not(:has(.people-bulk-actions)) .people-filter-btn {
  width: var(--ts-toolbar-control-size);
}
@media (max-width: 639px) {
  .people-actions:not(:has(.people-bulk-actions)) .people-mode-btn { width: var(--ts-toolbar-control-size); padding: 0; }
  .people-actions:not(:has(.people-bulk-actions)) .people-mode-btn span { display: none; }
}
</style>
