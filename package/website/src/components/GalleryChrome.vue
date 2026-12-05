<!--
  照片画廊公共壳：美术馆纸本骨架屏 + 柔和错误恢复态。
-->
<template>
  <!-- Skeleton Loader (Initial Load) -->
  <div v-if="loading && photos.length === 0" class="absolute inset-0 z-10 bg-[var(--ts-color-page)] py-4">
    <div class="mb-4 flex items-center gap-3">
      <div class="h-7 w-28 rounded-full bg-[var(--ts-color-surface-muted)] animate-pulse" />
      <div class="h-px flex-1 bg-[var(--ts-color-divider)]" />
    </div>
    <div class="grid grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2.5 md:gap-4">
      <div
        v-for="i in 20"
        :key="i"
        class="aspect-[4/3] rounded-[14px] bg-[var(--ts-color-surface-muted)] animate-pulse"
        :style="{ animationDelay: `${(i % 6) * 90}ms` }"
      />
    </div>
  </div>

  <!-- Error State -->
  <div v-if="error" class="absolute inset-0 z-10 flex flex-col items-center justify-center bg-[var(--ts-color-page)] px-6">
    <div class="ts-surface max-w-sm p-6 text-center space-y-4">
      <p class="text-[var(--ts-color-danger)] font-medium text-sm">{{ error }}</p>
      <button
        type="button"
        @click="$emit('retry')"
        class="ts-button ts-button-primary lm-sheen mx-auto"
      >
        <RefreshCcw class="w-4 h-4" />
        <span>重新显影</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { RefreshCcw } from 'lucide-vue-next';

defineProps<{
  loading: boolean;
  error: string | null;
  photos: any[];
}>();

defineEmits<{
  (e: 'retry'): void;
}>();
</script>
