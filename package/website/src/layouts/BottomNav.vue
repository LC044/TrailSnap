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

  <!-- 更多：旗舰级 Bento 移动控制中心 -->
  <el-drawer
    v-model="moreSheetVisible"
    direction="btt"
    :with-header="false"
    size="auto"
    :close-on-click-modal="true"
    :close-on-press-escape="true"
    class="more-sheet"
  >
    <div class="more-bento-root px-4 pt-3 pb-[calc(var(--ts-safe-area-bottom)_+_18px)]">
      <!-- 顶部抓手与标题 -->
      <div class="relative mb-3.5 flex items-center justify-between pt-3">
        <div class="absolute left-1/2 top-0.5 h-1 w-10 -translate-x-1/2 rounded-full bg-gray-300/80 dark:bg-gray-600/80" />
        <div>
          <h1 class="lm-display text-[22px] text-[var(--ts-color-text)]">更多</h1>
          <p class="ts-muted mt-0.5 text-xs">探索、外观调光与应用设置</p>
        </div>
        <button
          type="button"
          class="ts-icon-button ts-button-secondary !h-9 !w-9 !rounded-full"
          aria-label="关闭更多导航"
          @click="closeMoreSheet"
        >
          <X class="h-4 w-4" />
        </button>
      </div>

      <!-- 身份胶囊 + 通知中心 -->
      <div class="more-bento-profile mb-2.5 flex items-center gap-3 rounded-2xl p-3">
        <RouterLink
          to="/settings#profile"
          class="flex min-w-0 flex-1 items-center gap-3 rounded-xl focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
          @click.prevent="navigateFromMore('/settings#profile')"
        >
          <img
            v-if="userStore.userInfo?.avatar"
            :src="toServerUrl(userStore.userInfo.avatar)"
            alt=""
            class="h-10 w-10 shrink-0 rounded-full object-cover ring-2 ring-white/60 dark:ring-white/10"
          />
          <span v-else class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary-100 text-sm font-bold text-primary-700 dark:bg-primary-900/40 dark:text-primary-300">
            {{ accountInitial }}
          </span>
          <span class="min-w-0">
            <span class="block truncate text-sm font-semibold text-[var(--ts-color-text)]">{{ accountName }}</span>
            <span class="ts-muted block truncate text-xs">{{ userStore.userInfo?.username || '管理个人资料' }}</span>
          </span>
        </RouterLink>
        <NotificationBell />
        <button
          v-if="!isTauriApp()"
          type="button"
          class="grid h-9 w-9 shrink-0 place-items-center rounded-full text-[var(--ts-color-text-secondary)] transition-colors hover:bg-[var(--ts-color-surface)] hover:text-[var(--ts-color-text)]"
          aria-label="退出登录"
          @click="handleLogout"
        >
          <LogOut class="h-4 w-4" />
        </button>
      </div>

      <!-- AI 助手横幅卡 -->
      <button
        type="button"
        class="more-bento-ai mb-3 flex w-full items-center gap-3 rounded-2xl p-3.5 text-left"
        @click="openAgentFromMore"
      >
        <span class="more-bento-ai-orb">
          <Bot class="h-5 w-5" />
        </span>
        <span class="min-w-0 flex-1">
          <span class="flex items-center gap-1.5 text-sm font-bold text-[var(--ts-color-text)]">
            AI 助手
            <Sparkles class="h-3.5 w-3.5 text-[var(--ts-journal-focus)]" />
          </span>
          <span class="ts-muted block truncate text-xs">对话式寻找记忆、整理旅行或体检图库</span>
        </span>
        <ArrowUpRight class="h-4 w-4 shrink-0 text-[var(--ts-color-text-tertiary)]" />
      </button>

      <!-- 实时显影氛围与主题色切换（无需深挖三级设置） -->
      <section class="more-bento-atmo mb-3.5 rounded-2xl p-3" aria-label="显影氛围与色彩">
        <div class="mb-2.5 grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--ts-color-page)] p-1">
          <button
            type="button"
            class="more-atmo-pill"
            :class="{ 'is-active': !isDarkMode && currentSkin === 'classic' }"
            @click="setAtmosphere('light', 'classic')"
          >
            <Sun class="h-3.5 w-3.5" /><span>晨曦纸本</span>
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
        <div class="flex items-center justify-between px-1">
          <span class="text-[11px] font-medium text-[var(--ts-color-text-secondary)]">显影主色 · {{ currentTheme.label }}</span>
          <div class="flex items-center gap-2.5">
            <button
              v-for="color in themeColors"
              :key="color.name"
              type="button"
              class="more-swatch"
              :class="{ 'is-active': currentTheme.name === color.name }"
              :style="{ '--swatch': color.primary }"
              :aria-label="`主题色：${color.label}`"
              @click="setTheme(color)"
            />
          </div>
        </div>
      </section>

      <!-- 双列精选高光 Bento 卡（3D足迹地球 + 断舍离卡片闪筛） -->
      <div class="mb-3.5 grid grid-cols-2 gap-2.5">
        <RouterLink
          to="/footprint"
          @click.prevent="navigateFromMore('/footprint')"
          class="more-hero-card more-hero-card--globe"
        >
          <Compass class="h-5 w-5 text-[var(--ts-journal-focus)]" />
          <div>
            <strong class="block text-sm font-bold text-[var(--ts-color-text)]">3D 足迹地球</strong>
            <span class="text-[11px] text-[var(--ts-color-text-secondary)]">点亮走过的山海</span>
          </div>
        </RouterLink>
        <RouterLink
          to="/swipe-filter"
          @click.prevent="navigateFromMore('/swipe-filter')"
          class="more-hero-card more-hero-card--swipe"
        >
          <Layers class="h-5 w-5 text-[var(--ts-journal-focus)]" />
          <div>
            <strong class="block text-sm font-bold text-[var(--ts-color-text)]">断舍离闪筛</strong>
            <span class="text-[11px] text-[var(--ts-color-text-secondary)]">轻滑整理冗余帧</span>
          </div>
        </RouterLink>
      </div>

      <!-- 按使用场景分组的功能矩阵（每组 5 项单行紧凑排布，一屏尽览无需滚屏） -->
      <div class="space-y-3">
        <section v-for="section in mobileMoreSections" :key="section.label">
          <h2 class="ts-muted mb-1.5 px-1 text-[11px] font-semibold tracking-wider uppercase">{{ section.label }}</h2>
          <div class="grid grid-cols-5 gap-1.5">
            <RouterLink
              v-for="item in section.items"
              :key="item.href"
              :to="item.href"
              @pointerdown="onNavPointerDown(item.href)"
              @click.prevent="navigateFromMore(item.href)"
              class="more-sheet-link flex min-h-[64px] flex-col items-center justify-center gap-1.5 rounded-2xl px-0.5 py-2 font-medium transition-all"
              :class="isCurrentPath(item.href) ? 'is-current' : ''"
            >
              <span class="more-sheet-icon">
                <component :is="item.icon" class="w-[17px] h-[17px] shrink-0" />
              </span>
              <span class="text-[11px] whitespace-nowrap">{{ item.label }}</span>
            </RouterLink>
          </div>
        </section>
      </div>

      <!-- 快捷访问 -->
      <div v-if="navItemsList.length" class="mt-4 pt-3 border-t border-[var(--ts-color-divider)]">
        <h2 class="ts-muted mb-2 px-1 text-[11px] font-semibold tracking-wider uppercase">快捷访问</h2>
        <div class="grid grid-cols-4 gap-2 max-h-[32vh] overflow-y-auto">
          <RouterLink
            v-for="item in navItemsList"
            :key="`${item.entity_type}-${item.entity_id}`"
            :to="item.route_path"
            @click.prevent="navigateFromMore(item.route_path)"
            class="more-sheet-link flex min-w-0 min-h-[66px] flex-col items-center justify-center gap-1.5 rounded-2xl px-1 py-2 transition-colors"
          >
            <div class="w-9 h-9 rounded-xl overflow-hidden shrink-0 bg-[var(--ts-color-surface-muted)] flex items-center justify-center">
              <img v-if="item.cover_photo_id" :src="getThumbnailUrl(item)" alt="" class="w-full h-full object-cover" loading="lazy" />
              <component v-else :is="getNavIcon(item.entity_type)" class="w-4 h-4 text-[var(--ts-color-text-tertiary)]" />
            </div>
            <span class="w-full truncate text-center text-[11.5px]" :title="item.name">{{ item.name }}</span>
          </RouterLink>
        </div>
      </div>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import {
  ArrowUpRight,
  BookOpen,
  Bot,
  Compass,
  Home,
  Image as ImageIcon,
  Images,
  Layers,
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
.more-sheet {
  border-top-left-radius: 30px !important;
  border-top-right-radius: 30px !important;
  overflow: hidden;
  max-height: min(88dvh, 760px);
}
.more-sheet .el-drawer__body {
  padding: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.more-bento-profile,
.more-bento-atmo {
  border: 1px solid var(--ts-color-border);
  background: color-mix(in srgb, var(--ts-color-surface) 78%, var(--ts-color-surface-muted));
}
.more-bento-ai {
  border: 1px solid rgba(var(--theme-rgb), .24);
  background:
    radial-gradient(140px 80px at 8% 20%, rgba(var(--theme-rgb), .18), transparent 72%),
    color-mix(in srgb, var(--ts-color-surface) 84%, transparent);
  transition: transform 180ms ease, border-color 180ms ease;
}
.more-bento-ai:active { transform: scale(.985); }
.more-bento-ai-orb {
  display: grid;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 13px;
  background: rgba(var(--theme-rgb), .16);
  color: var(--ts-journal-accent-text);
  box-shadow: inset 0 0 0 1px rgba(var(--theme-rgb), .22);
}

.more-atmo-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 34px;
  border-radius: 10px;
  color: var(--ts-color-text-secondary);
  font-size: 11.5px;
  font-weight: 600;
  transition: all 180ms ease;
}
.more-atmo-pill.is-active {
  background: var(--ts-color-surface);
  color: var(--ts-journal-accent-text);
  box-shadow: var(--ts-shadow-card);
}

.more-swatch {
  width: 20px;
  height: 20px;
  border-radius: 999px;
  background: var(--swatch);
  box-shadow: inset 0 0 0 1px rgb(0 0 0 / 14%);
  transition: transform 200ms var(--ts-ease-spring), box-shadow 160ms ease;
}
.more-swatch.is-active {
  transform: scale(1.18);
  box-shadow: 0 0 0 2px var(--ts-color-surface), 0 0 0 4px var(--swatch);
}

.more-hero-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  min-height: 86px;
  padding: 13px;
  border: 1px solid var(--ts-color-border);
  border-radius: 20px;
  background: var(--ts-color-surface);
  transition: transform 180ms ease;
}
.more-hero-card:active { transform: scale(.98); }
.more-hero-card--globe {
  background:
    radial-gradient(ellipse at 100% 0%, rgba(var(--theme-rgb), .15), transparent 65%),
    var(--ts-color-surface);
}
.more-hero-card--swipe {
  background:
    radial-gradient(ellipse at 100% 100%, rgba(var(--theme-rgb), .13), transparent 65%),
    var(--ts-color-surface);
}

.more-sheet-link {
  border: 1px solid var(--ts-color-border);
  background: color-mix(in srgb, var(--ts-color-surface) 82%, transparent);
  color: var(--ts-color-text);
}
.more-sheet-link:active { transform: scale(.96); }
.more-sheet-icon {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 10px;
  background: var(--ts-color-surface-muted);
  color: var(--ts-color-text-secondary);
  transition: background-color 160ms ease, color 160ms ease;
}
.more-sheet-link.is-current,
.more-sheet-link.router-link-exact-active {
  border-color: rgba(var(--theme-rgb), .32);
  background: var(--ts-journal-active);
  color: var(--ts-journal-accent-text);
}
.more-sheet-link.is-current .more-sheet-icon,
.more-sheet-link.router-link-exact-active .more-sheet-icon {
  background: rgba(var(--theme-rgb), .16);
  color: var(--ts-journal-accent-text);
}
.more-sheet .more-sheet-link {
  animation: ts-rise 380ms var(--ts-ease-enter) backwards;
}
.more-sheet .more-sheet-link:nth-child(1) { animation-delay: 30ms; }
.more-sheet .more-sheet-link:nth-child(2) { animation-delay: 55ms; }
.more-sheet .more-sheet-link:nth-child(3) { animation-delay: 80ms; }
.more-sheet .more-sheet-link:nth-child(4) { animation-delay: 105ms; }
.more-sheet .more-sheet-link:nth-child(5) { animation-delay: 130ms; }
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
