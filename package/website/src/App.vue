<!-- src/App.vue -->
<template>
  <el-config-provider :locale="zhCn">
    <!-- 动态渲染当前路由对应的布局 -->
    <component :is="currentLayout" />
    <NavigationFeedback />
    <PwaInstallPrompt />
    <DesktopUpdatePrompt />
    <DesktopLegacyPrompt />
    <MobileUpdatePrompt />
    <UploadCenter v-if="token" />
  </el-config-provider>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
// 导入所有布局组件
import MainLayout from '@/layouts/MainLayout.vue';
import BlankLayout from '@/layouts/BlankLayout.vue';
import { provideTheme } from '@/composables/useTheme';
import { provideNavItems } from '@/composables/useNavItems';
import { useUserStore } from '@/stores/user';
import { useNotificationStore } from '@/stores/notificationStore';
import { useAlbumStore } from '@/stores/albumStore';
import { useTicketWalletStore } from '@/stores/ticketWalletStore';
import { useTicketStore } from '@/stores/ticketStore';
import { usePhotoStore, usePhotosPageStore } from '@/stores/photoStore';
import {
  ENRICHMENT_PHOTO_TASKS,
  STRUCTURAL_PHOTO_TASKS,
  useDataRevisionStore,
} from '@/stores/dataRevisionStore';
import { invalidateLocationMetadata } from '@/utils/locationMetadataCache';
import { useGalleryBackup } from '@/composables/useGalleryBackup';
import { isMobileApp } from '@/config/server';
import { App as CapacitorApp } from '@capacitor/app';
import { useNotificationSSE } from '@/composables/useNotificationSSE';
import PwaInstallPrompt from '@/components/PwaInstallPrompt.vue';
import DesktopUpdatePrompt from '@/components/DesktopUpdatePrompt.vue';
import DesktopLegacyPrompt from '@/components/DesktopLegacyPrompt.vue';
import MobileUpdatePrompt from '@/components/MobileUpdatePrompt.vue';
import UploadCenter from '@/components/UploadCenter.vue';
import NavigationFeedback from '@/components/NavigationFeedback.vue';
import zhCn from 'element-plus/es/locale/lang/zh-cn';
// 🚨 关键：确保调用了 provideTheme()
const {
  isDarkMode,
  currentTheme,
  themeStyle,
  themeColors,
  setMode,
  setTheme
} = provideTheme();
provideNavItems();

const route = useRoute();

// 布局映射：路由 meta.layout 对应实际布局组件
const layoutMap = {
  main: MainLayout,   // 主布局（默认）
  blank: BlankLayout  // 空白布局
};

// 计算当前要渲染的布局（默认使用主布局）
const currentLayout = computed(() => {
  // 从路由 meta 中获取布局类型，未指定则默认主布局
  const layoutType = route.meta.layout as 'main' | 'blank' || undefined;
  return layoutMap[layoutType] || MainLayout;
});

// Wire the unified notification SSE channel. The token ref watches the Pinia
// user store, so a logout / re-login automatically disconnects / reconnects
// without us having to manage EventSource lifetimes by hand. This single
// channel carries both task.* (live) and notification.* (persisted) events.
const userStore = useUserStore();
const notifyStore = useNotificationStore();
const albumStore = useAlbumStore();
const photoStore = usePhotoStore();
const photosPageStore = usePhotosPageStore();
const revisionStore = useDataRevisionStore();
const token = computed(() => userStore.token);
const walletStore = useTicketWalletStore();
watch(token, () => {
  walletStore.reset();
  revisionStore.reset();
});
watch(() => walletStore.revision, () => { useTicketStore().lastFetchTime = 0; });
const galleryBackup = useGalleryBackup();
const sseEnabled = ref(false);

watch(
  token,
  (val) => {
    sseEnabled.value = !!val;
    if (val) {
      // Pull persisted unread notifications on (re)login.
      notifyStore.fetchUnread();
    }
  },
  { immediate: true }
);

// Native gallery backup is deliberately kicked from app lifecycle events.
// The persisted cursor makes every run cheap and resumes safely after the OS
// kills the WebView midway through a large gallery.
if (isMobileApp()) {
  void galleryBackup.initialize().then(() => galleryBackup.runBackup());
  void CapacitorApp.addListener('appStateChange', ({ isActive }) => {
    if (isActive && userStore.token) void galleryBackup.runBackup();
  });
}

function processNotificationEvents(items: Array<{ event: string; data: any }>) {
  revisionStore.observeTaskEvents(items);

  let structuralType: string | null = null;
  const scannedAlbumIds = new Set<string>();
  let hasAlbumScan = false;
  let hasFilterEnrichment = false;
  let hasLocationEnrichment = false;
  let hasTicketChange = false;

  for (const { event, data } of items) {
    if (event === 'hello') {
      if (data?.revisions) {
        revisionStore.applyServerRevisions(data.revisions);
      }
      notifyStore.handleEvent(event, data);
      continue;
    }
    if (event === 'domain.rev') {
      if (data?.revisions) {
        revisionStore.applyServerRevisions(data.revisions);
      }
      const changedDomains: string[] = Array.isArray(data?.domains) ? data.domains : [];
      if (changedDomains.includes('locations')) {
        hasLocationEnrichment = true;
      }
      if (changedDomains.includes('tickets')) {
        hasTicketChange = true;
      }
      if (data?.source === 'rest' && changedDomains.includes('photos')) {
        structuralType = structuralType || 'REST_MUTATION';
      }
      continue;
    }

    notifyStore.handleEvent(event, data);

    const taskCompleted =
      event.startsWith('task.') &&
      String(data?.status || '').toLowerCase() === 'completed';
    if (!taskCompleted) continue;

    const taskType = String(data?.type || '');
    if (taskType === 'SCAN_ALBUM') {
      hasAlbumScan = true;
      const albumId = data?.payload?.album_id;
      if (albumId) scannedAlbumIds.add(String(albumId));
    } else if (STRUCTURAL_PHOTO_TASKS.has(taskType)) {
      structuralType = taskType;
      hasLocationEnrichment = true;
    } else if (ENRICHMENT_PHOTO_TASKS.has(taskType)) {
      hasFilterEnrichment = true;
      if (taskType === 'EXTRACT_METADATA' || taskType === 'REBUILD_METADATA') {
        hasLocationEnrichment = true;
      }
      if (taskType === 'RECOGNIZE_TICKET' || taskType === 'ASSOCIATE_JOURNEYS') {
        hasTicketChange = true;
      }
    }
  }

  if (hasLocationEnrichment) {
    invalidateLocationMetadata();
  }
  if (hasTicketChange) {
    walletStore.invalidate();
  }
  if (hasFilterEnrichment && !structuralType) {
    // Enrichment tasks only invalidate filter option TTL; they must NOT rebuild timeline grids.
    photoStore.invalidateFiltersCache?.();
    photosPageStore.invalidateFiltersCache?.();
  }
  if (structuralType) {
    photoStore.markDataStale(structuralType);
    photosPageStore.markDataStale(structuralType);
  }
  if (hasAlbumScan) {
    if (!revisionStore.isScanBurstActive) {
      void albumStore.fetchAlbums({ force: true });
    }
    for (const albumId of scannedAlbumIds) {
      photoStore.markDataStale('SCAN_ALBUM', albumId);
    }
    if (scannedAlbumIds.size > 0) {
      photosPageStore.markDataStale('SCAN_ALBUM');
    }
  }
}

const sseState = useNotificationSSE({
  token,
  enabled: sseEnabled,
  onEvent: (event, data) => {
    processNotificationEvents([{ event, data }]);
  },
  onBatch: (events) => {
    processNotificationEvents(events);
  },
});

watch(
  sseState.connected,
  (isConnected) => {
    revisionStore.setSseConnected(isConnected);
  },
  { immediate: true },
);

</script>

<!-- 全局样式可移到 src/styles/main.scss，这里清空 -->
<style></style>
