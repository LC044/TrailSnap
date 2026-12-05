// src/router/index.ts
import { createRouter, createWebHistory, RouteRecordRaw } from 'vue-router';
import { hasConfiguredServer, isNativeApp } from '@/config/server';
import { installNavigationFeedback } from './navigationFeedback';
import { installPageDirection } from '@/composables/usePageDirection';
import { HomePage, PhotosPage, AlbumList, TicketPage } from './commonPages';
import { loginLocation, safeAuthRedirect } from './authRedirect';
import { authService } from '@/api/auth';
import { createDemoEntry } from '@/composables/demoEntry';
import { isTvEnvironment } from '@/tv/detect';

// 路由懒加载（优化首屏性能，TS 自动推断类型）
// const AlbumPage = () => import('@/views/AlbumPage.vue');
const AlbumDetail = () => import('@/views/album/AlbumDetail.vue');
const StatisticsPage = () => import('@/views/ticket/StatisticsPage.vue');
const Settings = () => import('@/views/Settings.vue');
const PeopleList = () => import('@/views/album/people/PeopleList.vue');
const PeopleDetail = () => import('@/views/album/people/PeopleDetail.vue');
const PersonTimeline = () => import('@/views/album/people/PersonTimeline.vue');
const GroupAlbumDetail = () => import('@/views/album/people/GroupAlbumDetail.vue');
const LocationList = () => import('@/views/album/location/LocationList.vue');
const LocationDetail = () => import('@/views/album/location/LocationDetail.vue');
const ClassificationList = () => import('@/views/album/intelligent-classification/ClassificationList.vue');
const ClassificationGroupDetail = () => import('@/views/album/intelligent-classification/ClassificationGroupDetail.vue');
const ClassificationDetail = () => import('@/views/album/intelligent-classification/ClassificationDetail.vue');
const MoonJournal = () => import('@/views/moon/MoonJournal.vue');
const SearchResult = () => import('@/views/search/SearchResult.vue');
const MobileSearch = () => import('@/views/search/MobileSearch.vue');
const ToolboxHomePage = () => import('@/views/toolbox/ToolboxHomePage.vue');
const ToolWorkflowPage = () => import('@/views/toolbox/ToolWorkflowPage.vue');
const TicketEdit = () => import('@/views/More.vue');
const RecycleBinPage = () => import('@/views/RecycleBinPage.vue');

const NotFound = () => import('@/views/NotFound.vue');

const SwipeFilter = () => import('@/views/toolbox/SwipeFilter.vue');

// 路由配置：TS 类型为 RouteRecordRaw 数组，强制类型校验
const routes: RouteRecordRaw[] = [
  {
    path: '/server-settings',
    name: 'ServerSettings',
    component: () => import('@/views/ServerSettings.vue'),
    meta: { layout: 'blank', title: '服务器设置' },
  },
  {
    path: '/connect',
    redirect: to => ({ path: '/server-settings', query: { url: to.query.url } }),
  },

  // 主布局组：所有子页面都使用 MainLayout
  {
    path: '/',
    component: () => import('@/components/RouteOutlet.vue'),
    meta: { layout: 'main' }, // 标记布局类型（供 App.vue 识别）
    children: [
      { path: '', name: 'Home', component: HomePage, meta: { title: '首页', keepAlive: true, navGroup: 'home' } },
      { path: '/album', name: 'AlbumList', component: AlbumList, meta: { title: '智能相册', navGroup: 'albums' } },
      { path: '/album/:id', name: 'AlbumDetail', component: AlbumDetail, meta: { title: '相册详情', navGroup: 'albums' } },
      { path: '/album/people', name: 'PeopleList', component: PeopleList, meta: { title: '人物相册', navGroup: 'albums', desktopAICapability: 'face' } },
      { path: '/album/people/group/:ids', name: 'GroupAlbumDetail', component: GroupAlbumDetail, meta: { title: '合影相册', navGroup: 'albums', desktopAICapability: 'face' } },
      { path: '/album/people/:id/timeline', name: 'PersonTimeline', component: PersonTimeline, meta: { title: '人物时光线', navGroup: 'albums', desktopAICapability: 'face' } },
      { path: '/album/people/:id', name: 'PeopleDetail', component: PeopleDetail, meta: { title: '人物详情', navGroup: 'albums', desktopAICapability: 'face' } },
      { path: '/album/location', name: 'LocationList', component: LocationList, meta: { title: '位置相册', navGroup: 'albums' } },
      { path: '/album/location/:name', name: 'LocationDetail', component: LocationDetail, meta: { title: '位置详情', navGroup: 'albums' } },
      { path: '/album/classification', name: 'ClassificationList', component: ClassificationList, meta: { title: '智能分类', navGroup: 'albums', desktopAICapability: 'classification' } },
      // 分组名可能包含 /（如「城市建筑 / 地点」），用自定义正则吞掉斜杠
      { path: '/album/classification/group/:group(.*)', name: 'ClassificationGroup', component: ClassificationGroupDetail, meta: { title: '分类分组', navGroup: 'albums', desktopAICapability: 'classification' } },
      { path: '/album/classification/:name', name: 'ClassificationDetail', component: ClassificationDetail, meta: { title: '分类详情', navGroup: 'albums', desktopAICapability: 'classification' } },
      { path: '/moon', name: 'MoonJournal', component: MoonJournal, meta: { title: '月迹', navGroup: 'albums' } },
      { path: '/explore/relations', name: 'Relations', component: () => import('@/views/explore/RelationsPage.vue'), meta: { title: '关联探索', navGroup: 'memories' } },
      { path: '/memories', name: 'MemoryList', component: () => import('@/views/memory/MemoryList.vue'), meta: { title: '记忆', navGroup: 'memories' } },
      { path: '/daily-frame', name: 'DailyFrame', component: () => import('@/views/daily-frame/DailyFramePage.vue'), meta: { title: '一日一帧', navGroup: 'memories' } },
      { path: '/daily-frame/create', name: 'DailyFrameCreate', component: () => import('@/views/daily-frame/FilmCreatePage.vue'), meta: { title: '制作一日一帧影片', navGroup: 'memories' } },
      { path: '/daily-frame/works/:id', name: 'DailyFrameWork', component: () => import('@/views/daily-frame/WorkDetail.vue'), meta: { title: '一日一帧影片', navGroup: 'memories' } },
      { path: '/chapters', name: 'ChapterList', component: () => import('@/views/chapter/ChapterList.vue'), meta: { title: '人生章节', navGroup: 'memories' } },
      { path: '/chapters/new', name: 'ChapterCreate', component: () => import('@/views/chapter/ChapterEditor.vue'), meta: { title: '新建章节', navGroup: 'memories' } },
      { path: '/chapters/:id/edit', name: 'ChapterEdit', component: () => import('@/views/chapter/ChapterEditor.vue'), meta: { title: '编辑章节', navGroup: 'memories' } },
      { path: '/chapters/:id', name: 'ChapterDetail', component: () => import('@/views/chapter/ChapterDetail.vue'), meta: { title: '章节日记本', navGroup: 'memories' } },
      { path: '/memories/new', name: 'MemoryCreate', component: () => import('@/views/memory/MemoryCreate.vue'), meta: { title: '新建记忆', navGroup: 'memories' } },
      { path: '/memories/:id', name: 'MemoryDetail', component: () => import('@/views/memory/MemoryDetail.vue'), meta: { title: '记忆详情', navGroup: 'memories' } },
      { path: '/search/image', name: 'ImageSearch', component: () => import('@/views/search/ImageSearch.vue'), meta: { title: '以图搜图', navGroup: 'photos' } },
      { path: '/search', name: 'SearchResult', component: SearchResult, meta: { title: '搜索结果', navGroup: 'photos' } },
      { path: '/toolbox', name: 'Toolbox', component: ToolboxHomePage, meta: { title: '工具箱', navGroup: 'tools' } },
      { path: '/toolbox/similar', name: 'SimilarPhotoCleanup', component: ToolWorkflowPage, props: { kind: 'cleanup', cleanupMode: 'similar' }, meta: { title: '相似照片清理', navGroup: 'tools' } },
      { path: '/toolbox/duplicate', name: 'DuplicatePhotoCleanup', component: ToolWorkflowPage, props: { kind: 'cleanup', cleanupMode: 'duplicate' }, meta: { title: '重复照片清理', navGroup: 'tools' } },
      { path: '/toolbox/organize', name: 'OrganizePhotos', component: ToolWorkflowPage, props: { kind: 'organize' }, meta: { title: '影像整理', navGroup: 'tools' } },
      { path: '/toolbox/rename', name: 'BatchRename', component: ToolWorkflowPage, props: { kind: 'rename' }, meta: { title: '批量重命名', navGroup: 'tools' } },
      { path: '/toolbox/albums', name: 'ToolboxAlbums', component: ToolWorkflowPage, props: { kind: 'album' }, meta: { title: '按规则创建相册', navGroup: 'tools' } },
      { path: '/toolbox/time-from-filename', name: 'TimeFromFilename', component: ToolWorkflowPage, props: { kind: 'metadata' }, meta: { title: '修正拍摄信息', navGroup: 'tools' } },
      { path: '/toolbox/cleanup', name: 'ToolboxCleanup', component: ToolWorkflowPage, props: { kind: 'cleanup', cleanupMode: 'quality' }, meta: { title: '低质量照片清理', navGroup: 'tools' } },
      { path: '/toolbox/ticket-edit', name: 'TicketEdit', component: TicketEdit, meta: { title: '车票编辑', navGroup: 'tickets' } },
      { path: '/recycle-bin', name: 'RecycleBin', component: RecycleBinPage, meta: { title: '回收站', navGroup: 'more' } },
      { path: '/photos/privacy', name: 'PhotoPrivacy', component: () => import('@/views/PrivacyPage.vue'), meta: { title: '私密空间', navGroup: 'home' } },
      { path: '/photos', name: 'Photos', component: PhotosPage, meta: { title: '所有照片', keepAlive: true, navGroup: 'photos' } },
      { path: '/mobile-search', name: 'MobileSearch', component: MobileSearch, meta: { title: '搜索与助手', navGroup: 'search' } },
      { path: '/ticket', name: 'Ticket', component: TicketPage, meta: { title: '票夹', keepAlive: true, navGroup: 'tickets' } },
      { path: '/statistics', name: 'Statistics', component: StatisticsPage, meta: { title: '统计', navGroup: 'tickets' } },
      { path: '/settings', name: 'Settings', component: Settings, meta: { title: '设置', navGroup: 'more' } },
      { path: '/game', name: 'GuessCity', component: () => import('@/views/game/GuessCity.vue'), meta: { title: '猜城市', navGroup: 'tools' } },
      { path: '/agent/artifacts/:id', name: 'AgentArtifact', component: () => import('@/views/agent/ArtifactDetail.vue'), meta: { title: 'AI 旅行日志', navGroup: 'albums' } },
      { path: '/agent/actions', name: 'AgentActions', component: () => import('@/views/agent/ActionHistory.vue'), meta: { title: 'AI 操作记录', navGroup: 'albums' } },
      { path: '/agent/actions/:id', name: 'AgentActionDetail', component: () => import('@/views/agent/ActionPlanDetail.vue'), meta: { title: '确认 AI 相册方案', navGroup: 'albums' } },
    ],
  },

  {
    path: '/footprint',
    name: 'Footprint',
    component: () => import('@/views/album/location/FootprintPage.vue'),
    meta: { layout: 'blank', title: '3D 足迹地图', navGroup: 'albums' },
  },

  {
    path: '/time-compare/:sceneId',
    name: 'LocationTimeCompare',
    component: () => import('@/views/album/location/LocationTimeCompare.vue'),
    meta: { layout: 'blank', title: '地点时光对照', navGroup: 'albums' },
  },

  // Annual Report (Standalone Layout)
  {
    path: '/annual-report',
    name: 'AnnualReport',
    component: () => import('@/views/annual-report/index.vue'),
    meta: { layout: 'blank', title: '年度回忆录' },
  },

  // Swipe Filter (Standalone Layout)
  {
    path: '/swipe-filter',
    name: 'SwipeFilter',
    component: SwipeFilter,
    meta: { layout: 'blank', title: '断舍离', navGroup: 'tools' },
  },

  // 登录页面（使用空白布局）
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login/index.vue'),
    meta: { layout: 'blank', title: '登录' },
  },

  {
    path: '/register',
    name: 'Register',
    component: () => import('@/views/login/Register.vue'),
    meta: { layout: 'blank', title: '注册' },
  },

  {
    path: '/forgot-password',
    name: 'ForgotPassword',
    component: () => import('@/views/login/ForgotPassword.vue'),
    meta: { layout: 'blank', title: '找回密码' },
  },

  // 电视端（大屏 / 遥控器）：单一入口，内部「屏幕栈」由 tvEngine 自己管，
  // 不走 vue-router 子路由——遥控器返回要能精确回退，用路由会把焦点状态打散。
  {
    path: '/tv',
    name: 'TvApp',
    component: () => import('@/tv/TvApp.vue'),
    meta: { layout: 'blank', title: '行影集 · 电视端' },
  },

  // 404 页面（使用空白布局）
  {
    path: '/:pathMatch(.*)*', // 匹配所有未定义路由
    name: 'NotFound',
    component: NotFound,
    meta: { layout: 'blank', title: '页面未找到' },
  },
];

// 创建路由实例
const router = createRouter({
  //history: createWebHistory(import.meta.env.BASE_URL), // 读取环境变量中的基础路径
  history: createWebHistory(),
  routes,
  // 可选：路由切换时滚动到顶部
  scrollBehavior: () => ({ top: 0 }),
});

import { useUserStore } from '@/stores/user';

installNavigationFeedback(router);
installPageDirection(router);

// 可选：路由守卫 - 动态设置页面标题
router.beforeEach(async (to, from, next) => {
  // 电视端：所有访问自动进入 /tv 大屏界面，由 TvApp 内部处理连接与登录。
  // 必须放在最前：电视上没有触摸、没有浏览器地址栏，任何手机端路由都会让用户卡死。
  if (isTvEnvironment()) {
    if (!to.path.startsWith('/tv')) {
      next({ path: '/tv', query: to.query });
    } else {
      next();
    }
    return;
  }

  if (to.meta.title) {
    document.title = to.meta.title as string;
  }

  const userStore = useUserStore();
  const whiteList = ['/login', '/register', '/forgot-password', '/server-settings', '/404'];

  if (isNativeApp() && !hasConfiguredServer() && !['/server-settings'].includes(to.path)) {
    next({ path: '/server-settings', query: { redirect: to.fullPath } });
    return;
  }

  if (userStore.token) {
    if (to.path === '/login') {
      next(safeAuthRedirect(to.query.redirect));
    } else {
      next();
    }
  } else {
    if (whiteList.includes(to.path) || to.path.startsWith('/annual-report')) { // Allow annual report for now or specific public pages
      next();
    } else {
      // Explicit public demo entry: authenticate before loading the login view.
      // The server, rather than the query parameter, decides whether this is a demo.
      if (!isNativeApp() && to.query.demo === '1') {
        // Fetch target view code while authentication is in flight. Importing
        // a lazy route does not mount it or start its authenticated data calls.
        for (const record of to.matched) {
          const load = record.components?.default;
          if (typeof load === 'function') void Promise.resolve(load()).catch(() => {});
        }
        try {
          const status = await authService.getAuthStatus({ silentError: true });
          const enterDemo = createDemoEntry(async () => {
            if (!await userStore.login({ username: 'trailsnap', password: 'trailsnap' })) throw new Error('Demo session was not created');
          }, async () => {});
          if (await enterDemo(status)) { next(); return; }
        } catch {
          userStore.clearSession();
          next(loginLocation(to.fullPath, true));
          return;
        }
      }
      next(loginLocation(to.fullPath));
    }
  }
});

export default router;
