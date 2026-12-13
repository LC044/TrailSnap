<!-- src/layouts/MainLayout.vue -->
<template>
  <div
    :class="[isDarkMode ? 'dark' : '']"
    :style="themeStyle"
    class="ts-app-shell ts-page-background h-screen w-full flex font-sans transition-colors duration-300 overflow-hidden"
  >
    <!-- 左侧导航栏 -->
    <Sidebar class="hidden md:flex" />

    <!-- 右侧主体内容区 -->
    <div class="ts-main-content flex-1 flex flex-col min-w-0 transition-colors duration-300 relative" id="main-content-wrapper">
      <!-- 页面内容（移动端底部留出 Tab 栏 + safe-area 高度） -->
      <main class="ts-main-scroll flex-1 min-h-0 overflow-y-auto box-border relative pb-[calc(var(--ts-tabbar-h)_+_var(--ts-safe-area-bottom))] md:pb-0">
        <router-view />
      </main>
    </div>

    <!-- 移动端底部 Tab 栏（fixed，仅 <768px 显示） -->
    <BottomNav />

    <!-- 全局 ⌘K 寻影指令台 -->
    <CommandSpotlight />

    <!-- Agent 聊天弹窗 -->
    <AgentChat v-model="isAgentOpen" />

    <!-- 通知抽屉 + 设置弹窗（全局唯一一份，由 Sidebar 的铃铛 / 移动端 BottomNav 更多 sheet 里的铃铛触发） -->
    <NotificationDrawer />
  </div>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue';
import { Capacitor, SystemBars, SystemBarsStyle } from '@capacitor/core';
// 导入侧边栏（桌面）/ 底部 Tab 栏（移动）
import BottomNav from '@/layouts/BottomNav.vue';
import Sidebar from '@/layouts/Sidebar.vue';
// AgentChat 仍用同步 import：dev 模式下 defineAsyncComponent 会让 vite 在首次打开助手时
// 现编译整条依赖链（PhotoLightbox / markdown-it / dompurify），耗时超过 e2e 的 10s 超时。
// 生产构建时，AgentChat 的重依赖（xgplayer / fabric 等）已被 PhotoLightbox / PhotoEditor
// 内部的动态 import 切到独立 chunk，不会回流到 entry，首屏体积不受影响。
import AgentChat from '@/views/agent/AgentChat.vue';
import NotificationDrawer from '@/components/NotificationDrawer.vue';
import CommandSpotlight from '@/components/CommandSpotlight.vue';
// 从根组件注入主题（避免重复 provide 导致主题状态分裂）
import { injectTheme } from '@/composables/useTheme';
import { useUiStore } from '@/stores/uiStore';
import { useOverlayStack } from '@/composables/useOverlayStack';
import '@/styles/journal-pages.css';

const uiStore = useUiStore();
const isAgentOpen = computed({
  get: () => uiStore.agentOpen,
  set: value => uiStore.setAgentOpen(value),
});
useOverlayStack(isAgentOpen, () => uiStore.closeAgent());

// 注入由 App.vue 提供的主题状态
const { isDarkMode, themeStyle } = injectTheme();

watch(isDarkMode, dark => {
  if (Capacitor.getPlatform() !== 'android') return;
  void SystemBars.setStyle({ style: dark ? SystemBarsStyle.Dark : SystemBarsStyle.Light })
    .catch(error => console.warn('Unable to update system bar style', error));
}, { immediate: true });

</script>

<style>
.ts-app-shell {
  height: 100dvh;
  --ts-journal-serif: "Songti SC", "Noto Serif CJK SC", "Source Han Serif SC", "SimSun", Georgia, serif;
}
.ts-app-shell .ts-main-scroll { scrollbar-color: var(--ts-color-border) transparent; }
@media (min-width: 768px) {
  /* 为所有常规浏览页预留稳定滚动槽，避免在短页（分类/工具箱/短设置）与长页之间切换时内容区左右跳动；全屏沉浸地图与日记本除外 */
  .ts-app-shell .ts-main-scroll:not(:has(.location-immersive, .photo-diary-mode)) {
    scrollbar-gutter: stable;
  }
}
.ts-app-shell .ts-browse-header :is(button, a):focus-visible { outline-color: var(--ts-journal-focus); }
@media (prefers-reduced-motion: reduce) {
  .ts-app-shell, .ts-app-shell .ts-main-content { transition-duration: 0s; }
}
</style>
