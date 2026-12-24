<template>
  <section
    ref="slideEl"
    :data-chapter-index="chapterIndex"
    :aria-label="`${chapterCode} ${eyebrow}`"
    class="story-slide relative w-full h-[100dvh] min-h-[100dvh] shrink-0 snap-start snap-always overflow-hidden flex flex-col justify-center items-center px-4 sm:px-7 md:px-12 pt-[4.75rem] sm:pt-20 pb-5 sm:pb-8 select-none"
    :class="{ 'is-active': isVisible }"
  >
    <!-- Per-Scene Real Photo Ambient Backlight -->
    <div v-if="bgPhoto" class="pointer-events-none absolute inset-0 -z-10 overflow-hidden" aria-hidden="true">
      <img
        :src="bgPhoto"
        alt=""
        class="w-full h-full object-cover scale-125 blur-[72px] saturate-150 opacity-20 dark:opacity-35 transition-opacity duration-1000"
        loading="lazy"
      />
      <div class="absolute inset-0 bg-gradient-to-b from-[#F4EFE6]/80 via-[#F4EFE6]/60 to-[#EFE8DC]/90 dark:from-[#090A0D]/80 dark:via-[#090A0D]/55 dark:to-[#090A0D]/90" />
    </div>

    <!-- Subtle Optical Viewfinder CornerTicks -->
    <div class="pointer-events-none absolute inset-4 sm:inset-7 z-0 hidden sm:block opacity-25 dark:opacity-20" aria-hidden="true">
      <span class="absolute top-0 left-0 w-3.5 h-3.5 border-t border-l border-gray-800 dark:border-amber-200" />
      <span class="absolute top-0 right-0 w-3.5 h-3.5 border-t border-r border-gray-800 dark:border-amber-200" />
      <span class="absolute bottom-0 left-0 w-3.5 h-3.5 border-b border-l border-gray-800 dark:border-amber-200" />
      <span class="absolute bottom-0 right-0 w-3.5 h-3.5 border-b border-r border-gray-800 dark:border-amber-200" />
    </div>

    <div
      class="story-slide-inner relative z-10 w-full mx-auto flex flex-col h-full max-h-[860px] min-h-0"
      :class="wide ? 'max-w-5xl' : 'max-w-4xl'"
    >
      <!-- Literary Editorial Masthead Line -->
      <div
        v-if="!hideHeader"
        class="story-reveal shrink-0 flex items-center justify-between gap-3 mb-2 sm:mb-4 pb-1.5 border-b border-gray-900/10 dark:border-white/10"
        style="--reveal-delay: 40ms"
      >
        <div class="inline-flex items-baseline gap-2.5 min-w-0">
          <span class="ar-mono text-[11px] font-semibold tracking-[0.14em] text-amber-700 dark:text-amber-300/90 shrink-0">
            {{ chapterCode }} / {{ totalChapters }}
          </span>
          <span class="text-gray-400 dark:text-gray-600">·</span>
          <span class="ar-serif text-xs sm:text-sm tracking-[0.08em] text-gray-700 dark:text-gray-300 truncate">
            {{ eyebrow }}
          </span>
        </div>
        <slot name="header-extra" />
      </div>

      <!-- Main Scene Canvas -->
      <div class="story-content-scroll flex-1 min-h-0 flex flex-col overflow-y-auto overflow-x-hidden pr-0.5">
        <div class="my-auto w-full py-1">
          <slot :active="isVisible" />
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useIntersectionObserver } from '@vueuse/core'

const props = withDefaults(
  defineProps<{
    chapterIndex: number
    chapterCode: string
    eyebrow: string
    totalChapters?: string
    wide?: boolean
    hideHeader?: boolean
    bgPhoto?: string | null
  }>(),
  {
    totalChapters: '16',
    wide: true,
    hideHeader: false,
    bgPhoto: null,
  },
)

const emit = defineEmits<{
  enter: [index: number]
}>()

const slideEl = ref<HTMLElement | null>(null)
const isVisible = ref(props.chapterIndex === 0)

useIntersectionObserver(
  slideEl,
  ([entry]) => {
    if (entry?.isIntersecting) {
      isVisible.value = true
      emit('enter', props.chapterIndex)
    }
  },
  { threshold: 0.45 },
)
</script>

<style scoped>
.story-content-scroll {
  scrollbar-width: none;
}
.story-content-scroll::-webkit-scrollbar {
  display: none;
}

.story-slide :deep(.story-reveal) {
  opacity: 0;
  transform: translateY(20px);
  transition:
    opacity 760ms cubic-bezier(0.22, 1, 0.36, 1),
    transform 760ms cubic-bezier(0.22, 1, 0.36, 1);
  transition-delay: var(--reveal-delay, 0ms);
}

.story-slide.is-active :deep(.story-reveal) {
  opacity: 1;
  transform: translateY(0);
}

@media (prefers-reduced-motion: reduce) {
  .story-slide :deep(.story-reveal) {
    opacity: 1 !important;
    transform: none !important;
    transition: none !important;
  }
}
</style>
