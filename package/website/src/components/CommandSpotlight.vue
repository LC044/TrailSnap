<template>
  <Teleport to="body">
    <Transition name="spotlight-fade">
      <div
        v-if="uiStore.spotlightOpen"
        class="lm-spotlight-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="寻影指令台"
        @mousedown.self="close"
      >
        <div class="lm-spotlight-panel" @keydown="onPanelKeydown">
          <!-- 顶部光学透镜输入栏 -->
          <div class="lm-spotlight-bar">
            <span class="lm-spotlight-lens" aria-hidden="true">
              <Sparkles v-if="query.trim()" class="h-[18px] w-[18px] text-[var(--ts-journal-focus)]" />
              <Search v-else class="h-[18px] w-[18px]" />
            </span>
            <input
              ref="inputRef"
              v-model="query"
              type="text"
              autocomplete="off"
              spellcheck="false"
              placeholder="描述画面、搜索人物地点，或输入页面指令…"
              aria-label="寻影指令台输入"
              class="lm-spotlight-input"
              @input="onQueryInput"
            />
            <button
              v-if="query"
              type="button"
              class="lm-spotlight-clear"
              aria-label="清空输入"
              @click="clearQuery"
            >
              <X class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              class="lm-spotlight-image-btn"
              title="以图搜图"
              aria-label="以图搜图"
              @click="go('/search/image')"
            >
              <Images class="h-4 w-4" />
              <span>以图搜图</span>
            </button>
            <kbd class="lm-kbd hidden sm:inline-flex" @click="close">ESC</kbd>
          </div>

          <!-- 主体结果与灵感面板 -->
          <div ref="listRef" class="lm-spotlight-body">
            <!-- 无输入时：诗意灵感词 -->
            <section v-if="!query.trim()" class="lm-spotlight-section">
              <div class="lm-spotlight-heading">
                <Sparkles class="h-3.5 w-3.5 text-[var(--ts-journal-focus)]" />
                <span>语义寻影 · 描述记忆里的光影</span>
              </div>
              <div class="lm-spotlight-chips">
                <button
                  v-for="prompt in visualPrompts"
                  :key="prompt"
                  type="button"
                  class="lm-spotlight-chip"
                  @click="runSemanticSearch(prompt)"
                >
                  <span>{{ prompt }}</span>
                  <ArrowUpRight class="h-3 w-3 opacity-60" />
                </button>
              </div>
            </section>

            <!-- 统一可键盘上下选择的条目列表 -->
            <section class="lm-spotlight-section">
              <div class="lm-spotlight-heading">
                <span>{{ query.trim() ? '匹配结果与智能检索' : '工作台直达 · Studio Destinations' }}</span>
                <span class="lm-mono text-[10px] opacity-65">{{ flatEntries.length }} 项</span>
              </div>

              <div v-if="flatEntries.length" class="lm-spotlight-list" role="listbox">
                <button
                  v-for="(entry, idx) in flatEntries"
                  :key="entry.key"
                  type="button"
                  role="option"
                  :aria-selected="idx === activeIndex"
                  class="lm-spotlight-row"
                  :class="{ 'is-active': idx === activeIndex }"
                  @mouseenter="activeIndex = idx"
                  @click="entry.run()"
                >
                  <span class="lm-spotlight-icon" :class="{ 'is-accent': entry.accent }">
                    <component :is="entry.icon" class="h-4 w-4" />
                  </span>
                  <span class="lm-spotlight-copy">
                    <span class="lm-spotlight-title">{{ entry.title }}</span>
                    <span v-if="entry.subtitle" class="lm-spotlight-sub">{{ entry.subtitle }}</span>
                  </span>
                  <span v-if="entry.badge" class="lm-spotlight-badge">{{ entry.badge }}</span>
                  <CornerDownLeft v-if="idx === activeIndex" class="lm-spotlight-enter h-3.5 w-3.5" />
                </button>
              </div>
            </section>
          </div>

          <!-- 底部暗房与色彩实时调光台 -->
          <footer class="lm-spotlight-footer">
            <div class="lm-spotlight-atmosphere">
              <span class="lm-spotlight-foot-label">显影氛围</span>
              <div class="lm-atmosphere-pills" role="group" aria-label="切换明暗与纸张皮肤">
                <button
                  type="button"
                  class="lm-atmo-btn"
                  :class="{ 'is-active': !isDarkMode && currentSkin === 'classic' }"
                  @click="applyAtmosphere('light', 'classic')"
                >
                  <Sun class="h-3.5 w-3.5" /><span>经典灰白</span>
                </button>
                <button
                  type="button"
                  class="lm-atmo-btn"
                  :class="{ 'is-active': !isDarkMode && currentSkin === 'warm' }"
                  @click="applyAtmosphere('light', 'warm')"
                >
                  <BookOpen class="h-3.5 w-3.5" /><span>暖调银盐</span>
                </button>
                <button
                  type="button"
                  class="lm-atmo-btn"
                  :class="{ 'is-active': isDarkMode }"
                  @click="applyAtmosphere('dark', currentSkin)"
                >
                  <Moon class="h-3.5 w-3.5" /><span>曜石暗房</span>
                </button>
              </div>
            </div>

            <div class="lm-spotlight-swatches" role="group" aria-label="主题色彩">
              <button
                v-for="color in themeColors"
                :key="color.name"
                type="button"
                class="lm-swatch-dot"
                :class="{ 'is-active': currentTheme.name === color.name }"
                :style="{ '--swatch': color.primary }"
                :title="color.label"
                :aria-label="`切换主题色：${color.label}`"
                @click="setTheme(color)"
              />
            </div>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { useRouter } from 'vue-router'
import { useDebounceFn } from '@vueuse/core'
import {
  ArrowUpRight,
  BookHeart,
  BookOpen,
  Bot,
  Calendar,
  Compass,
  CornerDownLeft,
  FileText,
  Film,
  Folder,
  Home,
  Image as ImageIcon,
  Images,
  Layers,
  MapPin,
  Moon,
  Mountain,
  Plus,
  Search,
  Settings,
  Sparkles,
  Sun,
  Tag,
  Ticket,
  Type,
  User,
  Users,
  Wrench,
  X,
} from 'lucide-vue-next'
import { useUiStore } from '@/stores/uiStore'
import { useUploadStore } from '@/stores/uploadCenterStore'
import { useSearchStore } from '@/stores/searchStore'
import { useUserStore } from '@/stores/user'
import { injectTheme, type ThemeMode, type ThemeSkin } from '@/composables/useTheme'
import searchService, { type SearchSuggestion } from '@/api/search'
import { parseDateRange } from '@/utils/date'
import { useOverlayStack } from '@/composables/useOverlayStack'

interface SpotlightEntry {
  key: string
  title: string
  subtitle?: string
  badge?: string
  icon: Component
  accent?: boolean
  run: () => void
}

const router = useRouter()
const uiStore = useUiStore()
const uploadStore = useUploadStore()
const searchStore = useSearchStore()
const userStore = useUserStore()
const { isDarkMode, currentSkin, currentTheme, themeColors, setMode, setSkin, setTheme } = injectTheme()

const query = ref('')
const suggestions = ref<SearchSuggestion[]>([])
const activeIndex = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)
const listRef = ref<HTMLElement | null>(null)

const isOpen = computed({
  get: () => uiStore.spotlightOpen,
  set: (v) => uiStore.setSpotlightOpen(v),
})

const close = () => {
  uiStore.closeSpotlight()
}

useOverlayStack(isOpen, close)

const visualPrompts = ['海边金色日落', '雨夜街角霓虹', '猫咪打盹', '雪山与湖泊', '旅途车窗外', '烟花夜空']

const studioDestinations: Array<{ key: string; title: string; subtitle: string; badge: string; href?: string; action?: () => void; icon: Component; keywords: string }> = [
  { key: 'upload', title: '导入新影像', subtitle: '上传本地照片与实况视频至馆藏', badge: '动作', icon: Plus, keywords: 'upload import 上传 导入 添加', action: () => { close(); uploadStore.open() } },
  { key: 'ai', title: '唤醒 AI 助手', subtitle: '对话式整理旅行、体检相册或寻找记忆', badge: 'AI', icon: Bot, keywords: 'ai agent assistant 助手 智能 对话', action: () => { close(); uiStore.openAgent() } },
  { key: 'home', title: '影像手记 · 首页', subtitle: '那年今日、精选展映与馆藏脉搏', badge: '视图', href: '/', icon: Home, keywords: 'home 首页 手记' },
  { key: 'photos', title: '光影长卷 · 全部照片', subtitle: '年月日时间透镜、瀑布流与朋友圈模式', badge: '图库', href: '/photos', icon: ImageIcon, keywords: 'photos gallery 照片 图库 时间轴' },
  { key: 'albums', title: '典藏画册 · 相册书架', subtitle: '智能相册、条件相册与个人影集', badge: '图库', href: '/album', icon: Images, keywords: 'album 相册 画册 影集' },
  { key: 'footprint', title: '3D 足迹地球 · 漫游地图', subtitle: '旋转地球重温走过的每一座城市', badge: '探索', href: '/footprint', icon: Compass, keywords: 'map globe footprint 足迹 地图 地球 城市' },
  { key: 'people', title: '人物面孔 · 时光线', subtitle: '按亲友面孔与同行合影重温岁月', badge: '探索', href: '/album/people', icon: Users, keywords: 'people face 人物 人脸 合影' },
  { key: 'memories', title: '拾光记忆与人生章节', subtitle: '被串联起来的旅行故事与日记书架', badge: '探索', href: '/memories', icon: BookHeart, keywords: 'memory chapter 回忆 记忆 章节 日记' },
  { key: 'daily-frame', title: '一日一帧 · 胶片日历', subtitle: '每天留下一格底片，连缀成年度短片', badge: '创作', href: '/daily-frame', icon: Film, keywords: 'daily frame film 一日一帧 电影 日历' },
  { key: 'moon', title: '月迹 · 阴晴圆缺', subtitle: '收集不同月相之夜拍下的月光', badge: '探索', href: '/moon', icon: Moon, keywords: 'moon 月亮 月迹 月相' },
  { key: 'ticket', title: '旅程票夹 · 车票与登机牌', subtitle: '珍藏每一次出发与抵达的纸质凭据', badge: '旅程', href: '/ticket', icon: Ticket, keywords: 'ticket train flight 票夹 车票 机票' },
  { key: 'swipe', title: '断舍离 · 卡片闪筛', subtitle: '沉浸式左右滑动，轻快清理冗余照片', badge: '整理', href: '/swipe-filter', icon: Layers, keywords: 'swipe clean 断舍离 筛选 清理' },
  { key: 'toolbox', title: '暗房工坊 · 工具箱', subtitle: '查重、相似比对、批量重命名与目录整理', badge: '工具', href: '/toolbox', icon: Wrench, keywords: 'toolbox duplicate rename 工具箱 整理 去重' },
  { key: 'settings', title: '偏好与系统设置', subtitle: '外观、外部图库、AI 模型与存储管理', badge: '系统', href: '/settings', icon: Settings, keywords: 'settings config 设置 外观 模型' },
]

function go(path: string) {
  close()
  void router.push(path)
}

function runSemanticSearch(text: string) {
  const q = text.trim()
  if (!q) return
  searchStore.remember(q)
  close()
  const dateRange = parseDateRange(q)
  if (dateRange) {
    void router.push({ path: '/search', query: { q, type: 'date' } })
  } else {
    void router.push({ path: '/search', query: { q } })
  }
}

function runAgentSearch(text: string) {
  const q = text.trim()
  if (!q) return
  searchStore.remember(q)
  close()
  uiStore.openAgentWithPrompt(q, true, 'search')
}

function applyAtmosphere(mode: ThemeMode, skin: ThemeSkin) {
  setMode(mode)
  setSkin(skin)
}

const getSuggestionIcon = (type: string): Component => {
  const map: Record<string, Component> = {
    person: User,
    location: MapPin,
    ocr: Type,
    album: Images,
    folder: Folder,
    filename: FileText,
    tag: Tag,
    scene: Mountain,
    date: Calendar,
  }
  return map[type] || Search
}

const getSuggestionBadge = (type: string): string => {
  const map: Record<string, string> = {
    person: '人物',
    location: '地点',
    ocr: '画面文字',
    album: '相册',
    folder: '目录',
    filename: '文件名',
    tag: '标签',
    scene: '景点',
    date: '日期',
  }
  return map[type] || '建议'
}

const flatEntries = computed<SpotlightEntry[]>(() => {
  const q = query.value.trim()
  const list: SpotlightEntry[] = []

  if (q) {
    list.push({
      key: `semantic-${q}`,
      title: `画面语义寻影 “${q}”`,
      subtitle: '通过视觉语义直接检索匹配的画面光影',
      badge: 'AI 视觉',
      icon: Sparkles,
      accent: true,
      run: () => runSemanticSearch(q),
    })
    list.push({
      key: `agent-${q}`,
      title: `请 AI 助手组合推理 “${q}”`,
      subtitle: '理解时间、人物、城市与场景等复合线索',
      badge: '大模型',
      icon: Bot,
      accent: true,
      run: () => runAgentSearch(q),
    })

    for (const [index, item] of suggestions.value.entries()) {
      list.push({
        key: `sug-${item.type}-${index}-${item.value}`,
        title: item.type === 'ocr' ? (item.label || item.value) : item.value,
        subtitle: item.type === 'ocr' ? '照片内识别到的文字内容' : `按${getSuggestionBadge(item.type)}精确查看`,
        badge: getSuggestionBadge(item.type),
        icon: getSuggestionIcon(item.type),
        run: () => {
          searchStore.remember(item.value)
          close()
          void router.push({ path: '/search', query: { q: item.value, type: item.type } })
        },
      })
    }

    const lower = q.toLowerCase()
    for (const dest of studioDestinations) {
      if (
        dest.title.toLowerCase().includes(lower) ||
        dest.subtitle.toLowerCase().includes(lower) ||
        dest.keywords.toLowerCase().includes(lower)
      ) {
        list.push({
          key: `dest-${dest.key}`,
          title: dest.title,
          subtitle: dest.subtitle,
          badge: dest.badge,
          icon: dest.icon,
          run: () => (dest.action ? dest.action() : go(dest.href!)),
        })
      }
    }
    return list
  }

  for (const dest of studioDestinations) {
    list.push({
      key: `dest-${dest.key}`,
      title: dest.title,
      subtitle: dest.subtitle,
      badge: dest.badge,
      icon: dest.icon,
      accent: dest.key === 'upload' || dest.key === 'ai',
      run: () => (dest.action ? dest.action() : go(dest.href!)),
    })
  }
  return list
})

const fetchSuggestions = useDebounceFn(async (raw: string) => {
  const q = raw.trim()
  if (!q || !userStore.token) {
    suggestions.value = []
    return
  }
  try {
    const res = await searchService.getSuggestions(q)
    if (query.value.trim() !== q) return
    const processed: SearchSuggestion[] = []
    let hasOcr = false
    for (const item of res) {
      if (item.type === 'ocr') hasOcr = true
      else processed.push(item)
    }
    if (hasOcr) {
      processed.push({ type: 'ocr', value: q, label: `图片包含文字：“${q}”` } as SearchSuggestion)
    }
    const dateRange = parseDateRange(q)
    if (dateRange) {
      processed.unshift({ type: 'date', value: q, label: `日期范围：${dateRange.label}` } as SearchSuggestion)
    }
    suggestions.value = processed.slice(0, 6)
  } catch {
    suggestions.value = []
  }
}, 220)

function onQueryInput() {
  activeIndex.value = 0
  void fetchSuggestions(query.value)
}

function clearQuery() {
  query.value = ''
  suggestions.value = []
  activeIndex.value = 0
  inputRef.value?.focus()
}

function onPanelKeydown(event: KeyboardEvent) {
  const total = flatEntries.value.length
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  if (!total) return
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value + 1) % total
    scrollActiveIntoView()
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value - 1 + total) % total
    scrollActiveIntoView()
  } else if (event.key === 'Enter') {
    event.preventDefault()
    flatEntries.value[activeIndex.value]?.run()
  }
}

function scrollActiveIntoView() {
  void nextTick(() => {
    const activeEl = listRef.value?.querySelector<HTMLElement>('.lm-spotlight-row.is-active')
    activeEl?.scrollIntoView({ block: 'nearest' })
  })
}

function onGlobalKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    if (!userStore.token) return
    event.preventDefault()
    uiStore.toggleSpotlight()
  }
}

watch(
  () => uiStore.spotlightOpen,
  (open) => {
    if (open) {
      activeIndex.value = 0
      if (userStore.token) {
        void searchService.warmupSearch()
      }
      void nextTick(() => inputRef.value?.focus())
    } else {
      query.value = ''
      suggestions.value = []
    }
  },
)

onMounted(() => {
  window.addEventListener('keydown', onGlobalKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
})
</script>

<style scoped>
.lm-spotlight-backdrop {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: clamp(48px, 11vh, 112px) 16px 24px;
  background: var(--ts-color-overlay);
  -webkit-backdrop-filter: blur(14px) saturate(140%);
  backdrop-filter: blur(14px) saturate(140%);
}

.lm-spotlight-panel {
  position: relative;
  display: flex;
  width: min(660px, 100%);
  max-height: min(640px, calc(100dvh - 80px));
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--ts-glass-border);
  border-radius: 26px;
  background: var(--ts-glass-panel);
  color: var(--ts-color-text);
  box-shadow: var(--ts-shadow-floating);
  -webkit-backdrop-filter: blur(28px) saturate(175%);
  backdrop-filter: blur(28px) saturate(175%);
}

.lm-spotlight-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--ts-color-divider);
}

.lm-spotlight-lens {
  display: grid;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 10px;
  background: rgba(var(--theme-rgb), .1);
  color: var(--ts-journal-accent-text);
}

.lm-spotlight-input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--ts-color-text);
  font-size: 16px;
  font-weight: 500;
  outline: none;
}
.lm-spotlight-input::placeholder {
  color: var(--ts-color-text-tertiary);
}

.lm-spotlight-clear {
  display: grid;
  width: 26px;
  height: 26px;
  place-items: center;
  border-radius: 999px;
  background: var(--ts-color-surface-muted);
  color: var(--ts-color-text-secondary);
  transition: color 150ms ease, background-color 150ms ease;
}
.lm-spotlight-clear:hover {
  color: var(--ts-color-text);
}

.lm-spotlight-image-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 11px;
  border: 1px solid var(--ts-color-border);
  border-radius: 999px;
  background: var(--ts-color-surface);
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  transition: border-color 160ms ease, color 160ms ease, transform 140ms ease;
}
.lm-spotlight-image-btn:hover {
  border-color: var(--ts-journal-focus);
  color: var(--ts-color-text);
}
.lm-spotlight-image-btn:active {
  transform: scale(.97);
}

.lm-spotlight-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 12px 12px 14px;
}

.lm-spotlight-section + .lm-spotlight-section {
  margin-top: 14px;
}

.lm-spotlight-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 8px 8px;
  color: var(--ts-color-text-tertiary);
  font-size: 11px;
  font-weight: 650;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.lm-spotlight-heading > :first-child {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.lm-spotlight-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding: 0 6px 4px;
}

.lm-spotlight-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--ts-color-border);
  border-radius: 999px;
  background: color-mix(in srgb, var(--ts-color-surface) 78%, transparent);
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 550;
  transition: all 160ms ease;
}
.lm-spotlight-chip:hover {
  border-color: rgba(var(--theme-rgb), .42);
  background: var(--ts-journal-active);
  color: var(--ts-journal-accent-text);
  transform: translateY(-1px);
}

.lm-spotlight-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.lm-spotlight-row {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 9px 10px;
  border-radius: 14px;
  text-align: left;
  transition: background-color 120ms ease;
}
.lm-spotlight-row.is-active {
  background: var(--ts-journal-active);
}

.lm-spotlight-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 10px;
  background: var(--ts-color-surface-muted);
  color: var(--ts-color-text-secondary);
  transition: transform 200ms var(--ts-ease-spring), background-color 150ms ease, color 150ms ease;
}
.lm-spotlight-icon.is-accent,
.lm-spotlight-row.is-active .lm-spotlight-icon {
  background: rgba(var(--theme-rgb), .16);
  color: var(--ts-journal-accent-text);
}
.lm-spotlight-row.is-active .lm-spotlight-icon {
  transform: scale(1.05);
}

.lm-spotlight-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 1px;
}
.lm-spotlight-title {
  overflow: hidden;
  color: var(--ts-color-text);
  font-size: 13.5px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lm-spotlight-sub {
  overflow: hidden;
  color: var(--ts-color-text-secondary);
  font-size: 11.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lm-spotlight-badge {
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--ts-color-surface-muted);
  color: var(--ts-color-text-tertiary);
  font-size: 10.5px;
  font-weight: 600;
}

.lm-spotlight-enter {
  flex-shrink: 0;
  color: var(--ts-journal-focus);
}

.lm-spotlight-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 10px 16px;
  border-top: 1px solid var(--ts-color-divider);
  background: color-mix(in srgb, var(--ts-color-surface-muted) 55%, transparent);
}

.lm-spotlight-atmosphere {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lm-spotlight-foot-label {
  color: var(--ts-color-text-tertiary);
  font-size: 11px;
  font-weight: 600;
}

.lm-atmosphere-pills {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--ts-color-border);
  border-radius: 999px;
  background: var(--ts-color-surface);
}

.lm-atmo-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  color: var(--ts-color-text-secondary);
  font-size: 11.5px;
  font-weight: 600;
  transition: all 160ms ease;
}
.lm-atmo-btn.is-active {
  background: var(--ts-journal-active);
  color: var(--ts-journal-accent-text);
}

.lm-spotlight-swatches {
  display: flex;
  align-items: center;
  gap: 7px;
}

.lm-swatch-dot {
  width: 18px;
  height: 18px;
  border-radius: 999px;
  background: var(--swatch);
  box-shadow: inset 0 0 0 1px rgb(0 0 0 / 12%);
  transition: transform 200ms var(--ts-ease-spring), box-shadow 160ms ease;
}
.lm-swatch-dot:hover {
  transform: scale(1.15);
}
.lm-swatch-dot.is-active {
  transform: scale(1.18);
  box-shadow: 0 0 0 2px var(--ts-color-surface), 0 0 0 4px var(--swatch);
}

.spotlight-fade-enter-active {
  transition: opacity 200ms ease;
}
.spotlight-fade-leave-active {
  transition: opacity 150ms ease;
}
.spotlight-fade-enter-from,
.spotlight-fade-leave-to {
  opacity: 0;
}
.spotlight-fade-enter-active .lm-spotlight-panel {
  transition: transform 260ms var(--ts-ease-spring), opacity 200ms ease;
}
.spotlight-fade-leave-active .lm-spotlight-panel {
  transition: transform 150ms ease, opacity 150ms ease;
}
.spotlight-fade-enter-from .lm-spotlight-panel {
  opacity: 0;
  transform: translateY(-12px) scale(.97);
}
.spotlight-fade-leave-to .lm-spotlight-panel {
  opacity: 0;
  transform: translateY(-6px) scale(.985);
}

@media (max-width: 639px) {
  .lm-spotlight-backdrop {
    padding: calc(16px + var(--ts-safe-area-top)) 10px 16px;
  }
  .lm-spotlight-image-btn span {
    display: none;
  }
  .lm-spotlight-image-btn {
    padding: 0 8px;
  }
}
</style>
