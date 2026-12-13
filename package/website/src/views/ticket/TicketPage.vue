<template>
  <div
    class="ticket-wallet ts-browse-page mx-auto w-full max-w-screen-2xl px-[var(--ts-page-gutter)] pb-12"
  >
    <!-- ================= 1. EDITORIAL HEADER ================= -->
    <header
      class="journal-index-header mb-4 md:mb-6 flex items-center justify-between gap-3"
    >
      <div class="flex min-w-0 items-baseline gap-2.5">
        <h1 class="journal-page-title">票夹</h1>
        <span
          v-if="store.items.length"
          class="hidden sm:inline-block font-mono text-xs font-medium text-gray-400 dark:text-gray-500"
        >
          共 {{ store.items.length.toLocaleString('zh-CN') }} 张
        </span>
      </div>

      <!-- Desktop Inline Search + Primary Action + Glass Toolbar -->
      <div class="flex shrink-0 items-center gap-2">
        <!-- Desktop Expandable Search Pill -->
        <div
          class="hidden md:flex items-center rounded-full border border-gray-200/85 bg-white/85 px-3.5 transition-all duration-300 focus-within:w-80 focus-within:border-primary-500/60 focus-within:bg-white dark:border-white/10 dark:bg-white/[0.05] dark:focus-within:bg-[#1b2230]"
          :class="search ? 'w-80' : 'w-64 lg:w-72'"
        >
          <button
            type="button"
            aria-label="搜索票据"
            class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-gray-400 transition-colors hover:text-gray-700 dark:text-gray-500 dark:hover:text-white"
            @click="desktopSearchInput?.focus()"
          >
            <Search class="h-4 w-4" />
          </button>
          <input
            ref="desktopSearchInput"
            v-model="search"
            type="search"
            aria-label="搜索票据"
            placeholder="搜车站、拼音、车次或乘车人…"
            class="h-9 w-full border-0 bg-transparent px-2 text-xs text-gray-900 placeholder:text-gray-400 focus:outline-none dark:text-white dark:placeholder:text-gray-500"
          />
          <button
            v-if="search"
            type="button"
            aria-label="清空搜索"
            class="text-gray-400 hover:text-gray-700 dark:hover:text-white"
            @click="search = ''"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>

        <!-- Liquid Glass Action Capsule -->
        <div v-glass-refraction class="ts-liquid-glass ts-glass-toolbar flex shrink-0">
          <button
            class="ts-glass-button md:hidden"
            aria-label="搜索票据"
            :aria-expanded="showSearch"
            @click="showSearch = !showSearch"
          >
            <Search class="h-5 w-5" />
          </button>

          <button
            class="ts-glass-button ticket-add inline-flex items-center gap-1.5"
            aria-label="新增票据"
            @click="typeOpen = true"
          >
            <Plus class="h-5 w-5" />
            <span class="hidden sm:inline pr-1 text-xs font-semibold">添加票据</span>
          </button>

          <div class="relative">
            <button
              class="ts-glass-button"
              aria-label="更多票夹操作"
              :aria-expanded="moreOpen"
              @click="moreOpen = !moreOpen"
            >
              <MoreHorizontal class="h-5 w-5" />
            </button>
            <AdaptiveMenu
              v-model="moreOpen"
              title="票夹操作"
              mobile-presentation="popover"
              glass
            >
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  layoutMode = 'stubs';
                "
              >
                <LayoutGrid />切换卡片视图
              </button>
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  beginSelection();
                "
              >
                <CheckSquare />选择票据
              </button>
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  inputFile?.click();
                "
              >
                <Upload />导入票据 (JSON / CSV)
              </button>
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  exportOpen = true;
                "
              >
                <Download />导出票据
              </button>
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  router.push('/statistics');
                "
              >
                <BarChart2 />交通统计
              </button>
              <button
                class="ts-action-row"
                @click="
                  moreOpen = false;
                  store.fetch();
                "
              >
                <RefreshCw />同步刷新
              </button>
            </AdaptiveMenu>
          </div>
        </div>
      </div>
    </header>

    <!-- Mobile Expandable Search Input -->
    <Transition name="fade-slide">
      <div
        v-if="showSearch"
        class="mb-4 flex items-center rounded-2xl border border-gray-200/90 bg-white px-3.5 shadow-sm md:hidden dark:border-white/10 dark:bg-[#191f29]"
      >
        <Search class="h-4 w-4 shrink-0 text-gray-400 dark:text-gray-500" />
        <input
          v-model="search"
          type="search"
          aria-label="搜索票据"
          placeholder="搜索车站、拼音、车次、航班或乘车人…"
          class="h-11 w-full border-0 bg-transparent px-2.5 text-sm text-gray-900 placeholder:text-gray-400 focus:outline-none dark:text-white"
        />
        <button
          v-if="search"
          type="button"
          class="text-gray-400 dark:text-gray-500"
          aria-label="清空搜索"
          @click="search = ''"
        >
          <X class="h-4 w-4" />
        </button>
      </div>
    </Transition>

    <input
      ref="inputFile"
      type="file"
      accept=".json,.csv"
      class="hidden"
      @change="importFile"
    />

    <!-- Context Scope Banner (Album / Memory / Journey Candidate) -->
    <div
      v-if="contextId || journey"
      class="mb-4 flex items-center gap-3 rounded-2xl border border-primary-500/25 bg-primary-50/60 px-4 py-3 text-sm dark:bg-primary-900/15"
    >
      <Sparkles class="h-4 w-4 shrink-0 text-primary-500" />
      <span class="min-w-0 break-words font-medium text-gray-800 dark:text-gray-100">
        {{ journey ? '旅程候选 · 时间相近，尚未确认' : '正在浏览当前经历串联的相关票据' }}
      </span>
      <button
        class="ts-button ts-button-sm ts-button-secondary ml-auto shrink-0"
        @click="clearContext"
      >
        返回全部票夹
      </button>
    </div>

    <!-- ================= 2. TRAVELER'S ODYSSEY HERO ================= -->
    <TicketOdysseyHero
      v-if="store.items.length > 0"
      class="mb-5"
      :tickets="store.items"
      :stats-map="store.stats"
      :selected-year="selectedYear"
      @update:selected-year="selectedYear = $event"
      @open-statistics="router.push('/statistics')"
    />

    <!-- ================= 3. STICKY LIQUID-GLASS COMMAND DECK ================= -->
    <div
      v-if="store.items.length > 0 || filterCount > 0 || search"
      class="command-deck sticky top-2 z-30 mb-5 rounded-2xl border border-gray-200/85 bg-white/85 p-1.5 shadow-[0_8px_24px_rgb(15_23_42/0.05)] backdrop-blur-xl dark:border-white/10 dark:bg-gray-800/90 dark:shadow-[0_10px_28px_rgb(0_0_0/0.35)]"
    >
      <div class="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
        <!-- Left: Transport Category Segmented Pills -->
        <nav
          class="ts-scrollbar-hidden flex min-w-0 items-center gap-1 overflow-x-auto py-0.5"
          aria-label="票据类型"
        >
          <button
            v-for="tab in typeTabs"
            :key="tab.value"
            type="button"
            class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl px-3 text-xs sm:text-[13px] font-semibold transition-all duration-200"
            :class="
              isTypeTabActive(tab.value)
                ? 'bg-gray-900 text-white shadow-sm dark:bg-white dark:text-gray-900'
                : 'text-gray-600 hover:bg-gray-100/90 hover:text-gray-900 dark:text-gray-300 dark:hover:bg-white/[0.06] dark:hover:text-white'
            "
            :aria-pressed="isTypeTabActive(tab.value)"
            @click="filters.type = tab.value"
          >
            <component :is="tab.icon" v-if="tab.icon" class="h-3.5 w-3.5 shrink-0" />
            <span>{{ tab.label }}</span>
            <span
              class="font-mono text-[10px] opacity-70"
            >
              {{ typeCounts[tab.value] ?? 0 }}
            </span>
          </button>
        </nav>

        <!-- Right: 3-Mode View Switcher + Filter Drawer Trigger -->
        <div class="flex items-center justify-between gap-2 border-t border-gray-100 pt-1.5 lg:border-t-0 lg:pt-0 dark:border-white/[0.06]">
          <!-- 3-View Switcher: 票根 (Stubs) | 叠夹 (Pass Pocket) | 站台 (Chronicle) -->
          <div
            class="inline-flex items-center rounded-xl bg-gray-100/90 p-0.5 dark:bg-white/[0.06]"
            role="group"
            aria-label="票夹视图切换"
          >
            <button
              v-for="mode in layoutModes"
              :key="mode.key"
              type="button"
              class="inline-flex h-8 items-center gap-1.5 rounded-[10px] px-2.5 text-xs font-medium transition-all duration-200"
              :class="
                layoutMode === mode.key
                  ? 'bg-white text-gray-900 shadow-sm dark:bg-[#252d3b] dark:text-white'
                  : 'text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200'
              "
              :aria-pressed="layoutMode === mode.key"
              :title="mode.desc"
              @click="layoutMode = mode.key"
            >
              <component :is="mode.icon" class="h-3.5 w-3.5 shrink-0" />
              <span>{{ mode.label }}</span>
            </button>
          </div>

          <!-- Filter & Sort Button -->
          <button
            type="button"
            class="inline-flex h-8 lg:h-9 items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-all"
            :class="
              filterCount
                ? 'border-primary-500/40 bg-primary-50 text-primary-600 dark:bg-primary-900/20 dark:text-primary-400'
                : 'border-gray-200/80 bg-white/60 text-gray-600 hover:bg-gray-100/80 dark:border-white/10 dark:bg-white/[0.04] dark:text-gray-300 dark:hover:bg-white/[0.08]'
            "
            @click="openFilters"
          >
            <SlidersHorizontal class="h-3.5 w-3.5" />
            <span>筛选</span>
            <span
              v-if="filterCount"
              class="flex h-4 min-w-[16px] items-center justify-center rounded-full bg-primary-600 px-1 font-mono text-[10px] font-bold text-white"
            >
              {{ filterCount }}
            </span>
          </button>
        </div>
      </div>
    </div>

    <!-- Active Filter & Year Chips -->
    <div
      v-if="filterCount || selectedYear"
      class="mb-4 flex flex-wrap items-center gap-2"
    >
      <button
        v-if="selectedYear"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-full border border-primary-500/30 bg-primary-50/80 px-3 py-1 text-xs font-medium text-primary-700 transition-colors hover:bg-primary-200/50 dark:bg-primary-900/25 dark:text-primary-300"
        @click="selectedYear = ''"
      >
        <span>年份：{{ selectedYear === 'unknown' ? '待补日期' : `${selectedYear}年` }}</span>
        <X class="h-3 w-3" />
      </button>

      <button
        v-for="chip in chips"
        :key="chip.key"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-full border border-gray-200 bg-white px-3 py-1 text-xs font-medium text-gray-700 transition-colors hover:border-gray-300 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-200"
        :aria-label="`移除${chip.label}筛选`"
        @click="removeFilter(chip.key)"
      >
        <span>{{ chip.label }}</span>
        <X class="h-3 w-3 opacity-60" />
      </button>

      <button
        type="button"
        class="px-2 py-1 text-xs font-medium text-gray-500 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white"
        @click="
          resetFilters();
          selectedYear = '';
        "
      >
        清空全部
      </button>
    </div>

    <!-- Error Notice -->
    <div v-if="store.error" class="ts-surface mb-4 p-4 text-sm">
      <p>
        {{ store.error }}{{ store.items.length ? '，当前显示上次加载的内容' : '' }}
      </p>
      <button class="ts-button ts-button-secondary mt-2" @click="store.fetch()">
        重试
      </button>
    </div>

    <!-- ================= 4. LOADING SKELETON ================= -->
    <div
      v-if="store.loading && !store.items.length"
      class="grid gap-3.5 lg:grid-cols-2 2xl:grid-cols-3"
      aria-label="正在加载票夹"
    >
      <div
        v-for="n in 6"
        :key="n"
        class="h-[132px] animate-pulse rounded-[18px] border border-gray-200/60 bg-white/70 dark:border-white/[0.06] dark:bg-white/[0.04]"
      />
    </div>

    <!-- ================= 5. MAIN TICKET VIEWS ================= -->
    <template v-else-if="filtered.length">
      <Transition name="wallet-view" mode="out-in">
        <!-- MODE A: PERFORATED STUB GALLERY (票根画廊) -->
        <div v-if="layoutMode === 'stubs'" key="stubs" class="space-y-8">
          <section
            v-for="group in visibleGroups"
            :key="group.key"
            :aria-label="group.title"
          >
            <div class="mb-3.5 flex items-center gap-3">
              <h2 class="text-base sm:text-lg font-bold tracking-tight text-gray-900 dark:text-white">
                {{ group.title }}
              </h2>
              <div class="h-px flex-1 bg-gradient-to-r from-gray-200 via-gray-200/50 to-transparent dark:from-white/10 dark:via-white/[0.04]" />
              <span
                class="shrink-0 rounded-full bg-gray-100 px-2.5 py-0.5 font-mono text-xs font-medium text-gray-500 dark:bg-white/[0.06] dark:text-gray-400"
              >
                {{ group.total }} 张
              </span>
            </div>

            <div class="grid gap-3.5 lg:grid-cols-2 2xl:grid-cols-3">
              <div
                v-for="(ticket, idx) in group.items"
                :key="ticket.key"
                class="ticket-stagger-item min-w-0"
                :style="{ '--stagger-delay': `${Math.min(idx, 11) * 28}ms` }"
              >
                <WalletTicketCard
                  :ticket="ticket"
                  :selecting="selecting"
                  :selected="selected.includes(ticket.key)"
                  :show-year="group.key === 'all'"
                  @open="openDetail(ticket)"
                  @select="toggle(ticket.key)"
                  @associate="associate([ticket])"
                  @edit="editTicket(ticket)"
                  @delete="deleteTickets([ticket])"
                  @paper="openPaper(ticket)"
                />
              </div>
            </div>
          </section>
        </div>

        <!-- MODE B: TACTILE PASS POCKET STACK (叠夹票袋 - Apple Wallet Style) -->
        <TicketStackPocket
          v-else-if="layoutMode === 'stack'"
          key="stack"
          :groups="visibleGroups"
          :selecting="selecting"
          :selected="selected"
          @open="openDetail"
          @select="toggle"
          @associate="(ticket) => associate([ticket])"
          @edit="editTicket"
          @delete="(ticket) => deleteTickets([ticket])"
          @paper="openPaper"
        />

        <!-- MODE C: RAILWAY & FLIGHT CHRONICLE TIMELINE (时光站台) -->
        <TicketChronicleTimeline
          v-else
          key="chronicle"
          :groups="visibleGroups"
          :selecting="selecting"
          :selected="selected"
          @open="openDetail"
          @select="toggle"
          @associate="(ticket) => associate([ticket])"
          @edit="editTicket"
          @delete="(ticket) => deleteTickets([ticket])"
          @paper="openPaper"
        />
      </Transition>

      <!-- Load More Pagination -->
      <button
        v-if="filtered.length > visibleLimit"
        class="ts-button ts-button-secondary mt-6 w-full"
        @click="visibleLimit += 50"
      >
        展开更多旅途票根（已展示 {{ Math.min(visibleLimit, filtered.length) }} / {{ filtered.length }}）
      </button>
    </template>

    <!-- ================= 6. CRAFTED EMPTY STATE ================= -->
    <div
      v-else-if="!store.error"
      class="my-8 flex flex-col items-center justify-center rounded-[28px] border border-dashed border-gray-300/80 bg-white/60 px-6 py-16 text-center dark:border-white/10 dark:bg-white/[0.02]"
    >
      <div
        class="empty-ticket-mask relative mb-5 flex h-20 w-28 items-center justify-center rounded-2xl border border-primary-500/30 bg-gradient-to-br from-primary-50 to-white shadow-md -rotate-3 dark:from-primary-900/30 dark:to-[#1b2230]"
      >
        <Ticket class="h-9 w-9 text-primary-500" />
      </div>

        <h2 class="text-lg font-bold text-gray-900 dark:text-white">
        {{
          store.items.length || filterCount || selectedYear || contextId || journey
            ? '没有找到匹配的票据'
            : '还没有票据'
        }}
      </h2>
      <p class="mt-2 max-w-sm text-sm leading-relaxed text-gray-500 dark:text-gray-400">
        {{
          store.items.length
            ? '换个筛选条件或搜索词试试。'
            : '添加一张火车票或机票，可生成纪念票面，并与当时的相册和回忆关联。'
        }}
      </p>
      <button
        v-if="store.items.length"
        class="ts-button ts-button-secondary mt-5"
        @click="
          resetFilters();
          selectedYear = '';
          clearContext();
        "
      >
        重置筛选条件
      </button>
      <button
        v-else
        class="ts-button ts-button-primary mt-5"
        @click="typeOpen = true"
      >
        <Plus class="h-4 w-4" />添加第一张票据
      </button>
    </div>

    <!-- ================= 7. FLOATING BATCH-SELECTION DOCK ================= -->
    <Transition name="fade-slide">
      <div
        v-if="selecting"
        class="fixed inset-x-3 bottom-[calc(var(--ts-tabbar-h)_+_0.5rem_+_var(--ts-safe-area-bottom))] md:bottom-6 md:left-1/2 md:right-auto md:w-auto md:min-w-[460px] md:-translate-x-1/2 z-40 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-gray-200/90 bg-white/95 p-3 shadow-[0_18px_48px_rgb(15_23_42/0.18)] backdrop-blur-xl dark:border-white/15 dark:bg-[#1b2230]/95 dark:shadow-[0_20px_54px_rgb(0_0_0/0.55)]"
      >
        <div class="flex items-center gap-2 pl-1">
          <button
            type="button"
            class="text-xs font-semibold text-primary-600 hover:underline dark:text-primary-400"
            @click="
              selected =
                selected.length === filtered.length
                  ? []
                  : filtered.map((item) => item.key)
            "
          >
            {{ selected.length === filtered.length ? '取消全选' : `全选当前结果 ${filtered.length} 张` }}
          </button>
          <span class="text-xs text-gray-500 dark:text-gray-400">
            已选 <strong class="font-mono text-gray-900 dark:text-white">{{ selected.length }}</strong> 张
          </span>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            class="ts-button ts-button-sm ts-button-primary"
            :disabled="!selected.length || busy"
            @click="associate(selectedItems)"
          >
            关联
          </button>
          <button
            class="ts-button ts-button-sm ts-button-secondary"
            :disabled="!selected.length || busy"
            @click="exportOpen = true"
          >
            导出
          </button>
          <button
            class="ts-button ts-button-sm ts-button-secondary text-red-600 dark:text-red-400"
            :disabled="!selected.length || busy"
            @click="deleteTickets(selectedItems)"
          >
            删除{{ selected.length ? ` ${selected.length}` : '' }}
          </button>
          <button
            class="ts-button ts-button-sm ts-button-ghost"
            @click="
              selecting = false;
              selected = [];
            "
          >
            完成
          </button>
        </div>
      </div>
    </Transition>

    <!-- ================= 8. DIALOGS & MODALS ================= -->
    <!-- Filter & Sort Dialog -->
    <ResponsiveDialog history v-model="filterOpen" title="筛选与排序">
      <div class="space-y-4">
        <label class="block text-sm">
          票据类型
          <select v-model="draft.type" aria-label="类型" class="ts-input mt-2 w-full">
            <option value="all">全部票据</option>
            <option value="transport">全部交通票据</option>
            <option value="train">全部火车票</option>
            <option value="highspeed">高铁 / 动车 (G/D/C)</option>
            <option value="normal">普速列车 (Z/T/K/普客)</option>
            <option value="flight">航空机票</option>
          </select>
        </label>

        <div class="grid grid-cols-2 gap-3">
          <label class="text-sm">
            开始日期
            <UnifiedDatePicker
              v-model="draft.start"
              class="mt-2 w-full min-w-0"
              type="date"
              value-format="YYYY-MM-DD"
            />
          </label>
          <label class="text-sm">
            结束日期
            <UnifiedDatePicker
              v-model="draft.end"
              class="mt-2 w-full min-w-0"
              type="date"
              value-format="YYYY-MM-DD"
            />
          </label>
        </div>

        <label class="block text-sm">
          经历串联状态
          <select v-model="draft.linked" class="ts-input mt-2 w-full">
            <option value="all">全部</option>
            <option value="yes">已串联相册或回忆</option>
            <option value="no">尚未串联</option>
          </select>
        </label>

        <label class="block text-sm">
          关联相册
          <select v-model="draft.album" class="ts-input mt-2 w-full">
            <option value="">全部相册</option>
            <option
              v-for="context in albumChoices"
              :key="context.id"
              :value="context.id"
            >
              {{ context.title }}
            </option>
          </select>
        </label>

        <label class="block text-sm">
          关联回忆
          <select v-model="draft.memory" class="ts-input mt-2 w-full">
            <option value="">全部回忆</option>
            <option
              v-for="context in memoryChoices"
              :key="context.id"
              :value="context.id"
            >
              {{ context.title }}
            </option>
          </select>
        </label>

        <label class="block text-sm">
          乘车 / 乘机人
          <select v-model="draft.person" class="ts-input mt-2 w-full">
            <option value="">全部出行人</option>
            <option v-for="person in passengers" :key="person">
              {{ person }}
            </option>
          </select>
        </label>

        <label class="block text-sm">
          排序方式
          <select v-model="draft.sort" aria-label="排序" class="ts-input mt-2 w-full">
            <option
              v-for="(label, value) in availableSortLabels"
              :key="value"
              :value="value"
            >
              {{ label }}
            </option>
          </select>
        </label>
      </div>

      <template #footer>
        <div class="flex gap-3">
          <button
            class="ts-button ts-button-secondary"
            @click="draft = defaults()"
          >
            重置
          </button>
          <button
            class="ts-button ts-button-primary flex-1"
            @click="applyFilters"
          >
            应用
          </button>
        </div>
      </template>
    </ResponsiveDialog>

    <!-- Tactile Ticket Archetype Selector Modal (新增票据) -->
    <ResponsiveDialog history v-model="typeOpen" title="新增票据">
      <p class="mb-4 text-xs text-gray-500 dark:text-gray-400">
        选择要录入的票据类型，支持车次时刻自动补全与纪念票面生成。
      </p>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        <button
          type="button"
          aria-label="火车票"
          class="group relative overflow-hidden rounded-2xl border border-sky-200/90 bg-gradient-to-br from-sky-50/90 via-white to-cyan-50/60 p-5 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-sky-400 hover:shadow-md dark:border-sky-500/25 dark:from-sky-950/40 dark:via-[#19202c] dark:to-cyan-950/20"
          @click="startNew('train')"
        >
          <div class="flex items-center justify-between">
            <span class="flex h-11 w-11 items-center justify-center rounded-xl bg-sky-500 text-white shadow-sm">
              <TrainFront class="h-6 w-6" />
            </span>
            <span class="text-[11px] font-semibold text-sky-600/80 dark:text-sky-300/80">
              铁路出行
            </span>
          </div>
          <div class="mt-4 text-base font-bold text-gray-900 dark:text-white">
            火车票
          </div>
          <p class="mt-1 text-xs leading-relaxed text-gray-500 dark:text-gray-400">
            高铁动车、普速列车与卧铺车票，支持蓝票/红票两种纪念票面
          </p>
        </button>

        <button
          type="button"
          aria-label="机票"
          class="group relative overflow-hidden rounded-2xl border border-indigo-200/90 bg-gradient-to-br from-indigo-50/90 via-white to-violet-50/60 p-5 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-indigo-400 hover:shadow-md dark:border-indigo-500/25 dark:from-indigo-950/40 dark:via-[#19202c] dark:to-violet-950/20"
          @click="startNew('flight')"
        >
          <div class="flex items-center justify-between">
            <span class="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Plane class="h-6 w-6 rotate-45" />
            </span>
            <span class="text-[11px] font-semibold text-indigo-600/80 dark:text-indigo-300/80">
              民航出行
            </span>
          </div>
          <div class="mt-4 text-base font-bold text-gray-900 dark:text-white">
            机票
          </div>
          <p class="mt-1 text-xs leading-relaxed text-gray-500 dark:text-gray-400">
            国内与国际航班行程，支持蓝白与黑金两种纪念登机牌
          </p>
        </button>
      </div>
    </ResponsiveDialog>

    <!-- Train & Flight Editors -->
    <TicketFormModal
      :is-open="trainOpen"
      :is-editing="!!editing"
      :initial-data="trainInitial"
      :current-theme="currentTheme"
      :saving="saving"
      @save="saveTrain"
      @cancel="trainOpen = false"
    />
    <FlightTicketFormModal
      :is-open="flightOpen"
      :is-editing="!!editing"
      :initial-data="flightInitial"
      :current-theme="currentTheme"
      :saving="saving"
      @save="saveFlight"
      @cancel="flightOpen = false"
    />

    <!-- Redesigned 3D Ticket Detail Studio -->
    <TicketDetailDialog
      v-model="detailOpen"
      :reference="detailRef"
      @edit="editTicket"
      @delete="(item) => deleteTickets([item])"
      @paper="openPaper"
      @export="exportSingle"
      @photo="openPhoto"
    />

    <!-- Context Association Dialog -->
    <TicketAssociationDialog
      v-model="associationOpen"
      :tickets="associationTickets"
      :existing="
        associationTickets.length === 1
          ? store.items.find(
              (item) => item.key === ticketKey(associationTickets[0]!),
            )
          : undefined
      "
    />

    <!-- Export Dialog -->
    <ResponsiveDialog history v-model="exportOpen" title="导出票据">
      <p class="mb-4 text-sm text-gray-500 dark:text-gray-400">
        当前范围：{{
          exportOnly.length
            ? '单张票据'
            : selected.length
              ? `已选 ${selected.length} 张`
              : `当前筛选结果 ${filtered.length} 张`
        }}。批量火车票纪念 PNG 共支持
        {{ exportTrainCount }} 张火车票{{ exportSkippedCount ? `，${exportSkippedCount} 张将跳过` : '' }}。
      </p>
      <div class="space-y-2">
        <button
          class="ts-action-row"
          :disabled="busy"
          @click="exportData('json')"
        >
          <Download />票据备份（JSON）
        </button>
        <button
          class="ts-action-row"
          :disabled="busy"
          @click="exportData('csv')"
        >
          <Download />表格数据（CSV）
        </button>
        <button
          class="ts-action-row"
          :disabled="busy || !exportTrainCount"
          @click="exportPng()"
        >
          <Ticket />{{
            busy ? `正在制票导出 ${exportProgress}%` : '火车票纪念票面（PNG）'
          }}
        </button>
      </div>
    </ResponsiveDialog>

    <!-- Large Commemorative Pass Showcase Modal (Supports Both Train & Flight!) -->
    <ResponsiveDialog
      history
      v-model="paperOpen"
      title="纪念票面"
      max-width="56rem"
    >
      <p class="mb-4 text-xs text-gray-500 dark:text-gray-400">
        支持鼠标悬停光影偏转、正反面 3D 翻转检视与高清纪念图保存（仅作旅途纪念，不可作为乘车/乘机凭证）。
      </p>
      <CommemorativePassCard
        v-if="paperTicket"
        :ticket="paperTicket"
        :initial-style="paperStyle"
        @photo="openPhoto"
        @edit="
          paperOpen = false;
          paperTicket && editTicket(paperTicket);
        "
      />
    </ResponsiveDialog>

    <!-- Offscreen Batch Train PNG Renderer -->
    <div class="fixed -left-[9999px] top-0 w-[856px]" aria-hidden="true">
      <TrainTicket
        v-if="exportTicket"
        ref="paperRef"
        :ticket="legacyTicket(exportTicket)"
        :ticket_style="paperStyle"
      />
    </div>

    <PhotoLightbox
      :visible="photoOpen"
      :image="photo"
      @close="photoOpen = false"
    />
  </div>
</template>

<script setup lang="ts">
import UnifiedDatePicker from "@/components/ui/UnifiedDatePicker.vue";
import {
  computed,
  ref,
  toRef,
  watch,
  onMounted,
  onActivated,
  onDeactivated,
  onBeforeUnmount,
  nextTick,
} from "vue";
import { useRoute, useRouter, onBeforeRouteLeave } from "vue-router";
import { useStorage } from "@vueuse/core";
import { pinyin } from "pinyin-pro";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  Search,
  Plus,
  MoreHorizontal,
  CheckSquare,
  Upload,
  Download,
  BarChart2,
  RefreshCw,
  SlidersHorizontal,
  LayoutGrid,
  Layers,
  GitCommitVertical,
  Ticket,
  TrainFront,
  Plane,
  Sparkles,
  X,
} from "lucide-vue-next";
import { toPng } from "html-to-image";
import AdaptiveMenu from "@/components/ui/AdaptiveMenu.vue";
import ResponsiveDialog from "@/components/ui/ResponsiveDialog.vue";
import TicketFormModal from "@/components/TicketFormModal.vue";
import FlightTicketFormModal from "@/components/FlightTicketFormModal.vue";
import TrainTicket from "@/components/TrainTicket.vue";
import PhotoLightbox from "@/components/PhotoLightbox.vue";
import TicketOdysseyHero from "./components/TicketOdysseyHero.vue";
import WalletTicketCard from "./components/WalletTicketCard.vue";
import TicketStackPocket from "./components/TicketStackPocket.vue";
import TicketChronicleTimeline from "./components/TicketChronicleTimeline.vue";
import CommemorativePassCard from "./components/CommemorativePassCard.vue";
import TicketDetailDialog from "./components/TicketDetailDialog.vue";
import TicketAssociationDialog from "./components/TicketAssociationDialog.vue";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";
import { useDataRevisionStore } from "@/stores/dataRevisionStore";
import { useUiStore } from "@/stores/uiStore";
import { ticketWalletApi } from "@/api/ticketWallet";
import { ticketService } from "@/api/ticketService";
import { injectTheme } from "@/composables/useTheme";
import { toServerUrl } from "@/config/server";
import { thumbnailUrl } from "@/utils/mediaUrl";
import { transportKind } from "@/utils/ticketStatistics";
import {
  ticketKey,
  type WalletTicket,
  type TicketRef,
  type SupportedTicketType,
} from "@/types/ticketWallet";
import type { AlbumImage } from "@/types/album";
import type { TicketFormData, FlightTicketFormData } from "@/types/ticket";

const store = useTicketWalletStore();
const revisionStore = useDataRevisionStore();
const ui = useUiStore();
const route = useRoute();
const router = useRouter();
const { currentTheme } = injectTheme();

const defaults = () => ({
  type: "all",
  start: "",
  end: "",
  linked: "all",
  person: "",
  album: "",
  memory: "",
  sort: "date",
});

const filters = toRef(store.browse, "filters");
const draft = ref(defaults());
const search = toRef(store.browse, "search");
const selectedYear = ref("");

const typeTabs = [
  { value: "all", label: "全部", icon: null },
  { value: "highspeed", label: "高铁动车", icon: TrainFront },
  { value: "normal", label: "普速列车", icon: TrainFront },
  { value: "flight", label: "机票", icon: Plane },
] as const;

function isTypeTabActive(tabValue: string) {
  if (tabValue === "all") {
    return filters.value.type === "all" || filters.value.type === "transport";
  }
  return filters.value.type === tabValue;
}

const typeCounts = computed<Record<string, number>>(() => {
  let highspeed = 0;
  let normal = 0;
  let flight = 0;
  const base = selectedYear.value
    ? store.items.filter((t) =>
        selectedYear.value === "unknown"
          ? !t.date_time || !/^\d{4}$/.test(t.date_time.slice(0, 4))
          : t.date_time?.slice(0, 4) === selectedYear.value,
      )
    : store.items;
  for (const item of base) {
    const k = transportKind(item);
    if (k === "flight") flight++;
    else if (k === "highspeed") highspeed++;
    else normal++;
  }
  return {
    all: base.length,
    highspeed,
    normal,
    flight,
  };
});

type WalletLayoutMode = "stubs" | "stack" | "chronicle";
const layoutMode = useStorage<WalletLayoutMode>(
  "ticket-wallet-layout-v2",
  "stubs",
);
const layoutModes = [
  {
    key: "stubs" as const,
    label: "票根",
    desc: "齿孔仿真票根画廊",
    icon: LayoutGrid,
  },
  {
    key: "stack" as const,
    label: "叠夹",
    desc: "实体卡包叠放抽检视图",
    icon: Layers,
  },
  {
    key: "chronicle" as const,
    label: "站台",
    desc: "时光铁轨与联程日志",
    icon: GitCommitVertical,
  },
];

const showSearch = ref(Boolean(search.value));
const moreOpen = ref(false);
const filterOpen = ref(false);
const selecting = ref(false);
const selected = ref<string[]>([]);
const visibleLimit = toRef(store.browse, "visibleLimit");
const busy = ref(false);

const typeOpen = ref(false);
const trainOpen = ref(false);
const flightOpen = ref(false);
const saving = ref(false);
const editing = ref<WalletTicket | null>(null);

const detailOpen = ref(false);
const detailRef = ref<TicketRef | null>(null);
const associationOpen = ref(false);
const associationTickets = ref<TicketRef[]>([]);

const exportOpen = ref(false);
const exportOnly = ref<WalletTicket[]>([]);
const paperOpen = ref(false);
const paperTicket = ref<WalletTicket | null>(null);
const exportTicket = ref<WalletTicket | null>(null);
const paperStyle = ref<"red" | "blue">("blue");
const exportProgress = ref(0);
const paperRef = ref<InstanceType<typeof TrainTicket> | null>(null);

const photoOpen = ref(false);
const photo = ref<AlbumImage | null>(null);
const inputFile = ref<HTMLInputElement | null>(null);
const desktopSearchInput = ref<HTMLInputElement | null>(null);

const contextKind = computed(() => (route.query.album_id ? "album" : "memory"));
const contextId = computed(() =>
  String(route.query.album_id || route.query.memory_id || ""),
);
const journey = computed(() => Boolean(route.query.start || route.query.end));

const sortLabels: Record<string, string> = {
  date: "最新优先",
  price: "票价从高到低",
  distance: "里程从长到短",
  duration: "时长从长到短",
};
const availableSortLabels = computed(() =>
  draft.value.type === "all"
    ? { date: sortLabels.date, price: sortLabels.price }
    : sortLabels,
);

watch(
  () => draft.value.type,
  (value) => {
    if (value === "all" && ["distance", "duration"].includes(draft.value.sort))
      draft.value.sort = "date";
  },
);
watch(
  () => filters.value.type,
  (value) => {
    if (
      value === "all" &&
      ["distance", "duration"].includes(filters.value.sort)
    ) {
      filters.value.sort = "date";
      ElMessage.info("已恢复按日期排序");
    }
  },
);

const passengers = computed(() => [
  ...new Set(store.items.map((item) => item.name).filter(Boolean)),
]);
const albumChoices = computed(() => [
  ...new Map(
    store.items
      .flatMap((item) => item.albums)
      .map((context) => [context.id, context]),
  ).values(),
]);
const memoryChoices = computed(() => [
  ...new Map(
    store.items
      .flatMap((item) => item.memories)
      .map((context) => [context.id, context]),
  ).values(),
]);

// Cache Pinyin index per ticket key for instant fuzzy Pinyin search
const pinyinCache = new Map<string, string>();
function matchesQuery(item: WalletTicket, query: string): boolean {
  const raw = `${item.title} ${item.from} ${item.to} ${item.code} ${item.name} ${item.comments || ""}`.toLowerCase();
  if (raw.includes(query)) return true;
  if (/^[a-z\s]+$/.test(query)) {
    let py = pinyinCache.get(item.key);
    if (!py) {
      py = pinyin(`${item.from} ${item.to} ${item.name}`, {
        toneType: "none",
        separator: "",
        v: true,
      }).toLowerCase();
      pinyinCache.set(item.key, py);
    }
    if (py.includes(query.replace(/\s+/g, ""))) return true;
  }
  return false;
}

const filtered = computed(() =>
  store.items
    .filter((item) => {
      const f = filters.value;
      const query = search.value.trim().toLowerCase();
      if (query && !matchesQuery(item, query)) return false;

      if (selectedYear.value) {
        const y = item.date_time?.slice(0, 4) || "";
        if (selectedYear.value === "unknown") {
          if (/^\d{4}$/.test(y)) return false;
        } else if (y !== selectedYear.value) {
          return false;
        }
      }

      if (
        contextId.value &&
        !(
          contextKind.value === "album"
            ? item.albums
            : [...item.memories, ...item.candidates]
        ).some((context) => context.id === contextId.value)
      )
        return false;

      const date = item.date_time?.slice(0, 10) || "";
      if ((f.start && date < f.start) || (f.end && date > f.end)) return false;
      if (
        route.query.start &&
        (!item.date_time ||
          new Date(item.date_time).getTime() <
            new Date(String(route.query.start)).getTime())
      )
        return false;
      if (
        route.query.end &&
        (!item.date_time ||
          new Date(item.date_time).getTime() >=
            new Date(String(route.query.end)).getTime())
      )
        return false;
      if (f.person && item.name !== f.person) return false;
      if (f.album && !item.albums.some((context) => context.id === f.album))
        return false;
      if (f.memory && !item.memories.some((context) => context.id === f.memory))
        return false;
      const linked = !!(item.albums.length || item.memories.length);
      if ((f.linked === "yes" && !linked) || (f.linked === "no" && linked))
        return false;
      if (["train", "flight"].includes(f.type) && item.type !== f.type)
        return false;
      if (
        ["highspeed", "normal"].includes(f.type) &&
        (item.type !== "train" ||
          /^[GDC]/i.test(item.code.trim()) !== (f.type === "highspeed"))
      )
        return false;
      return true;
    })
    .sort((a, b) =>
      filters.value.sort === "date"
        ? (b.date_time || "").localeCompare(a.date_time || "") ||
          a.key.localeCompare(b.key)
        : sortValue(b) - sortValue(a),
    ),
);

const selectedItems = computed(() =>
  filtered.value.filter((item) => selected.value.includes(item.key)),
);

const visibleGroups = computed(() => {
  const monthly = filters.value.sort === "date";
  const totals = new Map<string, number>();
  const groups = new Map<
    string,
    { key: string; title: string; total: number; items: WalletTicket[] }
  >();
  for (const item of filtered.value) {
    const key = monthly ? item.date_time?.slice(0, 7) || "unknown" : "all";
    totals.set(key, (totals.get(key) || 0) + 1);
  }
  for (const item of filtered.value.slice(0, visibleLimit.value)) {
    const key = monthly ? item.date_time?.slice(0, 7) || "unknown" : "all";
    if (!groups.has(key))
      groups.set(key, {
        key,
        title:
          key === "all"
            ? `全部票根 · ${sortLabels[filters.value.sort]}`
            : key === "unknown"
              ? "日期待补充"
              : `${key.slice(0, 4)} 年 ${Number(key.slice(5))} 月`,
        total: totals.get(key) || 0,
        items: [],
      });
    groups.get(key)!.items.push(item);
  }
  return [...groups.values()];
});

const exportItems = computed(() =>
  exportOnly.value.length
    ? exportOnly.value
    : selected.value.length
      ? selectedItems.value
      : filtered.value,
);
const exportTrainCount = computed(
  () => exportItems.value.filter((item) => item.type === "train").length,
);
const exportSkippedCount = computed(
  () => exportItems.value.length - exportTrainCount.value,
);

watch(exportOpen, (value) => {
  if (!value) exportOnly.value = [];
});

function exportSingle(item: WalletTicket) {
  exportOnly.value = [item];
  exportOpen.value = true;
}

const chips = computed(() =>
  (Object.keys(defaults()) as Array<keyof ReturnType<typeof defaults>>)
    .filter(
      (key) =>
        filters.value[key] !== defaults()[key] &&
        !(
          key === "type" &&
          ["highspeed", "normal", "flight", "transport"].includes(
            filters.value.type,
          )
        ),
    )
    .map((key) => ({
      key,
      label:
        key === "type"
          ? (
              {
                transport: "全部交通",
                train: "全部火车票",
                flight: "机票",
                highspeed: "高铁/动车",
                normal: "普速列车",
              } as Record<string, string>
            )[filters.value[key]] || filters.value[key]
          : key === "linked"
            ? filters.value[key] === "yes"
              ? "已串联经历"
              : "未串联经历"
            : key === "album"
              ? albumChoices.value.find(
                  (context) => context.id === filters.value[key],
                )?.title || "相册"
              : key === "memory"
                ? memoryChoices.value.find(
                    (context) => context.id === filters.value[key],
                  )?.title || "回忆"
                : key === "sort"
                  ? sortLabels[filters.value[key]]
                  : filters.value[key],
    })),
);

const filterCount = computed(() => chips.value.length);

const trainInitial = computed(() =>
  editing.value
    ? {
        ...legacyTicket(editing.value),
        train_code: editing.value.code,
        dateTime: editing.value.date_time?.replace("T", " "),
        totalRunningTime: editing.value.duration,
      }
    : {},
);

const flightInitial = computed(() =>
  editing.value
    ? {
        id: editing.value.id,
        flight_code: editing.value.code,
        departure_city: editing.value.from,
        arrival_city: editing.value.to,
        date_time: editing.value.date_time,
        name: editing.value.name,
        price: editing.value.price,
        total_running_time: editing.value.duration,
        total_mileage: editing.value.distance,
        comments: editing.value.comments,
      }
    : {},
);

watch(
  [
    filters,
    search,
    selectedYear,
    contextId,
    () => route.query.start,
    () => route.query.end,
  ],
  () => {
    if (selected.value.length) ElMessage.info("条件已改变，已清空选择");
    selected.value = [];
    visibleLimit.value = 50;
  },
  { deep: true },
);

watch(selecting, (value) => ui.setSelectionActive(value));

let routeTimer: ReturnType<typeof setTimeout>;
watch(
  () => route.fullPath,
  () => {
    clearTimeout(routeTimer);
    routeTimer = setTimeout(async () => {
      if (route.path !== "/ticket") return;
      if (
        route.query.ticket_id &&
        ["train", "flight"].includes(String(route.query.ticket_type))
      ) {
        const reference: TicketRef = {
          type: String(route.query.ticket_type) as SupportedTicketType,
          id: String(route.query.ticket_id),
        };
        const query = { ...route.query };
        delete query.ticket_id;
        delete query.ticket_type;
        const failure = await router.replace({ query });
        if (failure || route.path !== "/ticket") return;
        detailRef.value = reference;
        detailOpen.value = true;
      }
      if (route.query.add === "true") {
        typeOpen.value = true;
        const query = { ...route.query };
        delete query.add;
        void router.replace({ query }).then(() => {
          typeOpen.value = true;
        });
      }
    }, 0);
  },
  { immediate: true },
);

let loadedTicketRevision = -1;
let syncedTicketsDomainRev = -1;

async function ensureTicketsFresh() {
  const targetDomainRev = revisionStore.revisions.tickets;
  if (
    !store.hasLoaded ||
    store.stale ||
    loadedTicketRevision !== store.revision ||
    syncedTicketsDomainRev !== targetDomainRev
  ) {
    await store.fetch();
    loadedTicketRevision = store.revision;
    syncedTicketsDomainRev = targetDomainRev;
  }
}

onMounted(async () => {
  await ensureTicketsFresh();
  await nextTick();
  const main = document.querySelector<HTMLElement>(".ts-main-scroll");
  if (main) main.scrollTop = store.scrollPositions.get(route.fullPath) || 0;
});

onBeforeRouteLeave(() => {
  const main = document.querySelector<HTMLElement>(".ts-main-scroll");
  if (main) store.scrollPositions.set(route.fullPath, main.scrollTop);
});

onActivated(async () => {
  ui.setSelectionActive(selecting.value);
  await ensureTicketsFresh();
  await nextTick();
  const main = document.querySelector<HTMLElement>(".ts-main-scroll");
  if (main) main.scrollTop = store.scrollPositions.get(route.fullPath) || 0;
});

onDeactivated(() => ui.setSelectionActive(false));
onBeforeUnmount(() => {
  clearTimeout(routeTimer);
  ui.setSelectionActive(false);
});

function openDetail(item: TicketRef) {
  if (selecting.value) {
    toggle(ticketKey(item));
    return;
  }
  detailRef.value = item;
  detailOpen.value = true;
}

function associate(items: TicketRef[]) {
  associationTickets.value = items;
  associationOpen.value = true;
}

function beginSelection() {
  selecting.value = true;
  selected.value = [];
}

function toggle(key: string) {
  selected.value = selected.value.includes(key)
    ? selected.value.filter((value) => value !== key)
    : [...selected.value, key];
}

function openFilters() {
  draft.value = { ...filters.value };
  filterOpen.value = true;
}

function applyFilters() {
  if (
    draft.value.start &&
    draft.value.end &&
    draft.value.start > draft.value.end
  ) {
    ElMessage.warning("结束日期不能早于开始日期");
    return;
  }
  filters.value = { ...draft.value };
  filterOpen.value = false;
}

function resetFilters() {
  filters.value = defaults();
  search.value = "";
}

function removeFilter(key: keyof ReturnType<typeof defaults>) {
  filters.value[key] = defaults()[key];
}

function clearContext() {
  const query = { ...route.query };
  delete query.album_id;
  delete query.memory_id;
  delete query.start;
  delete query.end;
  void router.replace({ query });
}

function sortValue(item: WalletTicket) {
  return filters.value.sort === "distance"
    ? ticketDistance(item)
    : filters.value.sort === "duration"
      ? ticketDuration(item)
      : Number(item.price ?? -1);
}

function ticketDistance(item: WalletTicket) {
  return item.distance || store.stats[item.key]?.distance_km || 0;
}

function ticketDuration(item: WalletTicket) {
  return item.duration || store.stats[item.key]?.duration_minutes || 0;
}

function startNew(type: SupportedTicketType) {
  typeOpen.value = false;
  editing.value = null;
  if (type === "train") trainOpen.value = true;
  else flightOpen.value = true;
}

function editTicket(item: WalletTicket) {
  editing.value = item;
  if (item.type === "train") trainOpen.value = true;
  else flightOpen.value = true;
}

function legacyTicket(item: WalletTicket) {
  return {
    id: item.id,
    type: item.type,
    from: item.from,
    to: item.to,
    trainCode: item.code,
    name: item.name,
    date: item.date_time?.slice(0, 10) || "",
    time: item.date_time?.slice(11, 16) || "",
    dateTime: item.date_time || "",
    price: item.price ?? 0,
    seatType: item.seat_type,
    carriage: item.carriage,
    seatNumber: item.seat_num,
    berthType: item.berth_type,
    discountType: item.discount_type,
    distance: item.distance,
    totalRunningTime: item.duration,
    duration: `${Math.floor(item.duration / 60)}小时${item.duration % 60}分钟`,
    comments: item.comments,
  };
}

async function saved(ref: TicketRef, isNew: boolean) {
  trainOpen.value = false;
  flightOpen.value = false;
  await store.changed();
  if (isNew && contextId.value && !journey.value) {
    try {
      await ticketWalletApi.link([ref], {
        kind: contextKind.value,
        id: contextId.value,
        title: "",
      });
      await store.changed();
    } catch {
      ElMessage.warning("票据已保存，关联未成功，请重试");
      associate([ref]);
    }
  }
  ElMessage.success("票据已保存");
}

async function saveTrain(data: TicketFormData) {
  if (saving.value) return;
  saving.value = true;
  try {
    const payload = {
      train_code: data.train_code,
      departure_station: data.from,
      arrival_station: data.to,
      date_time: data.dateTime,
      name: data.name,
      price: data.price,
      carriage: data.carriage,
      seat_num: data.seatNumber,
      berth_type: data.berthType,
      seat_type: data.seatType,
      discount_type: data.discountType,
      total_mileage: data.distance,
      total_running_time: data.totalRunningTime,
      comments: data.comments,
    };
    const isNew = !editing.value;
    const result = editing.value
      ? await ticketService.updateTicket(editing.value.id, payload)
      : (await ticketService.createTicket(payload)).data;
    await saved({ type: "train", id: String(result.id) }, isNew);
  } catch {
    ElMessage.error("保存失败，输入已保留");
  } finally {
    saving.value = false;
  }
}

async function saveFlight(data: FlightTicketFormData) {
  if (saving.value) return;
  saving.value = true;
  try {
    const isNew = !editing.value;
    const result = editing.value
      ? await ticketService.updateFlightTicket(editing.value.id, data)
      : await ticketService.createFlightTicket(data);
    await saved({ type: "flight", id: String(result.id) }, isNew);
  } catch {
    ElMessage.error("保存失败，输入已保留");
  } finally {
    saving.value = false;
  }
}

async function deleteTickets(items: WalletTicket[]) {
  if (busy.value || !items.length) return;
  try {
    await ElMessageBox.confirm(
      `删除 ${items.length} 张票据？将解除所有关联，原票照片、相册和回忆会保留。`,
      "删除票据",
      { confirmButtonText: "删除", cancelButtonText: "取消", type: "warning" },
    );
  } catch {
    return;
  }
  busy.value = true;
  const results = await Promise.allSettled(
    items.map((item) => ticketWalletApi.remove(item)),
  );
  const failed = items.filter(
    (_, index) => results[index]?.status === "rejected",
  );
  selected.value = failed.map((item) => item.key);
  if (
    items.some(
      (item) => detailRef.value && ticketKey(detailRef.value) === item.key,
    ) &&
    !failed.some((item) => item.key === ticketKey(detailRef.value!))
  )
    detailOpen.value = false;
  await store.changed();
  busy.value = false;
  if (failed.length)
    ElMessage.warning(
      `删除成功 ${items.length - failed.length} 张，失败 ${failed.length} 张，可重试`,
    );
  else ElMessage.success("删除成功");
}

function openPaper(item: WalletTicket) {
  paperTicket.value = item;
  paperStyle.value = /^[ZTK]\d|^\d{4}$/i.test(item.code.trim())
    ? "red"
    : "blue";
  paperOpen.value = true;
}

function openPhoto(id: string) {
  photo.value = {
    id,
    url: toServerUrl(`/api/medias/${id}/file`),
    thumbnail: thumbnailUrl(id),
    preview: thumbnailUrl(id, "medium"),
    srcset: "",
    timestamp: 0,
    albumIds: [],
    file_type: "image",
    filename: id,
  };
  photoOpen.value = true;
}

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function backendData(item: WalletTicket) {
  const base = {
    date_time: item.date_time,
    price: item.price,
    name: item.name,
    total_mileage: item.distance,
    total_running_time: item.duration,
    comments: item.comments,
    photo_id: item.photo_id,
  };
  return item.type === "train"
    ? {
        ...base,
        train_code: item.code,
        departure_station: item.from,
        arrival_station: item.to,
        carriage: item.carriage || "",
        seat_num: item.seat_num || "",
        seat_type: item.seat_type || "",
        berth_type: item.berth_type,
        discount_type: item.discount_type,
        stop_stations: item.stop_stations,
      }
    : {
        ...base,
        flight_code: item.code,
        departure_city: item.from,
        arrival_city: item.to,
      };
}

function exportData(format: "json" | "csv") {
  const items = exportItems.value;
  if (!items.length) return;
  const records = items.map((item) => ({
    id: item.id,
    type: item.type,
    ...backendData(item),
  }));
  let value: string;
  if (format === "json")
    value = JSON.stringify({ version: 1, items: records }, null, 2);
  else {
    const columns = [...new Set(records.flatMap((item) => Object.keys(item)))];
    const cell = (value: unknown) => {
      let text = String(value ?? "");
      if (/^[=+@-]/.test(text)) text = `'${text}`;
      return `"${text.replaceAll('"', '""')}"`;
    };
    value =
      "\uFEFF" +
      [
        columns.map(cell).join(","),
        ...records.map((item) =>
          columns
            .map((key) => cell((item as Record<string, unknown>)[key]))
            .join(","),
        ),
      ].join("\r\n");
  }
  download(
    new Blob([value], {
      type: format === "json" ? "application/json" : "text/csv;charset=utf-8",
    }),
    `票夹_${new Date().toISOString().slice(0, 10)}.${format}`,
  );
  exportOpen.value = false;
}

async function exportPng(items: WalletTicket[] = exportItems.value) {
  if (busy.value) return;
  const trains = items.filter((item) => item.type === "train");
  if (!trains.length) return;
  busy.value = true;
  exportProgress.value = 0;
  try {
    for (let index = 0; index < trains.length; index++) {
      exportTicket.value = trains[index]!;
      await nextTick();
      if (!paperRef.value) throw new Error("票面未加载");
      paperRef.value.exporting = true;
      await nextTick();
      const element = paperRef.value.wrapper;
      if (!element) throw new Error("票面未加载");
      const url = await toPng(element, {
        pixelRatio: 2,
        width: 856,
        height: 540,
        backgroundColor: "#fff",
      });
      const link = document.createElement("a");
      link.href = url;
      link.download = `火车票_${trains[index]!.code}_${trains[index]!.date_time?.slice(0, 10)}.png`;
      link.click();
      exportProgress.value = Math.round(((index + 1) / trains.length) * 100);
    }
    exportOpen.value = false;
    ElMessage.success(`已导出 ${trains.length} 张纪念票面`);
  } catch {
    ElMessage.error("图片导出失败，请重试");
  } finally {
    busy.value = false;
    exportTicket.value = null;
  }
}

async function importFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  busy.value = true;
  try {
    const result = await ticketWalletApi.importFile(file);
    await store.changed();
    if (result.failed)
      ElMessage.warning(
        `导入成功 ${result.success} 张，失败 ${result.failed} 张`,
      );
    else ElMessage.success(`导入完成，共 ${result.success} 张`);
  } catch {
    ElMessage.error("导入失败，请检查文件格式");
  } finally {
    input.value = "";
    busy.value = false;
  }
}
</script>

<style scoped>
.ticket-add {
  background: var(--ts-journal-action);
  color: white;
}
.ticket-add:hover {
  background: var(--ts-journal-action-hover);
  color: white;
}

.empty-ticket-mask {
  -webkit-mask-image:
    radial-gradient(circle 6px at 0px 50%, transparent 95%, #000 100%),
    radial-gradient(circle 6px at 100% 50%, transparent 95%, #000 100%);
  -webkit-mask-composite: source-in;
  mask-image:
    radial-gradient(circle 6px at 0px 50%, transparent 95%, #000 100%),
    radial-gradient(circle 6px at 100% 50%, transparent 95%, #000 100%);
  mask-composite: intersect;
}

.wallet-view-enter-active {
  transition:
    opacity 240ms ease,
    transform 280ms cubic-bezier(0.22, 1, 0.36, 1);
}
.wallet-view-leave-active {
  transition:
    opacity 130ms ease,
    transform 130ms ease;
}
.wallet-view-enter-from {
  opacity: 0;
  transform: translateY(8px) scale(0.994);
}
.wallet-view-leave-to {
  opacity: 0;
  transform: translateY(-4px) scale(0.996);
}

@keyframes ticketRiseIn {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
.ticket-stagger-item {
  animation: ticketRiseIn 340ms cubic-bezier(0.22, 1, 0.36, 1) both;
  animation-delay: var(--stagger-delay, 0ms);
}

@media (prefers-reduced-motion: reduce) {
  .ticket-stagger-item {
    animation: none !important;
  }
}
</style>
