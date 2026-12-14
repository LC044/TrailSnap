<template>
  <div class="ts-page-background search-page mx-auto w-full max-w-screen-2xl h-full min-h-0 flex flex-col" :class="{ 'journal-search': !embedded }">
    <header class="shrink-0 px-[var(--ts-page-gutter)] pb-3">
      <div v-if="!embedded" class="ts-browse-header flex items-end justify-between gap-3 pb-2">
        <div>
          <p class="lm-eyebrow mb-1">SEMANTIC SEARCH · 智能检索</p>
          <h1 class="journal-page-title">搜索</h1>
        </div>
        <div v-glass-refraction class="ts-liquid-glass ts-glass-toolbar" aria-label="搜索工具栏">
          <button class="ts-glass-button" aria-label="以图搜图" title="以图搜图" @click="router.push('/search/image')"><Images class="h-5 w-5" /></button>
          <button class="ts-glass-button" aria-label="AI 助手" title="AI 助手" @click="uiStore.openAgent()"><Bot class="h-5 w-5" /></button>
        </div>
      </div>
      <div class="search-lens-field relative min-w-0 mt-1">
        <input ref="searchInputRef" v-model="searchText" type="search" aria-label="搜索照片" placeholder="描述画面意境、时间、地点或人物…" class="ts-input search-input w-full rounded-full pl-11 pr-11 shadow-sm" @focus="triggerWarmup" @input="onInput" @keydown.enter.prevent.stop="handleSearch" />
        <Search class="pointer-events-none absolute left-4 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-[var(--ts-journal-focus)]" />
        <button v-if="searchText" class="ts-icon-button ts-button-ghost absolute right-1 top-1/2 -translate-y-1/2 !h-9 !w-9 !rounded-full" aria-label="清空搜索" @click="clearSearch"><X class="h-4 w-4" /></button>
      </div>
    </header>
    <!-- Suggestions Area -->
    <div class="flex-1 min-h-0 overflow-y-auto px-[var(--ts-page-gutter)] py-5">
      <div v-if="searchText" class="ts-surface flex flex-col overflow-hidden">
        <!-- Semantic Search Option -->
        <button type="button" @click="openModelSearch" class="w-full px-4 py-4 text-left flex items-center gap-3 border-b border-gray-100 dark:border-gray-800 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
          <span class="w-10 h-10 shrink-0 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center text-primary-500"><Bot class="w-5 h-5" /></span>
          <span class="flex flex-col flex-1 min-w-0">
            <span class="text-gray-900 dark:text-white font-medium">使用大模型搜索</span>
            <span class="text-xs text-gray-500 dark:text-gray-400">理解时间、地点和人物等组合条件</span>
          </span>
          <ChevronRight class="w-5 h-5 shrink-0 text-gray-300 dark:text-gray-400" />
        </button>
        <button
          type="button"
          @click="handleSearch"
          class="search-result-option"
        >
          <div class="w-10 h-10 rounded-full bg-primary-50 dark:bg-primary-900/30 flex items-center justify-center text-primary-500">
            <Sparkles class="w-5 h-5" />
          </div>
          <div class="flex flex-col flex-1">
            <span class="text-gray-900 dark:text-white font-medium break-all">搜索画面「{{ searchText }}」</span>
            <span class="text-xs text-gray-500 dark:text-gray-400">使用AI进行语义搜索</span>
          </div>
          <ChevronRight class="w-5 h-5 text-gray-300 dark:text-gray-400" />
        </button>

        <!-- Other Suggestions -->
        <button
          v-for="(item, index) in suggestions" 
          :key="index" 
          type="button"
          @click="selectSuggestion(item)"
          class="search-result-option"
        >
          <div class="w-10 h-10 rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center text-gray-500 dark:text-gray-400">
            <component :is="getIcon(item.type)" class="w-5 h-5" />
          </div>
          <div class="flex flex-col flex-1">
            <span class="text-gray-900 dark:text-white font-medium">
              {{ item.type === 'ocr' ? item.label : item.value }}
            </span>
            <span class="text-xs text-gray-500 dark:text-gray-400">{{ getLabel(item.type) }}</span>
          </div>
          <ChevronRight class="w-5 h-5 text-gray-300 dark:text-gray-400" />
        </button>
      </div>

      <div v-else class="space-y-7">
        <!-- 双模态 AI 入口高光卡 -->
        <div v-if="!embedded" class="grid grid-cols-2 gap-3">
          <button
            type="button"
            class="search-mode-card search-mode-card--image text-left"
            @click="router.push('/search/image')"
          >
            <span class="search-mode-icon"><Images class="h-5 w-5" /></span>
            <strong class="block text-sm font-bold text-[var(--ts-color-text)]">以图搜图</strong>
            <span class="block text-xs text-[var(--ts-color-text-secondary)]">上传或选一张图寻找相似画面</span>
          </button>
          <button
            type="button"
            class="search-mode-card search-mode-card--ai text-left"
            @click="uiStore.openAgent()"
          >
            <span class="search-mode-icon"><Bot class="h-5 w-5" /></span>
            <strong class="block text-sm font-bold text-[var(--ts-color-text)]">AI 助手</strong>
            <span class="block text-xs text-[var(--ts-color-text-secondary)]">用日常对话找回模糊的旅途记忆</span>
          </button>
        </div>

        <section v-if="showExamples" class="ts-surface rounded-3xl p-4">
          <div class="mb-2.5 flex items-center justify-between">
            <h2 class="flex items-center gap-1.5 text-xs font-bold tracking-wider uppercase text-[var(--ts-color-text-secondary)]">
              <Sparkles class="h-3.5 w-3.5 text-[var(--ts-journal-focus)]" />
              <span>你可以这样搜</span>
            </h2>
            <IconButton label="隐藏搜索建议" @click="showExamples = false"><X class="h-4 w-4" /></IconButton>
          </div>
          <div class="search-examples">
            <button v-for="example in examples" :key="example" type="button" @click="runExample(example)"><Sparkles aria-hidden="true" />{{ example }}</button>
          </div>
        </section>
        <section v-if="searchStore.history.length">
          <div class="mb-3 flex items-center justify-between"><h2 class="ts-section-title text-gray-900 dark:text-white">最近搜索</h2><IconButton v-if="searchStore.history.length" label="清空最近搜索" @click="searchStore.clearHistory()"><Trash2 class="h-5 w-5" /></IconButton></div>
          <div v-if="searchStore.history.length" class="flex flex-wrap gap-2"><button v-for="entry in searchStore.history" :key="entry" class="rounded-full bg-gray-200/70 px-4 py-2 text-sm text-gray-900 dark:bg-gray-800 dark:text-gray-100" @click="runExample(entry)">{{ entry }}</button></div>
        </section>
        <section v-for="group in browseGroups" :key="group.id">
          <div class="mb-3 flex items-center justify-between"><h2 class="ts-section-title text-gray-900 dark:text-white">{{ group.title }}</h2><button v-if="!embedded" class="flex min-h-11 items-center text-sm text-gray-500 dark:text-gray-400" :aria-label="`查看更多${group.title}`" @click="router.push(group.route)">更多<ChevronRight class="h-4 w-4" /></button></div>
          <div v-if="group.data?.representatives?.length" class="search-cover-strip" @scroll.passive="onGroupScroll(group.id, $event)">
            <button v-for="item in group.data.representatives" :key="item.entity_id" class="search-cover-card text-left" @click="openRepresentative(group.id, group.route, item)">
              <div class="relative aspect-square overflow-hidden rounded-3xl bg-gray-100 dark:bg-gray-800">
                <SmartAlbumCover :type="group.id" :icon="group.icon" :data="{ item_count: 1, photo_count: item.photo_count, representatives: [item] }" :alt-prefix="item.name" />
                <div class="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 to-transparent px-3 pb-3 pt-8 text-white"><p class="text-xs">{{ item.photo_count }} 张</p><p class="truncate text-sm font-medium">{{ item.name || '未命名' }}</p></div>
              </div>
            </button>
            <button v-if="group.data.representatives.length < group.data.item_count" class="search-cover-card text-sm text-primary-500" :disabled="albumStore.sectionLoading[group.id]" @click="albumStore.loadMoreSection(group.id)">{{ albumStore.sectionLoading[group.id] ? '加载中…' : albumStore.sectionErrors[group.id] ? '加载失败，点击重试' : '加载更多' }}</button>
          </div>
          <p v-else class="text-sm text-gray-500 dark:text-gray-400">{{ overviewLoading ? '正在加载…' : overviewError ? '加载失败' : '暂无内容' }}<button v-if="overviewError" class="ml-3 min-h-11 text-primary-500" @click="loadOverview">重试</button></p>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { 
  Trash2,
  Search, 
  X, 
  User, 
  MapPin, 
  Type, 
  Images, 
  Folder, 
  FileText, 
  Tag, 
  Mountain,
  Sparkles,
  ChevronRight,
  Calendar,
  Bot } from 'lucide-vue-next'
import { useDebounceFn } from '@vueuse/core'
import searchService, { type SearchSuggestion } from '@/api/search'
import { parseDateRange } from '@/utils/date'
import IconButton from '@/components/ui/IconButton.vue'
import { useUiStore } from '@/stores/uiStore'
import { useSearchStore } from '@/stores/searchStore'
import { useAlbumStore } from '@/stores/albumStore'
import type { SmartAlbumOverview, SmartAlbumRepresentative } from '@/api/album'
import SmartAlbumCover from '@/components/SmartAlbumCover.vue'

const props = defineProps<{ embedded?: boolean }>()
const emit = defineEmits<{ search: [criteria: { query: string; type?: string }] }>()
const router = useRouter()
const navigateToSearch = (query: string, type?: string, replace = false) => {
  if (props.embedded) {
    emit('search', { query, type })
    return
  }
  const destination = { path: '/search', query: { q: query, ...(type ? { type } : {}) } }
  if (replace) router.replace(destination)
  else router.push(destination)
}
const searchText = ref('')
const searchInputRef = ref<HTMLInputElement | null>(null)
const suggestions = ref<SearchSuggestion[]>([])
const uiStore = useUiStore()
const openModelSearch = () => {
  const query = searchText.value.trim()
  if (!query) return
  searchStore.remember(query)
  uiStore.openAgentWithPrompt(query, true, 'search')
  searchInputRef.value?.blur()
}
const searchStore = useSearchStore()
const albumStore = useAlbumStore()
const triggerWarmup = () => {
  void searchService.warmupSearch?.()
}
const showExamples = ref(true)
const overviewLoading = ref(false)
const overviewError = ref(false)
const examples = ['海边金色日落', '春天的花海旅行', '猫咪打盹', '冬日初雪与远山', '夜晚街头烟火']
const browseGroups = computed(() => [
  { id: 'people' as const, title: '人物', icon: User, route: '/album/people', data: albumStore.smartAlbumOverview?.people },
  { id: 'location' as const, title: '地点', icon: MapPin, route: '/album/location', data: albumStore.smartAlbumOverview?.location },
  { id: 'classification' as const, title: '智能分类', icon: Tag, route: '/album/classification', data: albumStore.smartAlbumOverview?.classification },
])
const loadOverview = async () => {
  overviewLoading.value = true
  overviewError.value = false
  try { await albumStore.fetchSmartAlbumOverview() }
  catch { overviewError.value = true }
  finally { overviewLoading.value = false }
}
onMounted(() => {
  triggerWarmup()
  void loadOverview()
})
const onGroupScroll = (id: keyof SmartAlbumOverview, event: Event) => {
  const element = event.target as HTMLElement
  if (element.scrollWidth - element.scrollLeft - element.clientWidth < 180) void albumStore.loadMoreSection(id)
}
const openRepresentative = (id: keyof SmartAlbumOverview, route: string, item: SmartAlbumRepresentative) => {
  if (props.embedded) {
    selectSuggestion({ type: id === 'people' ? 'person' : id === 'location' ? 'location' : 'tag', value: item.name, label: item.name })
    return
  }
  router.push(`${route}/${encodeURIComponent(id === 'classification' ? item.name : item.entity_id)}`)
}
const runExample = (value: string) => { searchText.value = value; handleSearch() }


const clearSearch = () => {
  searchText.value = ''
  suggestions.value = []
  searchInputRef.value?.focus()
}

const fetchSuggestions = useDebounceFn(async (q: string) => {
  if (!q.trim()) {
    suggestions.value = []
    return
  }
  try {
    const res = await searchService.getSuggestions(q)
    const processedSuggestions: SearchSuggestion[] = []
    let hasOcr = false
    
    for (const item of res) {
      if (item.type === 'ocr') {
        hasOcr = true
      } else {
        processedSuggestions.push(item)
      }
    }
    
    if (hasOcr) {
      processedSuggestions.push({
        type: 'ocr',
        value: q,
        label: `图片中包含文字：${q}`
      } as SearchSuggestion)
    }

    const dateRange = parseDateRange(q)
    if (dateRange) {
      processedSuggestions.unshift({
        type: 'date',
        value: q,
        label: `按日期搜索：${dateRange.label}`
      } as SearchSuggestion)
    }
    
    if (q === searchText.value) suggestions.value = processedSuggestions
  } catch (e) {
    console.error("Failed to fetch suggestions", e)
  }
}, 300);

const onInput = () => {
  fetchSuggestions(searchText.value)
}

const handleSearch = () => {
  if (searchText.value.trim()) {
    searchStore.remember(searchText.value)
    const dateRange = parseDateRange(searchText.value)
    if (dateRange) {
      navigateToSearch(searchText.value, 'date')
    } else {
      navigateToSearch(searchText.value)
    }
  }
}

const selectSuggestion = (item: SearchSuggestion) => {
  searchStore.remember(searchText.value)
  navigateToSearch(item.value, item.type, true)
}

const getLabel = (type: string) => {
  const map: Record<string, string> = {
    'person': '人物',
    'location': '地点',
    'ocr': '文字',
    'album': '相册',
    'folder': '文件夹',
    'filename': '文件',
    'tag': '标签',
    'scene': '景区',
    'date': '日期'
  };
  return map[type] || type;
}

const getIcon = (type: string) => {
  const map: Record<string, any> = {
    'person': User,
    'location': MapPin,
    'ocr': Type,
    'album': Images,
    'folder': Folder,
    'filename': FileText,
    'tag': Tag,
    'scene': Mountain,
    'date': Calendar
  };
  return map[type] || Search;
}
</script>

<style scoped>
.journal-search { max-width: 1280px; }
.journal-search > header { padding-top: 16px; }
.journal-search .search-input { min-height: 54px; background: var(--ts-color-surface); }
.journal-search .search-input:focus-visible { outline-color: var(--ts-journal-focus); }
.search-result-option { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-top: 1px solid var(--ts-color-divider); background: var(--ts-color-surface); text-align: left; }
.search-result-option:hover { background: var(--ts-color-surface-muted); }
.search-result-option > :first-child, .search-result-option > :last-child { flex-shrink: 0; }
.search-result-option:focus-visible, .search-examples button:focus-visible { outline: 2px solid var(--ts-journal-focus, var(--theme-primary)); outline-offset: -2px; }
.search-examples { display: flex; flex-wrap: wrap; gap: 8px; }
.search-examples button { display: inline-flex; align-items: center; gap: 6px; min-height: 38px; padding-inline: 13px; border: 1px solid var(--ts-color-border); border-radius: 999px; background: var(--ts-color-page); text-align: left; font-size: 12.5px; font-weight: 600; transition: all 160ms ease; }
.search-examples button:hover { border-color: rgba(var(--theme-rgb), .4); background: var(--ts-journal-active, var(--ts-color-divider)); color: var(--ts-journal-accent-text); }
.search-examples svg { width: 13px; height: 13px; color: var(--ts-journal-focus); }
.search-mode-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 15px;
  border: 1px solid var(--ts-color-border);
  border-radius: 22px;
  background: var(--ts-color-surface);
  box-shadow: var(--ts-shadow-card);
  transition: transform 200ms var(--ts-ease-paper), border-color 180ms ease;
}
.search-mode-card:hover { border-color: rgba(var(--theme-rgb), .4); transform: translateY(-2px); }
.search-mode-card:active { transform: scale(.98); }
.search-mode-card--image {
  background: radial-gradient(ellipse at 100% 0%, rgba(var(--theme-rgb), .14), transparent 68%), var(--ts-color-surface);
}
.search-mode-card--ai {
  background: radial-gradient(ellipse at 100% 100%, rgba(var(--theme-rgb), .14), transparent 68%), var(--ts-color-surface);
}
.search-mode-icon {
  display: grid;
  width: 36px;
  height: 36px;
  margin-bottom: 2px;
  place-items: center;
  border-radius: 11px;
  background: rgba(var(--theme-rgb), .12);
  color: var(--ts-journal-accent-text);
}
@media (max-width: 767px) { .journal-search > header { padding-top: 8px; } }
.search-page input { padding-left: 40px; padding-right: 44px; }
.search-page { width: 100%; max-width: 720px; margin-inline: auto; }
.search-input { min-height: 52px; border-radius: 999px; }
.search-cover-strip { display: flex; gap: 12px; overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity; padding-bottom: 4px; }
.search-cover-strip::-webkit-scrollbar { display: none; }
.search-cover-card { flex: 0 0 32%; min-width: 112px; scroll-snap-align: start; }
input[type=search]::-webkit-search-cancel-button { display: none; }
.animate-in {
  animation: slideIn 0.3s ease-out;
}

@keyframes slideIn {
  from {
    transform: translateY(20px);
    opacity: 0;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}
</style>
