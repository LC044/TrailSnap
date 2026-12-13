<template>
  <!-- 底部渐进羽化遮罩：让滚动中的照片柔和隐入悬浮底栏后方，而非生硬碰撞 -->
  <div
    v-show="!uiStore.selectionActive"
    class="journal-dock-veil md:hidden"
    :class="{ 'is-receding': dockReceding }"
    aria-hidden="true"
  />

  <Transition name="bottom-nav-slide">
    <nav
      @focusin="revealDock"
      v-glass-refraction
      v-show="!uiStore.selectionActive"
      class="journal-dock ts-liquid-glass inset-x-[var(--ts-space-3)] bottom-[calc(var(--ts-tabbar-offset)_+_var(--ts-safe-area-bottom))] z-40 md:hidden"
      :class="{ 'is-receding': dockReceding }"
      aria-label="主导航"
    >
      <div class="relative z-10 grid h-[60px] grid-cols-5 px-1.5">
        <span
          class="journal-dock-indicator"
          :style="{ transform: `translate3d(${displayedTabIndex * 100}%, 0, 0)` }"
          aria-hidden="true"
        ></span>
        <span
          class="journal-dock-glow"
          :style="{ transform: `translate3d(${displayedTabIndex * 100}%, 0, 0)` }"
          aria-hidden="true"
        ></span>

        <!-- 首页 -->
        <RouterLink
          to="/"
          :class="tabClass(displayedTabIndex === 0)"
          aria-label="首页"
          @pointerdown="previewTab(0)"
          @click="previewTab(0)"
        >
          <Home class="w-5 h-5 shrink-0" />
          <span class="text-[10.5px] leading-none whitespace-nowrap">首页</span>
        </RouterLink>

        <!-- 照片 -->
        <RouterLink
          to="/photos"
          :class="tabClass(displayedTabIndex === 1)"
          aria-label="照片"
          @pointerdown="onNavPointerDown('/photos'); previewTab(1)"
          @click="previewTab(1)"
        >
          <ImageIcon class="w-5 h-5 shrink-0" />
          <span class="text-[10.5px] leading-none whitespace-nowrap">照片</span>
        </RouterLink>

        <!-- 搜索 -->
        <RouterLink
          to="/mobile-search"
          :class="tabClass(displayedTabIndex === 2)"
          aria-label="搜索"
          @pointerdown="previewTab(2)"
          @click="previewTab(2)"
        >
          <Search class="w-5 h-5 shrink-0" />
          <span class="text-[10.5px] leading-none whitespace-nowrap">搜索</span>
        </RouterLink>

        <!-- 相册 -->
        <RouterLink
          to="/album"
          :class="tabClass(displayedTabIndex === 3)"
          aria-label="相册"
          @pointerdown="onNavPointerDown('/album'); previewTab(3)"
          @click="previewTab(3)"
        >
          <Images class="w-5 h-5 shrink-0" />
          <span class="text-[10.5px] leading-none whitespace-nowrap">相册</span>
        </RouterLink>

        <!-- 更多（打开底部控制中心） -->
        <button
          type="button"
          @click="openMoreSheet"
          :class="tabClass(displayedTabIndex === 4)"
          aria-label="更多"
          aria-haspopup="dialog"
          :aria-expanded="moreSheetVisible"
        >
          <LayoutGrid class="w-5 h-5 shrink-0" />
          <span class="text-[10.5px] leading-none whitespace-nowrap">更多</span>
        </button>
      </div>
    </nav>
  </Transition>

  <!-- 更多：原生感移动控制面板（无框分组岛 + 下拉手势关闭） -->
  <el-drawer
    v-model="moreSheetVisible"
    direction="btt"
    :with-header="false"
    size="auto"
    :close-on-click-modal="true"
    :close-on-press-escape="true"
    class="more-sheet"
    :class="{ 'is-dragging': sheetDragging }"
    :style="sheetDragY > 0 ? { '--more-drag-y': `${sheetDragY}px` } : undefined"
  >
    <div
      class="more-bento-root px-3.5 pt-2 pb-[calc(var(--ts-safe-area-bottom)_+_16px)] select-none"
      @touchstart.passive="onSheetTouchStart"
      @touchmove="onSheetTouchMove"
      @touchend="onSheetTouchEnd"
      @touchcancel="onSheetTouchEnd"
    >
      <!-- 顶部原生抓手 -->
      <div class="flex justify-center pb-2 pt-0.5" aria-hidden="true">
        <span class="h-[4.5px] w-9 rounded-full bg-black/15 dark:bg-white/20" />
      </div>

      <!-- 账号行 + 原生顶栏动作（仅关闭保留 iOS 柔和圆钮，其余采用无框导航图标） -->
      <div class="mb-3 flex items-center justify-between gap-2 px-1">
        <RouterLink
          to="/settings#profile"
          class="flex min-w-0 flex-1 items-center gap-2.5 rounded-full py-1 pr-2 active:opacity-70 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
          @click.prevent="navigateFromMore('/settings#profile')"
        >
          <img
            v-if="userStore.userInfo?.avatar"
            :src="toServerUrl(userStore.userInfo.avatar)"
            alt=""
            class="h-8 w-8 shrink-0 rounded-full object-cover"
          />
          <span v-else class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary-500 text-xs font-bold text-white">
            {{ accountInitial }}
          </span>
          <span class="flex min-w-0 items-center gap-0.5">
            <span class="truncate text-[15px] font-semibold tracking-[-0.01em] text-[var(--ts-color-text)]">{{ accountName }}</span>
            <ChevronRight class="h-4 w-4 shrink-0 text-[var(--ts-color-text-tertiary)]" :stroke-width="1.8" />
          </span>
        </RouterLink>

        <div class="flex shrink-0 items-center gap-1">
          <div class="more-nav-glyph">
            <NotificationBell />
          </div>
          <button
            v-if="!isTauriApp()"
            type="button"
            class="more-nav-glyph text-[var(--ts-color-text-secondary)]"
            aria-label="退出登录"
            @click="handleLogout"
          >
            <LogOut class="h-[18px] w-[18px]" :stroke-width="1.75" />
          </button>
          <button
            type="button"
            class="more-close-pill ml-1"
            aria-label="关闭更多导航"
            @click="closeMoreSheet"
          >
            <X class="h-3.5 w-3.5" :stroke-width="2.4" />
          </button>
        </div>
      </div>

      <!-- 精选双拼快捷卡（去方块按钮底座，采用原生轻组件排版） -->
      <div class="mb-2.5 grid grid-cols-2 gap-2.5">
        <button
          type="button"
          class="more-spotlight-tile text-left"
          @click="openAgentFromMore"
        >
          <Bot class="h-[22px] w-[22px] shrink-0 text-primary-500" :stroke-width="1.7" />
          <span class="min-w-0 flex-1">
            <span class="flex items-center gap-1 text-[13.5px] font-semibold tracking-[-0.01em] text-[var(--ts-color-text)]">
              <span class="truncate">AI 助手</span>
              <Sparkles class="h-3 w-3 shrink-0 text-primary-500" :stroke-width="2" />
            </span>
            <span class="ts-muted mt-0.5 block truncate text-[11px]">对话寻影与整理</span>
          </span>
          <ChevronRight class="h-3.5 w-3.5 shrink-0 text-[var(--ts-color-text-tertiary)] opacity-60" :stroke-width="1.8" />
        </button>

        <RouterLink
          to="/footprint"
          class="more-spotlight-tile"
          @click.prevent="navigateFromMore('/footprint')"
        >
          <Compass class="h-[22px] w-[22px] shrink-0 text-primary-500" :stroke-width="1.7" />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[13.5px] font-semibold tracking-[-0.01em] text-[var(--ts-color-text)]">3D 足迹</span>
            <span class="ts-muted mt-0.5 block truncate text-[11px]">点亮走过的山海</span>
          </span>
          <ChevronRight class="h-3.5 w-3.5 shrink-0 text-[var(--ts-color-text-tertiary)] opacity-60" :stroke-width="1.8" />
        </RouterLink>
      </div>

      <!-- 无底框原生半屏功能面板（去除十个灰色/蓝色方块按钮，采用纤细直出图标 + 极细分割线） -->
      <section class="more-island-card mb-2.5 px-1.5 py-1.5" aria-label="全部功能">
        <template v-for="(section, sIdx) in mobileMoreSections" :key="section.label">
          <div v-if="sIdx > 0" class="more-grid-hairline" aria-hidden="true" />
          <div class="grid grid-cols-5 py-1">
            <RouterLink
              v-for="item in section.items"
              :key="item.href"
              :to="item.href"
              @pointerdown="onNavPointerDown(item.href)"
              @click.prevent="navigateFromMore(item.href)"
              class="more-app-cell"
              :class="isCurrentPath(item.href) ? 'is-current' : ''"
            >
              <span class="more-app-glyph">
                <component
                  :is="item.icon"
                  class="h-[23px] w-[23px] shrink-0"
                  :stroke-width="isCurrentPath(item.href) ? 1.95 : 1.55"
                />
              </span>
              <span class="more-app-label">{{ item.label }}</span>
            </RouterLink>
          </div>
        </template>
      </section>

      <!-- 快捷访问：单行横向胶囊滑条，不再纵向截断撑出滚动条 -->
      <section v-if="navItemsList.length" class="mb-2.5" aria-label="快捷访问">
        <div class="ts-scrollbar-hidden -mx-3.5 flex items-center gap-2 overflow-x-auto px-3.5 py-0.5">
          <RouterLink
            v-for="item in navItemsList"
            :key="`${item.entity_type}-${item.entity_id}`"
            :to="item.route_path"
            @click.prevent="navigateFromMore(item.route_path)"
            class="more-quick-pill"
          >
            <span class="more-quick-thumb">
              <img v-if="item.cover_photo_id" :src="getThumbnailUrl(item)" alt="" class="h-full w-full object-cover" loading="lazy" />
              <component v-else :is="getNavIcon(item.entity_type)" class="h-3.5 w-3.5 text-[var(--ts-color-text-tertiary)]" />
            </span>
            <span class="max-w-[96px] truncate text-xs font-medium text-[var(--ts-color-text)]">{{ item.name }}</span>
          </RouterLink>
        </div>
      </section>

      <!-- 控制中心式外观与主题色卡片 -->
      <section class="more-island-card p-2.5" aria-label="外观与主题色">
        <div class="more-seg-track grid grid-cols-3 gap-1 rounded-[14px] p-1">
          <button
            type="button"
            class="more-atmo-pill"
            :class="{ 'is-active': !isDarkMode && currentSkin === 'classic' }"
            @click="setAtmosphere('light', 'classic')"
          >
            <Sun class="h-3.5 w-3.5" /><span>经典灰白</span>
          </button>
          <button
            type="button"
            class="more-atmo-pill"
            :class="{ 'is-active': !isDarkMode && currentSkin === 'warm' }"
            @click="setAtmosphere('light', 'warm')"
          >
            <BookOpen class="h-3.5 w-3.5" /><span>暖调银盐</span>
          </button>
          <button
            type="button"
            class="more-atmo-pill"
            :class="{ 'is-active': isDarkMode }"
            @click="setAtmosphere('dark', currentSkin)"
          >
            <Moon class="h-3.5 w-3.5" /><span>曜石暗房</span>
          </button>
        </div>
        <div class="mt-2.5 flex items-center justify-between px-1.5 pb-0.5">
          <span class="text-xs font-medium text-[var(--ts-color-text-secondary)]">
            主题色 <span class="text-[var(--ts-color-text-tertiary)]">· {{ currentTheme.label }}</span>
          </span>
          <div class="flex items-center gap-3">
            <button
              v-for="color in themeColors"
              :key="color.name"
              type="button"
              class="more-swatch"
              :class="{ 'is-active': currentTheme.name === color.name }"
              :style="{ '--swatch': color.primary }"
              :aria-label="`主题色：${color.label}`"
              @click="setTheme(color)"
            >
              <Check v-if="currentTheme.name === color.name" class="h-3 w-3 stroke-[3] text-white" />
            </button>
          </div>
        </div>
      </section>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import {
  BookOpen,
  Bot,
  Check,
  ChevronRight,
  Compass,
  Home,
  Image as ImageIcon,
  Images,
  LayoutGrid,
  LogOut,
  Moon,
  Search,
  Sparkles,
  Sun,
  X,
} from 'lucide-vue-next'
import { injectNavItems, getNavIcon, getThumbnailUrl } from '@/composables/useNavItems'
import { injectTheme, type ThemeMode, type ThemeSkin } from '@/composables/useTheme'
import { useNavPrefetch } from '@/composables/useNavPrefetch'
import NotificationBell from '@/components/NotificationBell.vue'
import { useUiStore } from '@/stores/uiStore'
import { useUserStore } from '@/stores/user'
import { useOverlayStack } from '@/composables/useOverlayStack'
import { mobileMoreSections, type NavGroup } from '@/config/navigation'
import { isTauriApp, toServerUrl } from '@/config/server'

const route = useRoute()
const router = useRouter()
const uiStore = useUiStore()
const userStore = useUserStore()
const { isDarkMode, currentSkin, currentTheme, themeColors, setMode, setSkin, setTheme } = injectTheme()
const { onNavPointerDown } = useNavPrefetch()

const { items: navItemsList } = injectNavItems()

const sheetDragY = ref(0)
const sheetDragging = ref(false)
let touchStartY = 0
let touchStartX = 0
let touchStartTime = 0
let canDragSheet = false

const onSheetTouchStart = (event: TouchEvent) => {
  if (event.touches.length !== 1) return
  const scroller = (event.currentTarget as HTMLElement | null)?.closest('.el-drawer__body') as HTMLElement | null
  canDragSheet = !scroller || scroller.scrollTop <= 0
  if (!canDragSheet) return
  touchStartY = event.touches[0]!.clientY
  touchStartX = event.touches[0]!.clientX
  touchStartTime = performance.now()
  sheetDragging.value = false
}

const onSheetTouchMove = (event: TouchEvent) => {
  if (!canDragSheet || event.touches.length !== 1) return
  const dy = event.touches[0]!.clientY - touchStartY
  const dx = event.touches[0]!.clientX - touchStartX
  if (!sheetDragging.value) {
    if (dy < 8) return
    if (Math.abs(dx) > dy * 0.85) {
      canDragSheet = false
      return
    }
    sheetDragging.value = true
  }
  if (dy > 0) {
    if (event.cancelable) event.preventDefault()
    sheetDragY.value = Math.round(dy * 0.88)
  } else {
    sheetDragY.value = 0
  }
}

const onSheetTouchEnd = () => {
  if (!sheetDragging.value) {
    canDragSheet = false
    sheetDragY.value = 0
    return
  }
  const elapsed = Math.max(1, performance.now() - touchStartTime)
  const velocity = sheetDragY.value / elapsed
  const shouldDismiss = sheetDragY.value > 72 || (sheetDragY.value > 32 && velocity > 0.55)
  sheetDragging.value = false
  canDragSheet = false
  sheetDragY.value = 0
  if (shouldDismiss) void closeMoreSheet()
}

const setAtmosphere = (mode: ThemeMode, skin: ThemeSkin) => {
  setMode(mode)
  setSkin(skin)
}

const moreSheetVisible = ref(false)
const MORE_HISTORY_KEY = '__trailsnapMoreSheet'
const moreHistoryId = `${Date.now()}-${Math.random().toString(36).slice(2)}`
let historyEntryActive = false
let historyBackPending = false
let closeResolvers: Array<() => void> = []

const isCurrentMoreHistoryEntry = () =>
  window.history.state?.[MORE_HISTORY_KEY] === moreHistoryId

const resolvePendingClose = () => {
  closeResolvers.splice(0).forEach(resolve => resolve())
}

const openMoreSheet = () => {
  if (!historyEntryActive) {
    window.history.pushState(
      { ...(window.history.state ?? {}), [MORE_HISTORY_KEY]: moreHistoryId },
      '',
      window.location.href,
    )
    historyEntryActive = true
  }
  moreSheetVisible.value = true
}

const closeMoreSheet = (): Promise<void> => {
  if (!historyEntryActive) {
    moreSheetVisible.value = false
    return Promise.resolve()
  }

  const closed = new Promise<void>(resolve => closeResolvers.push(resolve))
  if (isCurrentMoreHistoryEntry() && !historyBackPending) {
    historyBackPending = true
    window.history.back()
  } else if (!isCurrentMoreHistoryEntry()) {
    historyEntryActive = false
    moreSheetVisible.value = false
    resolvePendingClose()
  }
  return closed
}

const handleMoreHistoryPopState = () => {
  if (!historyEntryActive) return
  historyEntryActive = false
  historyBackPending = false
  moreSheetVisible.value = false
  resolvePendingClose()
}

const navigateFromMore = async (target: RouteLocationRaw) => {
  await closeMoreSheet()
  await router.push(target)
}

const openAgentFromMore = async () => {
  await closeMoreSheet()
  uiStore.openAgent()
}

useOverlayStack(moreSheetVisible, closeMoreSheet)

watch(moreSheetVisible, visible => {
  if (!visible) {
    sheetDragging.value = false
    sheetDragY.value = 0
  }
  if (!visible && historyEntryActive && !historyBackPending) void closeMoreSheet()
}, { flush: 'sync' })

let preloadTimer: ReturnType<typeof setTimeout> | undefined

const dockReceding = ref(false)
const scrollPositions = new WeakMap<EventTarget, number>()
let idleRevealTimer: ReturnType<typeof setTimeout> | undefined

const IDLE_REVEAL_DELAY = 420

function cancelIdleReveal() {
  if (idleRevealTimer) clearTimeout(idleRevealTimer)
  idleRevealTimer = undefined
}

function revealDock() {
  cancelIdleReveal()
  dockReceding.value = false
}

function scheduleIdleReveal() {
  cancelIdleReveal()
  idleRevealTimer = setTimeout(() => {
    idleRevealTimer = undefined
    dockReceding.value = false
  }, IDLE_REVEAL_DELAY)
}

function onScrollCapture(event: Event) {
  const target = event.target
  if (!(target instanceof HTMLElement) || !target.matches('.ts-main-scroll')) return
  if (target.scrollHeight - target.clientHeight < 64) return
  const top = target.scrollTop
  const previous = scrollPositions.get(target)
  scrollPositions.set(target, top)
  if (previous === undefined) {
    scheduleIdleReveal()
    return
  }
  const delta = top - previous
  if (Math.abs(delta) < 6) return
  const nearBottom = top + target.clientHeight >= target.scrollHeight - 32
  if (Math.abs(delta) > 500 || delta < 0 || nearBottom) {
    revealDock()
    return
  }
  dockReceding.value = top > 120
  scheduleIdleReveal()
}

watch(dockReceding, hidden => {
  if (!hidden) cancelIdleReveal()
})

watch(() => route.path, () => {
  revealDock()
})

onMounted(() => {
  window.addEventListener('popstate', handleMoreHistoryPopState)
  document.addEventListener('scroll', onScrollCapture, { capture: true, passive: true })
  preloadTimer = setTimeout(() => {
    void Promise.allSettled([0, 1, 2, 3].map(preloadTab))
  }, 500)
})
onBeforeUnmount(() => {
  window.removeEventListener('popstate', handleMoreHistoryPopState)
  document.removeEventListener('scroll', onScrollCapture, { capture: true })
  if (historyEntryActive && isCurrentMoreHistoryEntry()) window.history.back()
  if (pendingTabTimer) clearTimeout(pendingTabTimer)
  if (preloadTimer) clearTimeout(preloadTimer)
  cancelIdleReveal()
  resolvePendingClose()
})

const isGroup = (group: NavGroup) => route.meta.navGroup === group
const isCurrentPath = (href: string) => route.path === href || route.path.startsWith(`${href}/`)
const moreActive = computed(() =>
  mobileMoreSections.some(section => section.items.some(item => isCurrentPath(item.href)))
)
const routeTabIndex = computed(() => {
  if (moreActive.value) return 4
  if (isGroup('albums')) return 3
  if (isGroup('search') || route.path.startsWith('/search')) return 2
  if (isGroup('photos')) return 1
  return isGroup('home') ? 0 : 4
})
const activeTabIndex = computed(() => moreSheetVisible.value ? 4 : routeTabIndex.value)
const pendingTabIndex = ref<number | null>(null)
let pendingTabTimer: ReturnType<typeof setTimeout> | undefined

const preloadTab = (index: number) => {
  if (index === 0) return import('@/views/HomePage.vue')
  if (index === 1) return import('@/views/PhotosPage.vue')
  if (index === 2) return import('@/views/search/MobileSearch.vue')
  if (index === 3) return import('@/views/album/AlbumList.vue')
  return Promise.resolve()
}

const previewTab = (index: number) => {
  if (index === routeTabIndex.value) return
  pendingTabIndex.value = index
  void preloadTab(index)
  if (pendingTabTimer) clearTimeout(pendingTabTimer)
  pendingTabTimer = setTimeout(() => {
    pendingTabIndex.value = null
  }, 2000)
}

const displayedTabIndex = computed(() => pendingTabIndex.value ?? activeTabIndex.value)

watch(routeTabIndex, () => {
  pendingTabIndex.value = null
  if (pendingTabTimer) clearTimeout(pendingTabTimer)
})

const accountName = computed(() => userStore.userInfo?.nickname || userStore.userInfo?.username || '我的账号')
const accountInitial = computed(() => accountName.value.trim().charAt(0).toUpperCase() || '我')

const handleLogout = async () => {
  try {
    await ElMessageBox.confirm('确定要退出当前账号吗？', '退出登录', {
      confirmButtonText: '退出',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await closeMoreSheet()
    await userStore.logout()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') console.error('Logout failed', error)
  }
}

const tabClass = (active: boolean) =>
  [
    'journal-dock-tab relative my-1 flex flex-col items-center justify-center gap-1 rounded-full transition-colors duration-200',
    active ? 'is-active' : '',
  ].join(' ')

watch(() => route.path, () => uiStore.setSelectionActive(false))
</script>

<style>
.more-sheet.el-drawer {
  --el-drawer-bg-color: transparent;
  border: 0 !important;
  border-top-left-radius: 26px !important;
  border-top-right-radius: 26px !important;
  overflow: hidden;
  max-height: min(85dvh, 720px);
  background: #f2f2f7 !important;
  box-shadow: 0 -10px 36px rgb(0 0 0 / 12%) !important;
  transform: translate3d(0, var(--more-drag-y, 0px), 0);
  transition: transform 260ms cubic-bezier(.22, 1, .36, 1);
}
html[data-theme-skin="warm"]:not(.dark) .more-sheet.el-drawer {
  background: #efeae1 !important;
}
html.dark .more-sheet.el-drawer {
  background: #111216 !important;
  box-shadow: 0 -16px 44px rgb(0 0 0 / 56%), inset 0 0.5px 0 rgb(255 255 255 / 12%) !important;
}
.more-sheet.el-drawer.is-dragging {
  transition: none !important;
}
.more-sheet .el-drawer__body {
  padding: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: none !important;
  -ms-overflow-style: none;
}
.more-sheet .el-drawer__body::-webkit-scrollbar {
  display: none !important;
  width: 0 !important;
  height: 0 !important;
}

.more-nav-glyph {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 999px;
  background: transparent;
  transition: transform 140ms ease, background-color 140ms ease;
}
.more-nav-glyph:active {
  transform: scale(.9);
  background: rgb(60 60 67 / 8%);
}
html.dark .more-nav-glyph:active {
  background: rgb(255 255 255 / 10%);
}
.more-nav-glyph button {
  display: grid;
  width: 100%;
  height: 100%;
  place-items: center;
  padding: 0;
  background: transparent !important;
}

/* iOS 原生半屏面板右上角柔和关闭圆钮 */
.more-close-pill {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 999px;
  color: rgb(60 60 67 / 68%);
  background: rgb(118 118 128 / 14%);
  transition: transform 140ms ease, opacity 140ms ease;
}
html.dark .more-close-pill {
  color: rgb(235 235 245 / 70%);
  background: rgb(118 118 128 / 28%);
}
.more-close-pill:active {
  transform: scale(.9);
  opacity: .75;
}

/* iOS Inset Grouped 纯净白卡（零阴影、零边框，完全靠系统分组底色形成层次） */
.more-island-card {
  border-radius: 18px;
  background: #ffffff;
}
html[data-theme-skin="warm"]:not(.dark) .more-island-card {
  background: #faf7f2;
}
html.dark .more-island-card {
  background: #1c1d22;
}

.more-spotlight-tile {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 58px;
  padding: 10px 12px 10px 13px;
  border-radius: 18px;
  background: #ffffff;
  transition: transform 150ms ease, background-color 150ms ease;
}
html[data-theme-skin="warm"]:not(.dark) .more-spotlight-tile {
  background: #faf7f2;
}
html.dark .more-spotlight-tile {
  background: #1c1d22;
}
.more-spotlight-tile:active {
  transform: scale(.97);
  background: rgb(255 255 255 / 72%);
}
html.dark .more-spotlight-tile:active {
  background: #252730;
}

.more-grid-hairline {
  height: 0.5px;
  margin: 2px 12px;
  background: rgb(60 60 67 / 9%);
}
html.dark .more-grid-hairline {
  background: rgb(255 255 255 / 7%);
}

/* 无底框原生半屏图标项（抖音 / 小红书 / iOS Action Sheet 质感，告别网页灰方块按钮） */
.more-app-cell {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-width: 0;
  border-radius: 13px;
  padding: 9px 2px 8px;
  color: #1c1c1e;
  -webkit-tap-highlight-color: transparent;
  transition: transform 140ms ease, background-color 140ms ease;
}
html.dark .more-app-cell {
  color: #f2f2f7;
}
.more-app-cell:active {
  transform: scale(.94);
  background: rgb(60 60 67 / 6%);
}
html.dark .more-app-cell:active {
  background: rgb(255 255 255 / 7%);
}
.more-app-glyph {
  position: relative;
  display: grid;
  width: 26px;
  height: 26px;
  place-items: center;
  color: inherit;
  transition: color 160ms ease;
}
.more-app-label {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11.5px;
  font-weight: 450;
  letter-spacing: -0.01em;
  line-height: 1.2;
  color: #3a3a3c;
}
html.dark .more-app-label {
  color: #c7c7cc;
}
.more-app-cell.is-current,
.more-app-cell.router-link-exact-active {
  color: var(--theme-primary);
}
.more-app-cell.is-current .more-app-label,
.more-app-cell.router-link-exact-active .more-app-label {
  color: var(--ts-journal-accent-text);
  font-weight: 600;
}

/* 快捷访问横向胶囊 */
.more-quick-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 36px;
  flex-shrink: 0;
  padding: 4px 12px 4px 4px;
  border-radius: 999px;
  background: #ffffff;
  transition: transform 150ms ease, opacity 150ms ease;
}
html[data-theme-skin="warm"]:not(.dark) .more-quick-pill {
  background: #faf7f2;
}
html.dark .more-quick-pill {
  background: #1c1d22;
}
.more-quick-pill:active {
  transform: scale(.96);
  opacity: .8;
}
.more-quick-thumb {
  display: grid;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  place-items: center;
  overflow: hidden;
  border-radius: 999px;
  background: var(--ts-color-surface-muted);
}

/* 控制中心外观分段滑槽 */
.more-seg-track {
  background: #eff1f6;
}
html[data-theme-skin="warm"]:not(.dark) .more-seg-track {
  background: #f1ebe1;
}
html.dark .more-seg-track {
  background: rgb(255 255 255 / 6%);
}
.more-atmo-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 34px;
  border-radius: 11px;
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 550;
  transition: all 180ms ease;
}
.more-atmo-pill.is-active {
  background: var(--ts-color-surface);
  color: var(--ts-color-text);
  font-weight: 650;
  box-shadow: 0 1px 4px rgb(15 23 42 / 8%);
}
html.dark .more-atmo-pill.is-active {
  background: #272c3a;
  color: #fff;
  box-shadow: 0 1px 4px rgb(0 0 0 / 32%);
}

.more-swatch {
  display: grid;
  width: 22px;
  height: 22px;
  place-items: center;
  border-radius: 999px;
  background: var(--swatch);
  box-shadow: inset 0 0 0 1px rgb(0 0 0 / 12%);
  transition: transform 180ms var(--ts-ease-spring);
}
.more-swatch:active {
  transform: scale(.9);
}
.more-swatch.is-active {
  transform: scale(1.08);
  box-shadow: 0 2px 8px -1px var(--swatch);
}
</style>

<style scoped>
.journal-dock-veil {
  position: fixed;
  inset: auto 0 0 0;
  z-index: 38;
  height: calc(var(--ts-tabbar-h) + var(--ts-safe-area-bottom) + 18px);
  pointer-events: none;
  background: linear-gradient(
    to top,
    color-mix(in srgb, var(--ts-color-page) 86%, transparent) 0%,
    color-mix(in srgb, var(--ts-color-page) 45%, transparent) 55%,
    transparent 100%
  );
  transition: opacity 320ms ease;
}
.journal-dock-veil.is-receding {
  opacity: 0;
}

.journal-dock {
  --glass-tint: var(--ts-glass-bg);
  position: fixed;
  max-width: 440px;
  margin-inline: auto;
  border-radius: var(--ts-radius-pill);
  color: var(--ts-color-text);
  box-shadow: var(--ts-shadow-floating);
  transition: translate 460ms var(--ts-ease-paper), opacity 320ms ease;
}
.journal-dock.is-receding { translate: 0 calc(100% + 44px); opacity: 0; }

.journal-dock-indicator {
  position: absolute;
  z-index: -1;
  inset: 5px auto 5px 6px;
  width: calc((100% - 12px) / 5);
  border-radius: var(--ts-radius-pill);
  background: var(--ts-journal-active);
  box-shadow: inset 0 1px 0.5px var(--ts-glass-highlight);
  transition: transform 460ms var(--ts-ease-spring);
}

.journal-dock-glow {
  position: absolute;
  z-index: -2;
  inset: 0 auto 0 6px;
  width: calc((100% - 12px) / 5);
  border-radius: 9999px;
  background: radial-gradient(circle at 50% 72%, rgba(var(--theme-rgb), .34), transparent 68%);
  filter: blur(8px);
  transition: transform 620ms var(--ts-ease-spring), opacity 240ms ease;
  pointer-events: none;
}

.journal-dock-tab {
  color: var(--ts-color-text-secondary);
  font-weight: 600;
  text-shadow: var(--ts-glass-label-shadow);
}
.journal-dock-tab > svg { filter: drop-shadow(var(--ts-glass-label-shadow)); }

.journal-dock-tab.is-active {
  color: var(--ts-journal-accent-text);
  font-weight: 700;
}
.journal-dock-tab.is-active > svg {
  animation: ts-tab-bloom 540ms var(--ts-ease-spring) both;
}
.journal-dock-tab:focus-visible { outline: 2px solid var(--ts-journal-focus); outline-offset: -2px; }
.journal-dock-tab svg { transition: transform 240ms var(--ts-ease-spring); }
.journal-dock-tab:active svg { transform: scale(.86); }

.bottom-nav-slide-enter-active, .bottom-nav-slide-leave-active {
  transition: transform var(--ts-motion-page) var(--ts-ease), opacity var(--ts-motion-normal) ease;
}
.bottom-nav-slide-enter-from, .bottom-nav-slide-leave-to {
  transform: translateY(calc(100% + 24px));
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .journal-dock, .journal-dock-indicator, .journal-dock-tab, .journal-dock-tab svg, .journal-dock-dot {
    transition-duration: 0s !important;
  }
}
</style>
