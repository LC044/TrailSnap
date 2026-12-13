<template>
  <div ref="shellScrollRef" class="settings-shell relative ts-page-background h-full min-h-0 overflow-hidden md:h-auto md:min-h-full md:overflow-visible">
    <div class="settings-workspace mx-auto flex h-full min-h-0 w-full flex-col md:h-auto md:max-w-screen-2xl md:px-[var(--ts-page-gutter)]">
      <header class="settings-masthead journal-index-header hidden md:flex items-center justify-between gap-6">
        <div class="flex min-w-0 items-baseline gap-3">
          <h1 class="journal-page-title">设置</h1>
          <p class="ts-muted hidden truncate text-xs lg:inline-block">管理个人偏好、图库目录、识别模型与系统维护</p>
        </div>
        <div class="w-64 lg:w-72 shrink-0">
          <el-input
            v-model="search"
            class="settings-search-input"
            placeholder="搜索设置，如原图、扫描"
            clearable
            aria-label="搜索设置"
          >
            <template #prefix>
              <Search class="h-4 w-4 text-gray-400 dark:text-gray-500" />
            </template>
          </el-input>
        </div>
      </header>

      <div class="flex flex-1 min-h-0 md:flex-none md:items-start md:gap-7 lg:gap-9 md:py-6">
        <aside class="ts-settings-nav hidden md:block md:w-52 lg:w-56 shrink-0 md:sticky md:top-6 md:self-start md:max-h-[calc(100dvh-3rem)] md:overflow-y-auto ts-scrollbar-hidden">
          <p v-if="!menuGroups.length" class="settings-search-empty" role="status">没有匹配的设置</p>
          <nav v-else aria-label="设置分类" class="space-y-5 pr-1">
            <section v-for="group in menuGroups" :key="group.label">
              <h2 class="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-gray-400 dark:text-gray-500">{{ group.label }}</h2>
              <div class="settings-index-group">
                <button
                  v-for="item in group.items"
                  :key="item.key"
                  :data-tab="item.key"
                  type="button"
                  class="settings-index-row"
                  :aria-current="activeTab === item.key ? 'page' : undefined"
                  @click="selectItem(item.key)"
                >
                  <span class="settings-index-icon flex h-7 w-7 shrink-0 items-center justify-center rounded-lg">
                    <component :is="item.icon" class="h-[18px] w-[18px]" />
                  </span>
                  <span class="min-w-0 flex-1 truncate text-sm">{{ item.label }}</span>
                </button>
              </div>
            </section>
          </nav>
        </aside>

        <div v-if="!activeTab" class="min-w-0 flex-1 overflow-y-auto px-[var(--ts-page-gutter)] pb-8 md:hidden">
          <header class="journal-index-header mb-4"><h1 class="journal-page-title">设置</h1></header>
          <button
            type="button"
            v-if="!search.trim()"
            data-tab="profile"
            class="mb-6 flex w-full items-center gap-3 ts-surface p-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 dark:ring-offset-gray-900"
            @click="selectItem('profile')"
          >
            <img v-if="userStore.userInfo?.avatar" :src="toServerUrl(userStore.userInfo.avatar)" alt="" class="h-14 w-14 rounded-full object-cover" />
            <span v-else class="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-primary-100 text-xl font-semibold text-primary-700 dark:bg-primary-900/40 dark:text-primary-300">{{ accountInitial }}</span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-lg font-semibold">{{ accountName }}</span>
              <span class="mt-0.5 block truncate text-sm text-gray-500 dark:text-gray-400">账号、头像与个人信息</span>
            </span>
            <ChevronRight class="h-5 w-5 text-gray-300 dark:text-gray-600" />
          </button>

          <el-input v-model="search" class="mb-4" placeholder="搜索设置" clearable aria-label="搜索设置" />
          <p v-if="!mobileMenuGroups.length" class="settings-search-empty" role="status">没有匹配的设置</p>
          <div v-else class="space-y-6 ts-bottom-safe">
            <section v-for="group in mobileMenuGroups" :key="group.label">
              <h2 class="mb-2 px-3 text-[13px] font-medium text-gray-500 dark:text-gray-400">{{ group.label }}</h2>
              <div class="ts-surface overflow-hidden">
                <button
                  v-for="(item, index) in group.items"
                  :key="item.key"
                  :data-tab="item.key"
                  type="button"
                  class="flex min-h-14 w-full items-center gap-3 px-4 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary-500"
                  :class="index > 0 ? 'border-t border-gray-100 dark:border-gray-700' : ''"
                  @click="selectItem(item.key)"
                >
                  <span class="flex h-8 w-8 shrink-0 items-center justify-center"><component :is="item.icon" class="h-5 w-5" /></span>
                  <span class="min-w-0 flex-1">
                    <span class="block text-[15px] font-medium">{{ item.label }}</span>
                    <span class="mt-0.5 block truncate text-xs text-gray-500 dark:text-gray-400">{{ item.description }}</span>
                  </span>
                  <ChevronRight class="h-4 w-4 shrink-0 text-gray-300 dark:text-gray-600" />
                </button>
              </div>
            </section>
          </div>
        </div>

        <main v-else ref="contentRef" class="min-w-0 flex-1 overflow-y-auto md:overflow-visible">
          <ScrollGlassHeader v-if="isNarrow && activeTab !== 'mobile-backup'" class="flex min-h-[var(--ts-header-height)] items-center px-[var(--ts-page-gutter)]">
            <BackButton label="返回设置" @click="goBack" />
            <h1 class="min-w-0 flex-1 truncate px-2 text-center text-[17px] font-semibold">{{ activeItem?.label }}</h1>
            <div id="ts-mobile-page-actions" class="ml-auto flex shrink-0 items-center justify-end gap-2"></div>
          </ScrollGlassHeader>
          <div class="w-full ts-page-inset ts-page-content settings-page-content ts-bottom-safe md:max-w-5xl md:px-0 md:pt-0">
            <Transition :name="transitionName" mode="out-in">
              <MobileBackup v-if="activeTab === 'mobile-backup'" :key="activeTab" hosted @request-settings-back="goBack" />
              <BasicSettings v-else-if="['basic', 'map', 'captions', 'maintenance'].includes(activeTab)" :key="activeTab" :category="activeTab === 'basic' ? 'preferences' : activeTab" /><AIModelManagement v-else-if="activeTab === 'recognition' || activeTab === 'ai-models'" :key="activeTab" :group="activeTab === 'ai-models' ? 'llm' : 'local'" /><component :is="currentComponent" v-else :key="activeTab" />
            </Transition>
          </div>
        </main>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { resolveSettingsTab } from '@/config/settingsNavigation'
import BackButton from '@/components/ui/BackButton.vue'
import ScrollGlassHeader from '@/components/ui/ScrollGlassHeader.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Activity, ChevronRight, CloudUpload, FolderOpen, HardDrive, Info, KeyRound, ListChecks, MapPin, MessageSquare, Palette, ScanFace, Search, Smartphone, Sparkles, UserCircle, UsersRound, Wrench } from 'lucide-vue-next'
import UserManagement from './settings/UserManagement.vue'
import ProfileSettings from './settings/ProfileSettings.vue'
import TaskManagement from './settings/TaskManagement.vue'
import BasicSettings from './settings/BasicSettings.vue'
import ExternalGallery from './settings/ExternalGallery.vue'
import PerformanceTest from './settings/PerformanceTest.vue'
import Tokens from './settings/Tokens.vue'
import AboutPage from './settings/AboutPage.vue'
import FeedbackPage from './settings/FeedbackPage.vue'
import DesktopDataDirectory from './settings/DesktopDataDirectory.vue'
import AIModelManagement from './settings/AIModelManagement.vue'
import MobileBackup from './settings/MobileBackup.vue'
import MobileAppConnection from './settings/MobileAppConnection.vue'
import { isMobileApp, isTauriApp, toServerUrl } from '@/config/server'
import { useUserStore } from '@/stores/user'

type MenuItem = { key: string; label: string; description: string; icon: typeof UserCircle; superuserOnly?: boolean; desktopOnly?: boolean; mobileOnly?: boolean; hideInMobileApp?: boolean }
const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const isNarrow = ref(typeof window !== 'undefined' && window.matchMedia('(max-width: 767px)').matches)
const activeTab = ref<string | null>(isNarrow.value ? null : 'profile')
const transitionName = ref<'settings-forward' | 'settings-back' | 'settings-none'>('settings-none')
const shellScrollRef = ref<HTMLElement | null>(null)
const contentRef = ref<HTMLElement | null>(null)

const baseGroups: Array<{ label: string; items: MenuItem[] }> = [
{ label: '我的设置', items: [
{ key: 'profile', label: '个人资料', description: '头像、昵称与账号信息', icon: UserCircle },
{ key: 'basic', label: '外观与浏览', description: '主题、明暗模式与原图加载', icon: Palette },
{ key: 'tokens', label: '外部工具授权', description: '管理工具访问当前账号的令牌', icon: KeyRound },
] },
{ label: '照片与图库', items: [
{ key: 'external', label: '照片文件夹', description: '添加目录、自动监控与定时扫描', icon: FolderOpen },
{ key: 'mobile-app', label: '连接手机 App', description: '下载 App 并连接服务器', icon: Smartphone, hideInMobileApp: true },
{ key: 'mobile-backup', label: '手机备份', description: '进度与自动备份', icon: CloudUpload, mobileOnly: true },
{ key: 'data-directory', label: '照片与数据位置', description: '保存位置、备份与找回照片', icon: HardDrive, desktopOnly: true },
{ key: 'map', label: '地图与地点', description: '地点解析与离线城市数据', icon: MapPin },
] },
{ label: '智能功能', items: [
{ key: 'recognition', label: '本地识别模型', description: 'AI 服务地址、识别模型与人脸参数', icon: ScanFace },
{ key: 'ai-models', label: '大模型与文案', description: '模型连接、提示词与自动文案', icon: Sparkles },
] },
{ label: '管理与维护', items: [
{ key: 'user', label: '成员与注册', description: '管理成员、权限与开放注册', icon: UsersRound, superuserOnly: true },
{ key: 'tasks', label: '后台任务', description: '处理进度、重试与性能模式', icon: ListChecks },
{ key: 'maintenance', label: '高级维护', description: '索引修复、性能测试与配置迁移', icon: Wrench },
] },
{ label: '帮助与关于', items: [
{ key: 'feedback', label: '帮助与反馈', description: '提交需求、反馈问题并跟进', icon: MessageSquare },
{ key: 'about', label: '关于行影集', description: '版本、更新与开源信息', icon: Info },
] },
]
const requestedKey = computed(() => resolveSettingsTab(route.hash, route.query.tab))
const isAvailable = (item: MenuItem) => (!item.superuserOnly || userStore.userInfo?.is_superuser)
  && (!item.desktopOnly || isTauriApp() || requestedKey.value === item.key)
  && (!item.mobileOnly || isMobileApp() || requestedKey.value === item.key)
  && (!item.hideInMobileApp || !isMobileApp())
const search = ref('')
const menuGroups = computed(() => baseGroups.map(group => ({ ...group, items: group.items.filter(item => isAvailable(item) && `${item.label} ${item.description}`.includes(search.value.trim())) })).filter(group => group.items.length))
const mobileMenuGroups = computed(() => menuGroups.value.map(group => ({ ...group, items: group.items.filter(item => search.value.trim() || item.key !== 'profile') })).filter(group => group.items.length))
const allItems = computed(() => [...baseGroups.flatMap(group => group.items), { key: 'performance', label: '性能测试', description: '', icon: Activity }].filter(isAvailable))
const activeItem = computed(() => allItems.value.find(item => item.key === activeTab.value))
const tabComponents: Record<string, typeof ProfileSettings> = {
  profile: ProfileSettings, 'mobile-app': MobileAppConnection, user: UserManagement, tasks: TaskManagement,
  basic: BasicSettings, 'data-directory': DesktopDataDirectory, 'ai-models': AIModelManagement, external: ExternalGallery,
  'mobile-backup': MobileBackup, performance: PerformanceTest, tokens: Tokens, about: AboutPage, feedback: FeedbackPage,
}
const currentComponent = computed(() => tabComponents[activeTab.value || 'profile'] ?? ProfileSettings)
const accountName = computed(() => userStore.userInfo?.nickname || userStore.userInfo?.username || '我的账号')
const accountInitial = computed(() => accountName.value.trim().charAt(0).toUpperCase() || '我')

const selectItem = (key: string) => {
  if (!allItems.value.some(item => item.key === key)) return
  transitionName.value = isNarrow.value ? 'settings-forward' : 'settings-none'
  activeTab.value = key
  void (isNarrow.value ? router.push({ path: '/settings', hash: `#${key}` }) : router.replace({ path: '/settings', hash: `#${key}` }))
  contentRef.value?.scrollTo({ top: 0 })
  shellScrollRef.value?.closest('.ts-main-scroll')?.scrollTo({ top: 0 })
}
const goBack = () => { transitionName.value = 'settings-back'; activeTab.value = null; void router.replace({ path: '/settings' }) }
const syncViewport = () => {
  const next = window.matchMedia('(max-width: 767px)').matches
  if (next === isNarrow.value) return
  isNarrow.value = next
  if (!next && !activeTab.value) activeTab.value = requestedKey.value || 'profile'
  if (next && !requestedKey.value) activeTab.value = null
}
watch(() => [route.hash, route.query.tab, allItems.value.length], () => {
  const key = requestedKey.value
  if (key && allItems.value.some(item => item.key === key)) { transitionName.value = 'settings-none'; activeTab.value = key }
  else if (!isNarrow.value && !activeTab.value) activeTab.value = 'profile'
  else if (isNarrow.value && !key) activeTab.value = null
}, { immediate: true })
watch(allItems, items => { if (activeTab.value && !items.some(item => item.key === activeTab.value)) activeTab.value = isNarrow.value ? null : 'profile' })
onMounted(() => window.addEventListener('resize', syncViewport))
onBeforeUnmount(() => window.removeEventListener('resize', syncViewport))
</script>

<style scoped>
.ts-settings-nav { background: transparent; }
.settings-index-group { display: grid; gap: 3px; }
.settings-index-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 40px;
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: 12px;
  color: var(--ts-color-text-secondary);
  font-weight: 500;
  text-align: left;
  transition: background-color 160ms ease, color 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
}
.settings-index-row:hover {
  background: color-mix(in srgb, var(--ts-color-surface) 65%, var(--ts-color-surface-muted));
  color: var(--ts-color-text);
}
.settings-index-row[aria-current="page"] {
  background: var(--ts-color-surface);
  border-color: var(--ts-color-border);
  box-shadow: var(--ts-shadow-card);
  color: var(--ts-journal-accent-text);
  font-weight: 600;
}
.settings-index-row[aria-current="page"] .settings-index-icon {
  background: var(--ts-journal-active);
  color: var(--ts-journal-focus);
}
.settings-index-row:focus-visible { outline: 2px solid var(--ts-journal-focus); outline-offset: -2px; }
.settings-search-empty { padding: 15px 10px; color: var(--ts-color-text-secondary); font-size: 13px; }

.settings-search-input :deep(.el-input__wrapper) {
  min-height: 38px;
  border-radius: 999px;
  padding-inline: 14px;
  background-color: var(--ts-color-surface);
  box-shadow: 0 0 0 1px var(--ts-color-border) inset, var(--ts-shadow-card);
}
.settings-search-input :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1.5px var(--theme-primary) inset;
}

@media (min-width: 768px) {
  .settings-workspace :deep(.ts-settings-page) {
    gap: 20px;
  }
  .settings-workspace :deep(.ts-settings-page-header) {
    padding-bottom: 2px;
  }
  .settings-workspace :deep(.ts-settings-page-header .ts-page-title) {
    font-family: var(--ts-font-sans);
    font-size: 20px;
    font-weight: 700;
    line-height: 1.3;
    letter-spacing: -0.015em;
  }
  .settings-workspace :deep(.ts-settings-page-header p) {
    margin-top: 4px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .settings-forward-enter-active, .settings-back-enter-active { transition: none !important; }
}
@media (max-width: 767px) {
  .settings-shell :deep(.ts-surface) { border: 0; border-radius: 16px; box-shadow: none; }
  .settings-shell :deep(.ts-settings-page-header > :first-child) { display: none; }
  .settings-shell :deep(.ts-settings-page-header:not(:has(.ts-settings-page-actions))) { display: none; }
  .settings-shell :deep(.ts-settings-page-header) { min-height: 0; }
  .settings-shell :deep(.ts-settings-page-actions) { width: 100%; }
  .settings-page-content { padding-top: 16px; }
  .settings-shell :deep(.ts-settings-page) { gap: 20px; }
  .settings-shell :deep(.settings-native-group) { background: transparent; overflow: visible; }
  .settings-shell :deep(.settings-native-group > header) { padding: 0 12px 8px; }
  .settings-shell :deep(.settings-native-group > header h2) { font-size: 13px; font-weight: 500; color: var(--ts-color-text-secondary); }
  .settings-shell :deep(.settings-native-group > header p) { display: none; }
  .settings-shell :deep(.settings-native-fields) { background: var(--ts-color-surface); border-radius: 16px; padding-top: 4px; }
  .settings-shell :deep(.settings-form-row + .settings-form-row) { border-top: 1px solid var(--ts-color-divider); }
  .settings-shell :deep(.settings-form-row) { min-height: 52px; }
}

/* Settings owns its inner scroll area; reserve navigation space inside it. */
.settings-page-content.ts-bottom-safe {
  padding-bottom: calc(var(--ts-tabbar-h) + var(--ts-safe-area-bottom) + var(--ts-pwa-prompt-space, 0px));
}
@media (min-width: 768px) {
  .settings-page-content.ts-bottom-safe { padding-bottom: calc(var(--ts-space-8) + var(--ts-pwa-prompt-space, 0px)); }
}

.settings-forward-enter-active, .settings-back-enter-active { transition: opacity var(--ts-motion-normal) ease, transform var(--ts-motion-page) var(--ts-ease); }
.settings-forward-enter-from { opacity: 0; transform: translateX(18px); }
.settings-back-enter-from { opacity: 0; transform: translateX(-18px); }
</style>
