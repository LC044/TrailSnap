// src/tv/tvEngine.ts
// 电视端界面引擎（alpha2.0）。
//
// 信息架构（用户逐条校对过的版本）：
//   首页：往年今天 → 照片 / 相册 / 足迹 / AI 记忆（四张同款卡片并排）→ 智能分类 → 具体人物
//   顶部：只藏搜索（往上按到顶才出现），设置/连接状态这类没意义的信息全部去掉
//   照片：服务器端筛选（按范围自适应条件）+ 排序（和筛选同一套版式，不再用弹窗）
//   相册：只有「我的相册」（网页版相册）
//   人物：个人 / 合影（网页版人物）
//   足迹：区县 / 城市 / 省份 / 景区 × 网格 / 时间轴 / 统计（对齐网页版「位置」）
//   记忆：我的记忆 / 待确认（网页版记忆）
//
// 设计约束（改之前先读）：
// 1. 焦点引擎自维护 focusEl，不依赖 document.activeElement。
// 2. 每屏的按键列表由 .frow 分组得到；[data-hrow] 内并排的几行算「一条视觉带」，▲▼ 整条跳。
//    —— 反面教材：往年今天原来把「大图 + 右侧年份列」绑成一条带，结果 ▼ 直接跳过了整列。
// 3. 竖向列表用 [data-vlist]，▲▼ 逐条走、◀ 回左边那块。
// 4. 网格行（.cgrid/.gridrow）走到行尾继续按 ▶ 会进下一行，否则分类一多就卡在行尾。
// 5. 电视上只做「看 / 搜 / 播」，任何必须回手机端才能完成的操作都不放进菜单。

import { albumService } from '@/api/album'
import { agentApi } from '@/api/agent'
import { classificationService, clipClassificationService } from '@/api/classification'
import { faceApi } from '@/api/face'
import { footprintApi } from '@/api/footprint'
import { locationService } from '@/api/location'
import { memoryApi } from '@/api/memory'
import { photoApi } from '@/api/photo'
import searchService from '@/api/search'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { toServerUrl } from '@/config/server'
import { discoverTrailSnapServers } from '@/config/serverConnection'
import type { FilterOptions, Photo } from '@/types/album'
import type { MemoryItem } from '@/types/memory'

export interface TvEngineDeps {
  /** 连接服务器并登录；失败时抛错，由引擎显示提示 */
  login: (server: string, user: string, pass: string) => Promise<void>
  /** 退出登录（只清 token，不动本机保存的帐密） */
  logout: () => void
  /** 退出应用（真机走 Capacitor，网页端给个占位） */
  exitApp: () => void
  /** 服务器地址（用于展示） */
  serverLabel: () => string
  /** 本机是否已有登录态（有 token 就不再让人重输密码） */
  hasSession: () => boolean
}

export interface TvEngine {
  destroy: () => void
  pressBack: () => void
}

/* 筛选 / 排序已经是页面内的浮层（openInline），不再各自占一屏，
   所以这里没有 filter / sort 两个屏了。 */
const SCREENS = [
  'login', 'home', 'photos', 'albums', 'persons', 'memories', 'cats',
  'footprint', 'albumdetail', 'search', 'viewer',
] as const
type ScreenName = typeof SCREENS[number]

const TITLES: Record<string, string> = {
  login: '登录', home: '首页', photos: '所有照片', albums: '我的相册', persons: '具体人物', cats: '智能分类',
  memories: 'AI 记忆', footprint: '足迹', albumdetail: '详情',
  search: '搜索', viewer: '查看',
}

const CRED_KEY = 'trailsnap.tv.credential'
const BG_KEY = 'trailsnap.tv.loginbg'
const BG_IMG = 'trailsnap.tv.loginimg'
const PREFS_KEY = 'trailsnap.tv.prefs'

const PAL = ['#0a84ff', '#ff9f0a', '#30d158', '#bf5af2', '#64d2ff', '#ff453a', '#5e5ce6', '#ffd60a']

type PlaceLevel = 'city' | 'province' | 'district' | 'scene'

interface AlbumCard { id: string; name: string; count: number; cover: string; type?: string }
interface PersonCard { id: string; name: string; count: number; cover: string; face?: number[] | null }
interface GroupCard { key: string; names: string; count: number; cover: string; ids: string[] }
/** 智能分类的一个「细分类别」（就是网页版 分类 页面里的一张卡） */
interface CatCard {
  name: string; count: number; cover?: string
  /** 服务器上这条分类对应的标签 id：按 id 取明细才准（按名字的 tag 参数服务器根本不认） */
  tagId?: string
  /** 属于哪个组（人物 / 自然风景 / 美食饮品 …），和网页版一致 */
  group?: string
}
/** 分类组：网页版「分类」页的第一层 */
interface CatGroup { name: string; cats: CatCard[]; cover: string }
interface PlaceCard {
  name: string; level: PlaceLevel; count: number; cover: string; sceneId?: string
  /** 首末拍摄日期与记录天数（/api/location-stats/places 的 top_places 带回来） */
  first?: string; last?: string; days?: number
  /** 卡片右上角的小胶囊：不填就按最后一次拍摄的年月显示 */
  badge?: string
}

function esc(s: unknown): string {
  return String(s == null ? '' : s).replace(/[&<>"]/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string))
}

function hostOf(url: string): string {
  return String(url || '').replace(/^https?:\/\//i, '').replace(/\/+$/, '')
}

function photoTime(p: Photo): number {
  const raw = (p.photo_time || '') as string
  const t = raw ? new Date(raw).getTime() : 0
  return Number.isFinite(t) ? t : 0
}

function coverOf(p?: Photo | null): string {
  return p && p.id ? thumbnailUrl(p.id) : ''
}

const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

function dayLabel(ts: number): string {
  const d = new Date(ts)
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${WEEK[d.getDay()]}`
}
function monthLabel(ts: number): string {
  const d = new Date(ts)
  return `${d.getFullYear()}年${d.getMonth() + 1}月`
}
function yearLabel(ts: number): string {
  return `${new Date(ts).getFullYear()}年`
}
function ymd(ts: number) {
  const d = new Date(ts)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
/** 任意日期值 → `2026-11-29`（拿不到就空串），用来把时间轴节点按天对齐 */
function dateKeyOf(v: any): string {
  const d = v instanceof Date ? v : new Date(String(v || ''))
  return Number.isNaN(d.getTime()) ? '' : ymd(d.getTime())
}

export function createTvEngine(root: HTMLElement, deps: TvEngineDeps): TvEngine {
  const q = <T extends Element = HTMLElement>(sel: string) => root.querySelector(sel) as T | null
  const qa = (sel: string) => Array.from(root.querySelectorAll<HTMLElement>(sel))

  const S: Record<string, HTMLElement | null> = {}
  SCREENS.forEach(name => { S[name] = q(`#tv-s-${name}`) })

  /* ================= 本机记住的登录信息 =================
     安全说明：这里刻意不把密码写进 localStorage。
     WebView 的 localStorage 是明文文件，任何拿到设备或能注入脚本的人都能读走密码；
     电视又是长期通电、家里多人共用的设备，风险比手机更高。
     现在只持久化「服务器地址 + 用户名」，密码仅在本次运行的内存里保留，
     下次开机需要在登录页重新输入（电视遥控器输一次密码，成本可以接受）。 */
  function loadCred(): { server: string; user: string; pass: string } | null {
    try {
      const raw = localStorage.getItem(CRED_KEY)
      if (!raw) return null
      const o = JSON.parse(raw)
      if (!o || typeof o !== 'object') return null
      return {
        server: String(o.server || ''),
        user: String(o.user || ''),
        // 兼容老版本残留：即使旧记录里存了 pass 也直接丢弃，不再回填到输入框
        pass: '',
      }
    } catch {
      return null
    }
  }
  function saveCred() {
    try {
      localStorage.setItem(CRED_KEY, JSON.stringify({
        server: FIELDS.server, user: FIELDS.user, at: Date.now(),
      }))
    } catch { /* 隐私模式或配额满，忽略 */ }
  }
  function clearCred() {
    try { localStorage.removeItem(CRED_KEY) } catch { /* ignore */ }
  }

  /** 播放间隔等偏好 */
  function loadPrefs(): { interval: number } {
    try {
      const o = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}')
      const n = Number(o?.interval)
      return { interval: [2000, 3000, 5000, 8000, 12000].includes(n) ? n : 5000 }
    } catch { return { interval: 5000 } }
  }
  function savePrefs() {
    try { localStorage.setItem(PREFS_KEY, JSON.stringify({ interval: VIEW.interval })) } catch { /* ignore */ }
  }

  let CRED = loadCred()
  const FIELDS = CRED
    ? { server: CRED.server, user: CRED.user, pass: CRED.pass }
    : { server: deps.serverLabel() || '', user: '', pass: '' }
  let LOGGED = false
  let FOUND = false
  let FOUND_LIST: { name: string; url: string }[] = []

  /* ================= 数据 ================= */
  const DATA = {
    /** 首页「最近照片」用的最近 160 张 */
    photos: [] as Photo[],
    albums: [] as AlbumCard[],
    people: [] as PersonCard[],
    groups: [] as GroupCard[],
    cats: [] as CatCard[],
    /** 分类组（人物 / 自然风景 / 美食饮品 …）：网页版「分类」页的第一层 */
    catGroups: [] as CatGroup[],
    /** 历史上的今天：只保留月日真正相同、且不是今年的照片 */
    otd: [] as Photo[],
    /** AI 生成的记忆（已确认 + 候选） */
    memories: [] as MemoryItem[],
    /** 网页版「照片」左上角那排筛选条件（整库维度） */
    filterOpts: null as FilterOptions | null,
    /** 整库区县清单（/api/locations?level=district）：筛选里的第三级地点条件用。
     *  /api/stats/filters 只给到城市，区县得单独问一次，否则「地点」永远只能是市级。 */
    districts: [] as { name: string; count: number }[],
    /** 首页足迹一栏：照片最多的几个城市 */
    fpTop: [] as PlaceCard[],
    /** 全库统计 */
    stats: null as null | {
      countries: number; provinces: number; cities: number; districts: number
      gpsPhotos: number; visits: number
    },
    memCounts: { confirmed: 0, candidate: 0 } as Record<'confirmed' | 'candidate', number>,
    total: 0,
    loading: false,
    error: '',
  }

  /** 电视屏上缩略图必须用 medium（预览大图），small 是列表用的 480px 小图，
   *  放到 1080p/4K 上会糊成一片。 */
  function thumb(id: string, size: 'small' | 'medium' = 'medium'): string {
    return id ? thumbnailUrl(id, size) : ''
  }
  function imgHtml(src: string, cls = ''): string {
    if (src) return `<img${cls ? ` class="${cls}"` : ''} src="${esc(src)}" alt="" loading="lazy" decoding="async">`
    return `<span class="tv-ph${cls ? ` ${cls}` : ''}"></span>`
  }

  /* ---- 地点：一律市 + 区县两级 ----
     只写「安庆市」等于没说；用户要找的是「安庆市 · 大观区」这种能定位到区县的写法。
     metadata 里的 city 偶尔会是「中华人民共和国」这类脏值，直接忽略。 */
  function cleanPlace(v: unknown): string {
    const t = String(v ?? '').trim()
    if (!t) return ''
    if (/^(中华人民共和国|中国|China)$/i.test(t)) return ''
    return t
  }
  function placeLabel(mi: any, sep = ' · '): string {
    const city = cleanPlace(mi?.city)
    const dist = cleanPlace(mi?.district)
    const prov = cleanPlace(mi?.province)
    if (city && dist && dist !== city) return city + sep + dist
    if (city) return city
    if (dist) return dist
    return prov
  }
  function placeOfPhoto(p: any): string {
    return placeLabel((p && p.metadata_info) || {})
  }
  /** 播放器信息行要写全：省 · 市 · 区县（层级重复的自动去掉）。
   *  只写「安庆市」等于没说，只写「大观区」也不知道在哪个市。 */
  function placeFull(mi: any): string {
    const out: string[] = []
    const add = (v: string) => { if (v && !out.includes(v)) out.push(v) }
    add(cleanPlace(mi?.province))
    add(cleanPlace(mi?.city))
    add(cleanPlace(mi?.district))
    return out.join(' · ')
  }

  /** 实况照片 / 视频的播放地址（这两个类型在列表里只有一张封面，动起来才是原样）。
   *  注意两个类型走的是不同接口，不能混用：
   *    live_photo → /api/medias/{id}/video   （服务器把实况图里的那 2 秒视频抽出来）
   *    video      → /api/medias/{id}/file    （原始 mp4 本体）
   *  实测普通视频请求 /video 会直接 500，实况图请求 /file 拿到的是静态 jpg，
   *  所以这里必须按 file_type 分开，否则「视频在电视上播不了」。 */
  function motionUrl(p: any): string {
    const id = p?.id
    if (!id) return ''
    return toServerUrl(fileKind(p) === 'video' ? `/api/medias/${id}/file` : `/api/medias/${id}/video`)
  }
  function fileKind(p: any): 'image' | 'video' | 'live_photo' {
    const t = String(p?.file_type || 'image')
    return t === 'video' ? 'video' : t === 'live_photo' ? 'live_photo' : 'image'
  }
  /** 缩略图右上角的类型角标：实况 / 视频时长 */
  function kindBadge(p: any): string {
    const k = fileKind(p)
    if (k === 'live_photo') return '<em class="flive"><i></i>实况</em>'
    if (k === 'video') {
      const d = Math.round(Number(p?.duration || 0))
      const mm = Math.floor(d / 60), ss = String(d % 60).padStart(2, '0')
      return `<em class="fvid">▶ ${mm}:${ss}</em>`
    }
    return ''
  }

  async function loadCore() {
    DATA.loading = true
    DATA.error = ''
    const now = new Date()
    const [albumsR, photosR, tagsR, clipR, peopleR, statsR, otdR, memR, candR, filtR, cntR, fpR, ovR, distR] = await Promise.allSettled([
      albumService.getAlbums(0, 80),
      albumService.getAllPhotos(0, 160),
      classificationService.getTags(0, 500),
      clipClassificationService.list(),
      faceApi.listIdentities(1, 100),
      albumService.getTimelineStats(),
      // 后端按「同月同日 + AI 评分排序 + 相似去重」挑；limit 给大一点，
      // 再去掉演示模式补进来的随机照片（月日对不上的），确保「往年今天」全是真的。
      photoApi.getOnThisDayPhotos({ month: now.getMonth() + 1, day: now.getDate(), limit: 60 }),
      memoryApi.list('confirmed', 0, 16),
      memoryApi.list('candidate', 0, 8),
      albumService.getFilterOptions(),
      memoryApi.counts(),
      locationService.getLocations('city', 0, 10),
      footprintApi.overview(null),
      locationService.getLocations('district', 0, 500),
    ])

    if (photosR.status === 'fulfilled') DATA.photos = photosR.value || []
    else DATA.error = '照片加载失败，检查服务器连接'

    if (albumsR.status === 'fulfilled') {
      DATA.albums = (albumsR.value || []).map((a: any) => ({
        id: String(a.id),
        name: String(a.name || '未命名相册'),
        count: Number(a.photo_count ?? a.photos_count ?? a.count ?? 0) || 0,
        type: String(a.type || ''),
        cover: coverOf(a.cover),
      }))
    }

    /* ---- 智能分类：和网页版同一套标准 ----
       以前电视端拿的是 /api/tags 的扁平标签表（yolo 检测标签 + clip 标签混在一起），
       于是「美食」只有一张卡，点进去也没有中餐 / 火锅 / 烧烤 这些细分；
       网页版用的是 /api/tags/clip/categories 的「组 + 类别」两层结构。
       现在两层都用它：第一层 10 个组，第二层就是这个组里的细分类别。 */
    if (clipR.status === 'fulfilled') {
      const d: any = clipR.value || {}
      const groups: string[] = (d.groups || []).map((g: any) => String(g || '').trim()).filter(Boolean)
      // /api/tags 的 id 就是分类的 tag_id：用它把封面挂上（分类接口本身不带封面）
      const coverById = new Map<string, string>()
      if (tagsR.status === 'fulfilled') {
        for (const t of (tagsR.value || []) as any[]) {
          const cv = coverOf(t.cover)
          if (t?.id && cv) coverById.set(String(t.id), cv)
        }
      }
      const cards: CatCard[] = ((d.categories || []) as any[])
        .filter(c => c && c.enabled !== false)
        .map((c: any) => {
          const tagId = String(c.tag_id || '')
          return {
            name: String(c.name || '').trim(),
            count: Number(c.count || 0) || 0,
            tagId,
            group: String((c.groups || [])[0] || ''),
            cover: coverById.get(tagId) || '',
          }
        })
        .filter(c => !!c.name)
        .sort((a, b) => b.count - a.count)
      DATA.cats = cards
      // 空组（例如还没建过自定义规则）不摆出来，免得点进去是空的
      DATA.catGroups = groups
        .map(g => {
          const cs = cards.filter(c => c.group === g)
          return { name: g, cats: cs, cover: (cs.find(c => c.cover) || {}).cover || '' }
        })
        .filter(g => g.cats.length > 0)
      DATA.catGroups.forEach((g, i) => { (g as any).color = PAL[i % PAL.length] })
      DATA.cats.forEach((c, i) => { (c as any).color = PAL[i % PAL.length] })
    }

    if (peopleR.status === 'fulfilled') {
      DATA.people = (peopleR.value || [])
        .filter((p: any) => !p.is_hidden)
        .map((p: any, i: number) => ({
          id: String(p.id),
          name: String(p.identity_name || p.name || `人物 ${i + 1}`),
          // 演示库只给 face_count（人脸数），部分版本才有 photo_count
          count: Number(p.photo_count ?? p.count ?? p.face_count ?? 0) || 0,
          cover: (p.cover && p.cover.id) ? thumbnailUrl(p.cover.id, 'medium') : '',
          // 人脸框（归一化 x1/y1/x2/y2），用来把头像裁成「一张脸」而不是一张整图
          face: (p.cover_photo && p.cover_photo.face_rect) || null,
        }))
    }

    if (statsR.status === 'fulfilled') {
      const st: any = statsR.value
      DATA.total = Number(st?.total ?? st?.total_photos ?? 0) || 0
    }
    if (!DATA.total) DATA.total = DATA.photos.length

    if (otdR.status === 'fulfilled') {
      DATA.otd = pickOnThisDay((otdR.value as Photo[]) || [])
    }

    const mems: MemoryItem[] = []
    for (const r of [memR, candR]) {
      if (r.status !== 'fulfilled') continue
      const items = ((r.value as any)?.items || []) as MemoryItem[]
      for (const m of items) if (m?.id && !mems.some(x => x.id === m.id)) mems.push(m)
    }
    DATA.memories = mems

    if (filtR.status === 'fulfilled') DATA.filterOpts = (filtR.value as FilterOptions) || null
    if (distR.status === 'fulfilled') {
      DATA.districts = ((distR.value || []) as any[])
        .map((d: any) => ({ name: cleanPlace(d?.name), count: Number(d?.count ?? 0) || 0 }))
        .filter(d => !!d.name)
    }
    if (cntR.status === 'fulfilled') {
      const c = (cntR.value || {}) as any
      DATA.memCounts = {
        confirmed: Number(c.confirmed ?? 0) || 0,
        candidate: Number(c.candidate ?? 0) || 0,
      }
    }

    if (fpR.status === 'fulfilled') {
      DATA.fpTop = ((fpR.value || []) as any[]).map((p: any) => ({
        name: String(p.name || ''),
        level: 'city' as PlaceLevel,
        count: Number(p.count ?? 0) || 0,
        cover: coverOf(p.cover),
      })).filter(p => !!p.name).slice(0, 8)
    }
    if (ovR.status === 'fulfilled') {
      const s: any = ovR.value?.summary || ovR.value || {}
      DATA.stats = {
        countries: Number(s.country_count ?? 0) || 0,
        provinces: Number(s.province_count ?? 0) || 0,
        cities: Number(s.city_count ?? 0) || 0,
        districts: Number(s.district_count ?? 0) || 0,
        gpsPhotos: Number(s.gps_photo_count ?? 0) || 0,
        visits: Number(s.visit_count ?? 0) || 0,
      }
    }

    DATA.loading = false
  }

  /** 「往年今天」只保留月/日真正相同的照片。
   *  服务端在演示模式下会用随机照片补满 limit（避免空页），不筛掉的话
   *  电视上就会出现「12 年前的今天」摆着一张上周拍的猫。 */
  function pickOnThisDay(list: Photo[]): Photo[] {
    const now = new Date()
    const m = now.getMonth() + 1
    const d = now.getDate()
    const seen = new Set<string>()
    return list.filter(p => {
      if (!p?.id || seen.has(p.id)) return false
      const t = photoTime(p)
      if (!t) return false
      const dt = new Date(t)
      if (dt.getMonth() + 1 !== m || dt.getDate() !== d) return false
      if (dt.getFullYear() >= now.getFullYear()) return false
      seen.add(p.id)
      return true
    })
  }

  /** 分类封面：每个分类取一张照片，作为菜单卡片的虚化背景。
   *  单独拉、单独回填，不阻塞首页；只改 background-image，不重排 DOM。 */
  async function loadCatCovers() {
    const targets = DATA.cats.filter(c => !c.cover).slice(0, 20)
    const paint = (name: string, url: string) => {
      qa('[data-catbg]').forEach(node => {
        if (node.getAttribute('data-catbg') !== name) return
        ;(node as HTMLElement).style.backgroundImage = `url('${url}')`
      })
    }
    await Promise.allSettled(targets.map(async c => {
      try {
        const list = await classificationService.getTagPhotos(c.name, 0, 1)
        const id = (list as Photo[])?.[0]?.id
        if (!id) return
        c.cover = thumb(id, 'small')
        paint(c.name, c.cover)
        // 组卡自己没有封面：借组里第一张拿到的类别封面
        const g = DATA.catGroups.find(x => x.name === c.group)
        if (g && !g.cover) { g.cover = c.cover; paint(g.name, c.cover) }
      } catch { /* 单个分类没封面不影响整体 */ }
    }))
  }

  /* ================= 焦点引擎 ================= */
  let focusEl: HTMLElement | null = null
  /** 上一次真正画上焦点环的元素：取消焦点只碰它，不再全文档扫 .is-focus */
  let paintedEl: HTMLElement | null = null
  let groups: HTMLElement[][] = []
  let gi = 0
  let ci = 0
  const POS: Record<string, { g: number; c: number }> = {}
  let stack: ScreenName[] = ['login']

  function curScreen(): HTMLElement | null {
    return q('.screen.active')
  }
  function curName(): ScreenName {
    return (curScreen()?.getAttribute('data-screen') || 'login') as ScreenName
  }
  function modalOpen(): boolean {
    return !!q('#tv-modal')?.classList.contains('open')
  }
  function dockOpen(): boolean {
    return !!q('#tv-dock')?.classList.contains('open')
  }
  function isVis(el: HTMLElement): boolean {
    const m = q('#tv-modal')
    if (m && m.contains(el) && !m.classList.contains('open')) return false
    let n: HTMLElement | null = el
    while (n && n !== document.body) {
      if (n.style && n.style.display === 'none') return false
      if (n.classList?.contains('screen') && !n.classList.contains('active')) return false
      n = n.parentElement
    }
    return true
  }

  function collect() {
    const hosts: HTMLElement[] = []
    if (modalOpen()) {
      const m = q('#tv-modal')
      if (m) hosts.push(m)
    } else {
      const dk = q('#tv-dock')
      if (dk && dk.classList.contains('open')) hosts.push(dk)
      const scr = curScreen()
      if (scr) hosts.push(scr)
    }
    const rows: HTMLElement[] = []
    hosts.forEach(h => {
      Array.from(h.querySelectorAll<HTMLElement>('.frow')).filter(isVis).forEach(r => rows.push(r))
    })
    /* 一个 .f 只能属于一个分组。
       以前这里直接 rows.map(r => r.querySelectorAll('.f'))，而工具带里嵌着子行
       （.frow.phtools 里又套了 .frow.chips.phtabs），父行会把子行的 chip 一起收进来 ——
       同一个 chip 同时出现在父组和子组里，ensure() 每次都先在父组里把它找回来，
       于是「按 ▼」永远落回同一颗 chip，遥控器按多少次都不动（用户实测连按 14 次纹丝不动）。
       现在按「最近的 .frow 祖先是不是自己」分家：一个元素只归一组。 */
    groups = rows.map(r => Array.from(r.querySelectorAll<HTMLElement>('.f')).filter(isVis)
      .filter(el => el.closest('.frow') === r))
      .filter(g => g.length > 0)
    // 不在任何 .frow 里的卡片也要收进来。
    // 足迹的 NO.01 头条大卡、统计页的地方排行、以及各种单独摆的按钮，
    // 以前因为「找不到所在的 .frow」被整组丢掉 —— 表现就是遥控器怎么按都选不中。
    // 这里给每个落单的卡片补一个只有它自己的组，方向键靠几何位置照样能走到。
    hosts.forEach(h => {
      Array.from(h.querySelectorAll<HTMLElement>('.f')).filter(isVis).forEach(el => {
        if (el.closest('.frow')) return
        groups.push([el])
      })
    })
    if (gi >= groups.length) gi = groups.length - 1
    if (gi < 0) gi = 0
    if (groups[gi] && ci >= groups[gi].length) ci = groups[gi].length - 1
    if (ci < 0) ci = 0
  }

  /** el 相对 rootEl 内容区的偏移。
   *  以前是顺着 offsetParent 一层层加 offsetTop/offsetLeft —— 但 offsetParent 指的是
   *  「最近的定位祖先」，rootEl 自己不在这条链上时（容器没设 position:relative，
   *  比如 .yplist / .chips），算出来的是「相对更外层定位祖先」的偏移，数值大得离谱，
   *  于是年份列表一打开就被滚到中间偏后，滚到哪儿全不对。
   *  改成直接量盒子：可视位置差 + 容器自身的滚动量，任何容器都对。 */
  /** 当前画布缩放比（fit() 写入）。getBoundingClientRect 拿到的是缩放后的物理像素，
   *  而 scrollTop / offsetHeight 是未缩放的 CSS 像素，两者混用必须除掉这个系数。 */
  let SCALE = 1

  function offsetOf(el: HTMLElement, rootEl: HTMLElement) {
    const a = el.getBoundingClientRect()
    const b = rootEl.getBoundingClientRect()
    const k = SCALE || 1
    return {
      x: (a.left - b.left) / k + (rootEl.scrollLeft || 0),
      y: (a.top - b.top) / k + (rootEl.scrollTop || 0),
    }
  }

  function scrollToFocus(el: HTMLElement) {
    const sc = el.closest('.pscroll')
    if (sc) {
      const p = offsetOf(el, sc as HTMLElement)
      const top = p.y
      const bottom = p.y + el.offsetHeight
      const pad = 26
      const headroom = 54
      if (top - pad < sc.scrollTop) sc.scrollTop = Math.max(0, top - pad - headroom)
      else if (bottom + pad > sc.scrollTop + sc.clientHeight) sc.scrollTop = bottom + pad - sc.clientHeight
    }
    // 横向滚动：chips 条 / 横滑货架 / 竖向小列表
    let sh = el.parentElement
    while (sh && sh !== document.body) {
      const cls = sh.classList
      if (cls) {
        if (sh.scrollHeight > sh.clientHeight + 4 && cls.contains('vscroll')) {
          const sy = offsetOf(el, sh).y
          const h = el.offsetHeight
          if (sy < sh.scrollTop + 4) sh.scrollTop = Math.max(0, sy - 8)
          else if (sy + h > sh.scrollTop + sh.clientHeight - 4) sh.scrollTop = sy + h - sh.clientHeight + 8
        }
        if (sh.scrollWidth > sh.clientWidth + 4 &&
          (cls.contains('shelf') || cls.contains('chips') || cls.contains('vstrip') ||
            cls.contains('ipgroups') || cls.contains('ipvals'))) {
          const sx = offsetOf(el, sh).x
          const w = el.offsetWidth
          if (sx < sh.scrollLeft + 16) sh.scrollLeft = Math.max(0, sx - 40)
          else if (sx + w > sh.scrollLeft + sh.clientWidth - 16) sh.scrollLeft = sx + w - sh.clientWidth + 40
          break
        }
      }
      sh = sh.parentElement
    }
  }

  function rectOf(el: HTMLElement) {
    return el.getBoundingClientRect()
  }
  function midOf(el: HTMLElement) {
    const r = rectOf(el)
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 }
  }

  function paint() {
    const el = groups[gi] && groups[gi][ci]
    if (paintedEl && paintedEl !== el) {
      paintedEl.classList.remove('is-focus')
      paintedEl = null
    }
    if (!el) { focusEl = null; return }
    focusEl = el
    if (!el.classList.contains('is-focus')) el.classList.add('is-focus')
    paintedEl = el
    scrollToFocus(el)
  }

  function ensure() {
    const live = !!focusEl && document.body.contains(focusEl) && isVis(focusEl)
    collect()
    if (live && focusEl) {
      let hit = false
      for (let i = 0; i < groups.length; i++) {
        const j = groups[i].indexOf(focusEl)
        if (j >= 0) { gi = i; ci = j; hit = true; break }
      }
      if (!hit) focusEl = null
    }
    paint()
  }

  function savePos() {
    POS[curName()] = { g: gi, c: ci }
  }

  function bandMembers(hrow: HTMLElement): number[] {
    const out: number[] = []
    for (let i = 0; i < groups.length; i++) {
      const e = groups[i][0]
      if (e && e.closest && e.closest('[data-hrow]') === hrow) out.push(i)
    }
    return out
  }

  function jumpToGroup(idx: number, dir: string) {
    const g = groups[idx]
    if (!g || !g.length) return
    gi = idx
    ci = (dir === 'left' || dir === 'up') ? g.length - 1 : 0
    paint()
    savePos()
  }

  function buildBands() {
    const list: number[][] = []
    const keys: (HTMLElement | null)[] = []
    const of: number[] = []
    for (let i = 0; i < groups.length; i++) {
      const e = groups[i][0]
      const hr = (e && e.closest) ? e.closest('[data-hrow]') as HTMLElement | null : null
      let at = hr ? keys.indexOf(hr) : -1
      if (at < 0) { list.push([i]); keys.push(hr); at = list.length - 1 }
      else list[at].push(i)
      of[i] = at
    }
    return { list, of }
  }

  /** 上下走到头了：把焦点挪到相邻的「行」上（网格换行靠这个，否则分类一多就卡在行尾） */
  function stepBand(dir: 'up' | 'down') {
    const bands = buildBands()
    const b = bands.of[gi] + (dir === 'down' ? 1 : -1)
    if (b < 0 || b >= bands.list.length) return false
    const cur = midOf(focusEl || groups[gi][ci])
    let best: { g: number; c: number } | null = null
    let bestScore = Infinity
    bands.list[b].forEach((g2) => {
      const els = groups[g2]
      if (els[0] && (els[0].classList.contains('chip') || els[0].classList.contains('tab'))) {
        let on = 0
        for (let i = 0; i < els.length; i++) { if (els[i].classList.contains('on')) { on = i; break } }
        if (bestScore > 0) { bestScore = 0; best = { g: g2, c: on } }
        return
      }
      let lo = Infinity
      els.forEach(e => { lo = Math.min(lo, rectOf(e).left) })
      els.forEach((e, j) => {
        const c = midOf(e)
        let sc = Math.abs(c.x - cur.x)
        if (cur.x < lo - 48) sc += 420
        if (sc < bestScore) { bestScore = sc; best = { g: g2, c: j } }
      })
    })
    if (!best) return false
    gi = (best as { g: number }).g
    ci = (best as { c: number }).c
    return true
  }

  /** 网格行走到行尾：接着按 ▶ 落到下一行的第一个（◀ 落到上一行最后一个） */
  function wrapGrid(dir: 'left' | 'right') {
    const row = groups[gi] && groups[gi][0]?.closest('.frow') as HTMLElement | null
    if (!row) return false
    const isGrid = row.classList.contains('cgrid') || row.classList.contains('gridrow')
    if (!isGrid) return false
    const bands = buildBands()
    const b = bands.of[gi] + (dir === 'right' ? 1 : -1)
    if (b < 0 || b >= bands.list.length) return false
    const target = bands.list[b][0]
    gi = target
    ci = dir === 'right' ? 0 : groups[target].length - 1
    return true
  }

  function move(dir: 'up' | 'down' | 'left' | 'right') {
    ensure()
    if (!groups.length) return
    const g = groups[gi]
    if (!g || !g.length) return
    const rowEl = (g[0].closest('.frow') as HTMLElement) || g[0]
    const hrow = (rowEl.closest('[data-hrow]') as HTMLElement) || null
    const isVlist = rowEl.hasAttribute('data-vlist')
    const inDock = !!q('#tv-dock')?.contains(rowEl)

    // 筛选面板三种行（页签 / 分组 / 取值）都是普通横排，方向键按常规走即可：
    // ▲ 从取值回分组、再回到页签；再往上就离开面板，正好落在「筛选条件 / 排序」按钮上。

    if (dir === 'left' || dir === 'right') {
      /* 拍摄日历的年份/月份步进器：◀▶ 是「切上一年/月、下一年/月」，
         不是把焦点挪到别的按钮 —— 正好解决「年份一行铺不下、遥控器够不着」的问题。 */
      if (focusEl && focusEl.getAttribute('data-act') === 'calstep') {
        const g = focusEl.getAttribute('data-group') as 'heatyear' | 'heatmonth'
        if (g === 'heatyear' || g === 'heatmonth') {
          calStep(g, dir === 'right' ? 1 : -1)
          return
        }
      }
      if (isVlist) {
        if (dir === 'right') return
        const mem = hrow ? bandMembers(hrow) : []
        const at = mem.indexOf(gi)
        if (at > 0) { jumpToGroup(mem[at - 1], 'left'); return }
        if (stepBand('up')) { paint(); savePos(); return }
        return
      }
      const n = ci + (dir === 'right' ? 1 : -1)
      if (n >= 0 && n < g.length) { ci = n; paint(); savePos(); return }
      if (hrow) {
        const mem2 = bandMembers(hrow)
        const at2 = mem2.indexOf(gi) + (dir === 'right' ? 1 : -1)
        if (at2 >= 0 && at2 < mem2.length) { jumpToGroup(mem2[at2], dir); return }
      }
      if (wrapGrid(dir)) { paint(); savePos(); return }
      return
    }

    if (isVlist) {
      const n2 = ci + (dir === 'down' ? 1 : -1)
      if (n2 >= 0 && n2 < g.length) { ci = n2; paint(); savePos(); return }
      // 竖列走到头：往上退回同一横向带里的左邻（首页大图），
      // 而不是直接去拉顶部搜索条 —— 那会让人以为"按错了"
      if (dir === 'up' && hrow) {
        const mem = bandMembers(hrow)
        const at0 = mem.indexOf(gi)
        if (at0 > 0) { jumpToGroup(mem[at0 - 1], 'up'); return }
      }
    }

    const bands = buildBands()
    const b1 = bands.of[gi] + (dir === 'down' ? 1 : -1)
    if (b1 < 0 || b1 >= bands.list.length) {
      // 已经在这一屏最上面了：再往上按，从顶部拉出搜索条
      if (dir === 'up' && !inDock && !modalOpen() && curName() !== 'login' && curName() !== 'viewer') {
        openDock(true)
      }
      return
    }
    if (!stepBand(dir)) return
    if (dockOpen() && focusEl && !q('#tv-dock')?.contains(groups[gi][ci])) {
      closeDock(false)
    }
    paint()
    savePos()
  }

  /* ================= 顶部悬浮条（只有搜索） =================
     「设置」在电视上没有意义（页面里只有服务器地址和播放间隔），已整屏删除；
     但换账号还得有个入口，所以在悬浮条右侧留一颗小的「退出登录」，
     不占主界面，只有把焦点顶到最上面才看得到。 */
  let dockTimer = 0
  function renderDock() {
    const dk = q('#tv-dock')
    if (!dk) return
    dk.innerHTML =
      '<div class="frow dockrow" data-row="顶部">' +
      `<button class="dockbtn wide f" data-act="open" data-page="search" data-label="搜索">` +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="10.8" cy="10.8" r="6.6"/><path d="M15.7 15.7 20.6 20.6"/></svg>' +
      '<span class="dbt"><b>搜索照片</b><small>说一句话，或问 AI</small></span></button>' +
      `<button class="dockbtn slim f" data-act="logout" data-label="退出登录">` +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M15 8.4V6.2a2 2 0 0 0-2-2H6.6a2 2 0 0 0-2 2v11.6a2 2 0 0 0 2 2H13a2 2 0 0 0 2-2v-2.2"/><path d="M10.6 12h8.2M16.4 9.4 19 12l-2.6 2.6"/></svg>' +
      '<span class="dbt"><b>退出</b><small>换账号</small></span></button>' +
      '</div>'
  }
  function openDock(focusFirst = true) {
    const dk = q('#tv-dock')
    if (!dk || dockOpen()) return
    renderDock()
    dk.classList.add('open')
    ensure()
    if (focusFirst) {
      gi = 0; ci = 0; focusEl = groups[0]?.[0] || null
      paint()
    }
    clearTimeout(dockTimer)
    // 没在操作就自己收起来，别一直占着屏幕
    dockTimer = window.setTimeout(() => {
      if (dockOpen() && !q('#tv-dock')?.contains(focusEl)) closeDock(false)
    }, 7000)
  }
  function closeDock(restore = true) {
    const dk = q('#tv-dock')
    if (!dk || !dk.classList.contains('open')) return
    dk.classList.remove('open')
    clearTimeout(dockTimer)
    if (restore) ensure()
  }

  /* ================= 组件片段 ================= */
  function frow(html: string, rowName = '', attrs = '') {
    return `<div class="frow shelf" data-row="${esc(rowName)}"${attrs}>${html}</div>`
  }
  function gridRow(html: string, per: number, rowName = '') {
    return `<div class="frow cgrid" data-row="${esc(rowName)}" style="--n:${per}">${html}</div>`
  }
  function sect(title: string, more = '', extra = '') {
    return `<div class="sect"><h2>${esc(title)}${extra}</h2>${more ? `<span>${esc(more)}</span>` : ''}</div>`
  }
  function topbar(title: string, sub: string, right = '') {
    return `<div class="topbar"><div><div class="ptitle">${esc(title)}</div>` +
      (sub ? `<div class="psub">${esc(sub)}</div>` : '') + '</div>' +
      (right ? `<div class="topright">${esc(right)}</div>` : '') + '</div>'
  }
  function topbar2(title: string, sub: string, rightHtml: string) {
    return `<div class="topbar"><div><div class="ptitle">${esc(title)}</div>` +
      (sub ? `<div class="psub">${esc(sub)}</div>` : '') + '</div>' +
      (rightHtml ? `<div class="topmeta">${rightHtml}</div>` : '') + '</div>'
  }
  function tmStat(v: string, k: string) {
    return `<div class="tmstat"><b>${esc(v)}</b><em>${esc(k)}</em></div>`
  }
  function chip(label: string, on: boolean, group: string, val: string) {
    // 注意：data-val 也必须转义。标签 / 城市 / 人物名都来自服务端数据，
    // 未转义时一个带引号的名称就能闭合属性并注入事件处理器（DOM XSS）。
    return `<button class="chip f${on ? ' on' : ''}" data-act="pick" data-label="${esc(label)}"` +
      ` data-group="${esc(group)}" data-val="${esc(val)}">${esc(label)}${on ? '<span class="ck">✓</span>' : ''}</button>`
  }
  function tab(label: string, on: boolean, act: string, val: string) {
    return `<button class="tab f${on ? ' on' : ''}" data-act="${act}" data-tab="${val}" data-label="${esc(label)}">${esc(label)}</button>`
  }
  function photoBtn(p: Photo, idx: number, cls = 'pc', label?: string) {
    return `<button class="${cls} f" data-act="photo" data-idx="${idx}" data-label="${esc(label || '照片')}">` +
      imgHtml(thumb(p?.id || '')) + kindBadge(p) + '</button>'
  }

  /* ================= Toast / 弹层 ================= */
  function say(msg: string, ms = 1600, warn = false) {
    const t = q('#tv-toast')
    if (!t) return
    // 用 DOM API 而不是 innerHTML：msg 里可能含服务端返回的错误文本 / 文件名，
    // 直接拼 innerHTML 会让 `<img onerror=...>` 这类内容被执行（DOM XSS）。
    t.textContent = ''
    if (warn) {
      const i = document.createElement('i')
      i.textContent = '!'
      t.append(i)
    }
    t.append(document.createTextNode(msg))
    t.classList.toggle('warn', !!warn)
    t.classList.add('show')
    clearTimeout(sayTimer)
    sayTimer = window.setTimeout(() => t.classList.remove('show'), ms)
  }
  let sayTimer = 0

  /* ================= 返回键 · 二次确认退出 ================= */
  const EXIT_WINDOW = 2000
  let exitArmed = false
  let exitTimer = 0

  function disarmExit() {
    exitArmed = false
    clearTimeout(exitTimer)
  }
  function armExit() {
    exitArmed = true
    say('再按一次「返回」退出应用', EXIT_WINDOW, true)
    clearTimeout(exitTimer)
    exitTimer = window.setTimeout(() => { exitArmed = false }, EXIT_WINDOW)
  }
  function doExit() {
    disarmExit()
    const veil = q('#tv-exitveil')
    veil?.classList.add('on')
    deps.exitApp()
    window.setTimeout(() => veil?.classList.remove('on'), 1400)
  }

  /* ================= 页面切换 ================= */
  function go(name: ScreenName) {
    if (stack[stack.length - 1] !== name) stack.push(name)
    // 离开当前屏时把就地筛选面板收掉，否则回到照片页会看到一个状态过期的面板
    if (FILT.open) {
      FILT.open = false
      clearTimeout(ipTimer)
      if (curName() === 'photos' || curName() === 'albumdetail') refreshPage()
    }
    stopHeroRotate()
    show(name)
  }
  function back() {
    if (q('#tv-exitveil')?.classList.contains('on')) { q('#tv-exitveil')?.classList.remove('on'); return }
    if (modalOpen()) { closeModal(); return }
    if (dockOpen()) { closeDock(); return }
    if (closeInline()) return
    /* 智能分类进到某个组里：返回键退回「全部分类」，焦点落回刚按的那张组卡 */
    if (curName() === 'cats' && CATS.group) {
      const from = CATS.group
      CATS.group = ''
      renderCats()
      ensure()
      const card = S.cats?.querySelector<HTMLElement>(`[data-act="catgroup"][data-group="${from}"]`)
      if (card) locate(card)
      return
    }
    /* 统计页的「查看全部」：返回键先回到统计页，并把焦点放回刚进来的那颗按钮 */
    if (curName() === 'footprint' && FP.all) {
      const from = FP.all
      FP.all = ''
      renderFootprint()
      ensure()
      const btn = S.footprint?.querySelector<HTMLElement>(`[data-act="fpball"][data-all="${from}"]`)
      if (btn) locate(btn)
      return
    }
    if (curName() === 'footprint' && FP.yearOpen) {
      FP.yearOpen = false
      renderFootprint()
      ensure()
      const yb = S.footprint?.querySelector<HTMLElement>('[data-act="fpyearpop"]')
      if (yb) locate(yb)
      return
    }
    if (curName() === 'viewer' && VIEW.clean) { toggleClean(false); return }
    if (curName() === 'viewer' && VIEW.playing) { stopPlay(); return }
    // 翻得很深时，返回键先回顶部（第二次才退出），免得一路按 ▲
    const deep = backTopTarget()
    if (deep) { jumpTop(deep); return }
    if (stack.length > 1) {
      disarmExit()
      stack.pop()
      show(stack[stack.length - 1])
      return
    }
    if (exitArmed) doExit()
    else armExit()
  }

  function show(name: ScreenName) {
    disarmExit()
    closeDock(false)
    qa('.screen').forEach(el => el.classList.toggle('active', el.getAttribute('data-screen') === name))
    root.classList.toggle('immersive', name === 'viewer')
    if (name !== 'viewer') { stopPlay(); stopMedia() }

    const p = POS[name]
    if (p) { gi = p.g; ci = p.c; focusEl = null } else { gi = 0; ci = 0; focusEl = null }
    ensure()
    const dflt = S[name]?.querySelector<HTMLElement>('.frow[data-default] .f')
    if (dflt) {
      for (let i = 0; i < groups.length; i++) {
        const w = groups[i].indexOf(dflt)
        if (w >= 0) { gi = i; ci = w; paint(); break }
      }
    }
    const sc = S[name]?.querySelector('.pscroll')
    if (sc) sc.scrollTop = 0
  }

  /* ================= 登录 =================
     背景用一张「上次看过的照片」虚化（力度克制：18px 模糊 + 白纱），
     既有影像站的味道，又不影响表单可读性。第一次装没有照片就用品牌渐变。 */
  function loginBg(): string {
    try {
      return localStorage.getItem(BG_IMG) || ''
    } catch { return '' }
  }
  /** 登录页拿不到登录态，缩略图请求会 401，所以要在「登录成功」那一刻就把图缓存成本地数据 */
  async function cacheBg(id: string) {
    try {
      const r = await fetch(thumb(id, 'medium'), { credentials: 'include' })
      if (!r.ok) return
      const b = await r.blob()
      if (!b.size || b.size > 600_000) return
      const dataUrl = await new Promise<string>((res, rej) => {
        const fr = new FileReader()
        fr.onload = () => res(String(fr.result || ''))
        fr.onerror = () => rej(new Error('read fail'))
        fr.readAsDataURL(b)
      })
      if (dataUrl.length > 900_000) return
      localStorage.setItem(BG_IMG, dataUrl)
    } catch { /* 缓存失败就退回渐变底，不影响登录 */ }
  }
  /** 每次进首页，从最近的照片里随机挑一张存下来，作为下次登录页的背景 */
  function rememberBg() {
    const pool = DATA.photos.slice(0, 40).filter(p => p?.id)
    if (!pool.length) return
    try {
      const pick = pool[Math.floor(Math.random() * pool.length)]
      localStorage.setItem(BG_KEY, pick.id)
      void cacheBg(pick.id)
    } catch { /* ignore */ }
  }

  /** 登录卡自适应：整屏放不下时整体缩放；输入法弹出（.imeopen）时不做缩放 */
  function fitLoginCard() {
    const host = S.login
    if (!host) return
    const card = host.querySelector('.lg-card') as HTMLElement | null
    if (!card) return
    card.style.transform = ''
    if (host.querySelector('.login.imeopen')) return
    const avail = host.clientHeight - 8
    const need = card.scrollHeight
    if (avail > 0 && need > avail) {
      const k = Math.max(0.7, avail / need)
      card.style.transformOrigin = 'center center'
      card.style.transform = `scale(${k})`
    }
  }

  /** 电视输入法弹出/收起：切 .imeopen。
      键盘从底部顶起来会盖住整张登录卡，切到这个状态后收起标题与说明、
      只留三个输入框和按钮，并把卡片顶到屏幕上方，输入的账号密码始终可见。 */
  function setLoginIme(on: boolean) {
    const lg = S.login?.querySelector('.login') as HTMLElement | null
    if (!lg) return
    if (lg.classList.contains('imeopen') === on) return
    lg.classList.toggle('imeopen', on)
    requestAnimationFrame(fitLoginCard)
  }

  function renderLogin() {
    const host = S.login
    if (!host) return
    const remembered = !!(CRED && CRED.user)
    const bg = loginBg()
    let h = '<div class="login">'
    h += bg
      ? `<div class="lgbg" style="background-image:url('${esc(bg)}')"></div><div class="lgscreen"></div>` +
        '<span class="lgcap"><i></i>背景照片取自你的相册</span>'
      : '<div class="lgbg fallback"></div><div class="lgscreen soft"></div>'
    h += '<div class="lg-card onphoto">'
    // 品牌标识统一复用官方 Logo（public/logo.svg，与 App 图标 / 启动页同一份资源），
    // 不使用自造色块；名称也保持项目标准写法「行影集 / TrailSnap」，
    // 不加「TV」等后缀，避免多端品牌不一致。
    h += '<div class="brand2"><img class="mark" src="/logo.svg" alt="行影集" width="32" height="32">'
      + '<div><b>行影集</b><small>TrailSnap</small></div></div>'
    h += `<h1>${remembered ? '欢迎回来' : '连接你的照片库'}</h1>`
    h += `<p class="lead">${remembered
      ? '本机已存好服务器与账号，选到「登录」按 OK 直接进入。'
      : '填写 NAS 上行影集服务的地址和账号。地址与密码只需输一次，之后电视会记住。'}</p>`

    if (remembered) {
      h += '<div class="frow remrow" data-row="已记住">'
      h += '<div class="remember"><span class="ric"></span><div>' +
        '<b>已记住上次登录</b>' +
        `<small>${esc(CRED!.user)} · ${esc(hostOf(CRED!.server))}</small>` +
        '</div></div>'
      h += '<button class="btn ghost tiny f" data-act="forget" data-label="清除本机账号">清除本机账号</button>'
      h += '</div>'
    }

    h += '<div class="fields">'
    h += '<div class="frow" data-row="服务器" data-default="1">' + field('server', '服务器', FIELDS.server) + '</div>'
    h += '<div class="frow" data-row="账号">' + field('user', '账号', FIELDS.user) + '</div>'
    h += '<div class="frow" data-row="密码">' + field('pass', '密码', FIELDS.pass) + '</div>'
    h += '</div>'

    h += '<div class="frow lg-actions" data-row="登录">'
    h += '<button class="btn primary f" data-act="login" data-label="登录">登录</button>'
    h += '<button class="btn ghost f" data-act="scan" data-label="自动查找服务器">自动查找服务器</button>'
    h += '</div>'

    if (FOUND && FOUND_LIST.length) {
      h += '<div class="found"><span class="fh">局域网内找到</span>'
      FOUND_LIST.forEach(d => {
        h += `<button class="chip f" data-act="useserver" data-url="${esc(d.url)}" data-label="${esc(hostOf(d.url))}">${esc(hostOf(d.url))}</button>`
      })
      h += '</div>'
    } else if (FOUND) {
      h += '<p class="dnote">没找到局域网内的服务，请在「服务器」里手动填写地址。</p>'
    }

    h += '<p class="lg-tip">遥控器选到某一栏按 <b>OK</b> 调出电视输入法，输完按 <b>返回</b> 收起</p>'
    h += '</div></div>'
    host.innerHTML = h

    host.querySelectorAll('input.tin').forEach(node => {
      const input = node as HTMLInputElement
      const k = (input.closest('.field') as HTMLElement | null)?.getAttribute('data-k') || ''
      const sync = () => { if (k) (FIELDS as Record<string, string>)[k] = input.value }
      input.addEventListener('input', sync)
      input.addEventListener('change', sync)
    })

    requestAnimationFrame(fitLoginCard)

    ensure()
    if (groups[0] && groups[0][0] && !groups[0][0].classList.contains('field')) {
      for (let i = 0; i < groups.length; i++) {
        if (groups[i][0] && groups[i][0].classList.contains('field')) { gi = i; ci = 0; paint(); break }
      }
    }
  }

  function field(k: string, label: string, val: string) {
    const type = k === 'pass' ? 'password' : 'text'
    const mode = k === 'server' ? 'url' : 'text'
    return `<label class="field f" data-act="edit" data-k="${k}" data-label="${esc(label)}">` +
      `<span class="k">${esc(label)}</span>` +
      `<input class="tin" type="${type}" inputmode="${mode}" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="未填写" value="${esc(val)}">` +
      '<span class="ed">OK 输入</span></label>'
  }

  function syncField(k: string) {
    const input = S.login?.querySelector(`.field[data-k="${k}"] input.tin`) as HTMLInputElement | null
    if (input) input.value = (FIELDS as Record<string, string>)[k] || ''
    const sInput = S.search?.querySelector('.sbox input.tin') as HTMLInputElement | null
    if (sInput && k === 'query') sInput.value = SEARCH_Q
  }

  /* ---------------- 电视自带输入法 ----------------
     为什么不能只靠 input.focus()：WebView 里由 JS 触发的 focus 不算「用户操作」，
     系统会直接忽略，键盘永远不弹。MainActivity 里放了一个 1x1 透明的原生 EditText
     当「输入锚点」，由它去拿焦点、拿 InputConnection，IME 才肯显示；
     输入的字通过 TextWatcher 实时回推到 __tvImeText。 */
  type TvNativeApi = {
    beginInput?: (k: string, val: string, pw: boolean) => void
    endInput?: () => void
    imeState?: () => string
    openImeSettings?: () => void
  }
  let EDIT_FIELD: string | null = null
  let LAST_EDIT_KEY = 'server'
  const tvWin = window as unknown as {
    TvNative?: TvNativeApi
    __tvIme?: (code: number) => void
    __tvImeText?: (k: string, text: string) => void
    __tvImeClosed?: () => void
  }

  function tvNative(): TvNativeApi | null {
    return tvWin.TvNative || null
  }

  function markEditing(on: boolean) {
    if (!S.login) return
    S.login.querySelectorAll<HTMLElement>('.field').forEach(f => {
      f.classList.remove('editing')
      f.style.boxShadow = ''
      const tag = f.querySelector('.ed')
      if (tag) tag.textContent = 'OK 输入'
    })
    if (!on || !EDIT_FIELD) return
    const el = S.login.querySelector<HTMLElement>(`.field[data-k="${EDIT_FIELD}"]`)
    if (!el) return
    el.classList.add('editing')
    el.style.boxShadow = '0 0 0 3px #0071e3'
    const tag = el.querySelector('.ed')
    if (tag) tag.textContent = '输入中…'
  }

  function askIme(k: string) {
    const tn = tvNative()
    if (!tn || typeof tn.beginInput !== 'function') {
      if (k === 'query') {
        const input = S.search?.querySelector('.sbox input.tin') as HTMLInputElement | null
        if (input) {
          input.focus()
          try { const n = input.value.length; input.setSelectionRange(n, n) } catch { /* ignore */ }
          say('浏览器里直接打字，回车搜索', 2600)
          return
        }
      }
      say('电视上没检测到系统输入法，请在系统设置里启用', 4200, true)
      return
    }
    EDIT_FIELD = k
    LAST_EDIT_KEY = k
    markEditing(true)
    if (k === 'query') (S.search?.querySelector('.sbox') as HTMLElement | null)?.classList.add('editing')
    say('正在调出电视输入法…', 1400)
    try {
      tn.beginInput(k, (k === 'query' ? SEARCH_Q : (FIELDS as Record<string, string>)[k]) || '', k === 'pass')
    } catch {
      EDIT_FIELD = null
      markEditing(false)
      say('调起输入法失败，请检查系统输入法设置', 3600, true)
    }
  }

  function hideIme() {
    try { tvNative()?.endInput?.() } catch { /* ignore */ }
  }

  tvWin.__tvIme = (code: number) => {
    if (code === 0) {
      if (curName() === 'login') setLoginIme(true)
      say('输入法已打开 · 输完按「返回」收起', 2600)
      return
    }
    EDIT_FIELD = null
    markEditing(false)
    let tip = code === 1 ? '电视里没有已启用的输入法' : code === 2 ? '输入法没能弹出' : '输入法不可用'
    if (code === 2) {
      try {
        const st = JSON.parse(tvNative()?.imeState?.() || '{}') as { enabled?: string[] }
        const names = (st.enabled || []).map(s => String(s).replace(/\s*\(.*\)$/, '')).filter(Boolean)
        if (names.length) tip += `（已启用：${names.join('、')}）`
      } catch { /* ignore */ }
    }
    say(`${tip}，请到「设置 → 设备偏好设置 → 键盘」里启用`, 5600, true)
    ensure()
  }
  tvWin.__tvImeText = (k: string, text: string) => {
    if (!k) return
    if (k === 'query') {
      SEARCH_Q = text
      const input = S.search?.querySelector('.sbox input.tin') as HTMLInputElement | null
      if (input) input.value = text
      const ph = S.search?.querySelector('.sbox .live') as HTMLElement | null
      if (ph) ph.textContent = text || '试试「去年在海边拍的日落」'
      return
    }
    ;(FIELDS as Record<string, string>)[k] = text
    syncField(k)
  }
  tvWin.__tvImeClosed = () => {
    const k = EDIT_FIELD || LAST_EDIT_KEY
    EDIT_FIELD = null
    markEditing(false)
    setLoginIme(false)
    ;(S.search?.querySelector('.sbox') as HTMLElement | null)?.classList.remove('editing')
    hideIme()
    if (k === 'query' && SEARCH_Q.trim()) {
      void runSearch(SEARCH_Q)
    }
    ensure()
  }

  async function scanServers() {
    say('正在查找局域网内的服务…')
    try {
      const list = await discoverTrailSnapServers()
      FOUND_LIST = (list || []).map(x => ({ name: x.name || 'TrailSnap', url: x.url }))
    } catch {
      FOUND_LIST = []
    }
    FOUND = true
    renderLogin()
    ensure()
    say(FOUND_LIST.length ? `找到 ${FOUND_LIST.length} 个服务` : '没找到服务，手动填地址')
  }

  function useServer(url: string) {
    FIELDS.server = url
    renderLogin()
    ensure()
    say(`已填入 ${url}`)
  }

  function closeModal() {
    q('#tv-modal')?.classList.remove('open')
    if (paintedEl) paintedEl.classList.remove('is-focus')
    paintedEl = null
    focusEl = null
    ensure()
  }

  async function doLogin() {
    if (!FIELDS.server) { askIme('server'); return }
    if (!FIELDS.user) { askIme('user'); say('请先填写账号'); return }
    if (!FIELDS.pass) { askIme('pass'); say('请先填写密码'); return }
    say('正在连接服务器…', 4000)
    try {
      await deps.login(FIELDS.server, FIELDS.user, FIELDS.pass)
    } catch (err) {
      const msg = err instanceof Error ? err.message : '登录失败，检查地址和帐密'
      say(msg, 3200, true)
      return
    }
    LOGGED = true
    saveCred()
    CRED = loadCred()
    await loadCore()
    stack = ['home']
    renderHome()
    show('home')
    say(`已连接 · ${DATA.total.toLocaleString()} 张照片`)
    rememberBg()
    void loadCatCovers()
  }

  function doLogout() {
    LOGGED = false
    try { deps.logout() } catch { /* ignore */ }
    stack = ['login']
    renderLogin()
    show('login')
    ensure()
    say('已退出登录 · 账号密码已保留，点「登录」即可')
  }

  function forgetCred() {
    clearCred()
    CRED = null
    FIELDS.user = ''
    FIELDS.pass = ''
    renderLogin()
    ensure()
    say('已清除本机保存的账号密码')
  }

  /* ================= 首页 =================
     版式（用户逐条校对过的最终版）：
       往年今天 → 照片 / 相册 / 足迹 / AI 记忆（四张同款卡片并排）→ 智能分类 → 具体人物
     「最近照片」已删除：首页再放一条缩略图只是噪声，照片入口就在第一行。
     四张卡统一「虚化照片做底 + 深色渐变 + 白字」，宽度均分，不留空白。 */
  let OTD: Photo[] = []
  /** 往年今天大图的轮播游标（多张时每 3 秒自动换） */
  const HERO = { i: 0, timer: 0 }

  /** 按年份分组（同一年可能有多张，后端已按 AI 评分排好序） */
  function otdYears(): { year: number; photos: Photo[]; at: number }[] {
    const map = new Map<number, { year: number; photos: Photo[]; at: number }>()
    OTD.forEach((p, i) => {
      const t = photoTime(p)
      if (!t) return
      const y = new Date(t).getFullYear()
      const hit = map.get(y)
      if (hit) hit.photos.push(p)
      else map.set(y, { year: y, photos: [p], at: i })
    })
    return Array.from(map.values()).sort((a, b) => b.year - a.year)
  }

  /** 首页四宫格的大卡：整块照片虚化做底 + 底部长渐变，文字压在图上 */
  function quadCard(o: { page: string; tag: string; title: string; sub: string; note: string; cover: string }) {
    const bg = o.cover ? ` style="background-image:url('${esc(o.cover)}')"` : ''
    return `<button class="quad f" data-act="open" data-page="${esc(o.page)}" data-label="${esc(o.title)}">` +
      `<span class="qbg tv-ph"${o.cover ? bg : ''}></span>` +
      '<span class="qveil"></span>' +
      `<span class="qtag">${esc(o.tag)}</span>` +
      '<span class="qbody">' +
      `<b>${esc(o.title)}</b>` +
      `<small>${esc(o.sub)}</small>` +
      `<em>${esc(o.note)}</em>` +
      '</span></button>'
  }

  /** hero 单张填充：只改图 / 标题 / 日期 / 文案 / 指示点，不动 DOM 结构，焦点绝对安全 */
  function heroFill(i: number, animate = false) {
    const p = OTD[i]
    if (!p) return
    const ts = photoTime(p)
    const y = ts ? new Date(ts).getFullYear() : 0
    const gap = y > 1900 ? new Date().getFullYear() - y : 0
    const title = gap > 0 ? `${gap} 年前的今天` : '历史上的今天'
    const place = placeOfPhoto(p)
    const nar = String((p as any)?.image_description?.narrative || '').trim()

    const img = document.getElementById('tv-hero-img') as HTMLImageElement | null
    if (img) {
      img.src = thumb(p.id)
      if (animate) {
        img.classList.remove('flip')
        void img.offsetWidth      // 强制重排，动画才能重放
        img.classList.add('flip')
      }
    }
    const t = document.getElementById('tv-hero-title')
    if (t) t.textContent = title
    const hero = document.getElementById('tv-hero')
    if (hero) hero.setAttribute('data-label', title)
    const m = document.getElementById('tv-hero-meta')
    if (m) m.textContent = (ts ? dayLabel(ts) : '') + (place ? ' · ' + place : '')
    const n = document.getElementById('tv-hero-note')
    if (n) n.textContent = nar || '这一天，你在这些地方按下过快门'
    const d = document.getElementById('tv-hero-dots')
    if (d) d.innerHTML = OTD.slice(0, 12).map((_, k) => `<i class="${k === i ? 'on' : ''}"></i>`).join('')
  }

  function stopHeroRotate() {
    if (HERO.timer) { clearInterval(HERO.timer); HERO.timer = 0 }
  }

  /** 往年今天有多张时自动轮播，间隔 3 秒；播放中 / 弹层打开 / 离开首页都自动暂停 */
  function startHeroRotate() {
    stopHeroRotate()
    if (OTD.length < 2) return
    HERO.timer = window.setInterval(() => {
      if (curName() !== 'home' || modalOpen() || dockOpen()) return
      HERO.i = (HERO.i + 1) % OTD.length
      heroFill(HERO.i, true)
    }, 3000)
  }

  function renderHome() {
    const host = S.home
    if (!host) return
    OTD = DATA.otd
    if (HERO.i >= OTD.length) HERO.i = 0
    const now = new Date()
    const years = otdYears()
    const top = OTD[HERO.i] || OTD[0] || null
    const topTs = top ? photoTime(top) : 0
    const heroYear = topTs ? new Date(topTs).getFullYear() : 0
    const gap = heroYear > 1900 ? now.getFullYear() - heroYear : 0
    const heroTitle = gap > 0 ? `${gap} 年前的今天` : '历史上的今天'
    const narrative = String((top as any)?.image_description?.narrative || '').trim()
    const place = placeOfPhoto(top)

    // 只留标题和这天的信息。「服务器 · 已连接」这类状态对看电视的人没有意义，删掉。
    let h = '<div class="homehead">' +
      '<div class="hl"><b>影像手记</b>' +
      `<span>${now.getMonth() + 1}月${now.getDate()}日 ${WEEK[now.getDay()]} · ` +
      `${DATA.total.toLocaleString()} 张照片 · ${DATA.albums.length} 个相册 · ${DATA.people.length} 人</span></div></div>`

    // 主位：历史上的今天。多张时每 3 秒自动换一张（只换图与文案，不重绘整屏，焦点不会丢）。
    // herorow 打上 data-hrow，让「大图 + 右侧年份列」成为同一条横向带：
    //   ◀▶ 在左右两栏之间切换（这才是电视上该有的手感），▲▼ 在年份列表内部上下走。
    // 列表内部的 ▲▼ 由 isVlist 分支先接住，所以不会出现「▼ 整条跳过、选不到第二个年份」。
    h += '<div class="herorow" data-hrow="1">'
    h += '<div class="frow herof" data-row="历史上的今天" data-default="1">'
    h += `<button class="hero f" id="tv-hero" data-act="hero" data-label="${esc(heroTitle)}">`
    h += top
      ? `<img id="tv-hero-img" src="${esc(thumb(top.id))}" alt="" loading="eager" decoding="async">`
      : '<span class="tv-ph"></span>'
    h += '<div class="veil"></div>'
    h += `<div class="badge2" id="tv-hero-badge"><em></em>${OTD.length ? `往年今日 · ${OTD.length} 张` : '今天'}</div>`
    h += '<div class="txt">'
    h += `<h1 id="tv-hero-title">${esc(heroTitle)}</h1>`
    h += `<div class="meta" id="tv-hero-meta" style="margin-bottom:8px">${top ? esc(dayLabel(photoTime(top))) + (place ? ' · ' + esc(place) : '') : '还没有往年今天的照片'}</div>`
    h += `<div class="note" id="tv-hero-note">${esc(narrative || (top ? '这一天，你在这些地方按下过快门' : '导入更多照片后，往年的今天会自动出现在这里'))}</div>`
    h += top ? '<div class="acts"><span class="pill">打开这一天</span>' +
      (OTD.length > 1
        ? `<span class="hdots" id="tv-hero-dots">${OTD.slice(0, 12).map((_, k) => `<i class="${k === HERO.i ? 'on' : ''}"></i>`).join('')}</span>`
        : '') +
      '</div>' : ''
    h += '</div></button></div>'

    // 往年今天：竖向列表，▲▼ 选年份，◀ 回大图。
    // 只有 1 个年份时不画这块 —— 一张白卡里孤零零一行，比留白还难看，不如让大图占满整行。
    if (years.length > 1) {
      h += '<div class="frow rolllist" data-row="往年今天" data-vlist="1">'
      h += '<div class="rh"><b>往年今天</b><span>' + `${years.length} 个年份` + '</span></div>'
      const body = years.slice(0, 6).map(y =>
        `<button class="roll f" data-act="otdyear" data-idx="${y.at}" data-label="${y.year}年">` +
        `<span class="th">${imgHtml(thumb(y.photos[0].id, 'small'))}</span>` +
        `<span class="rt"><b>${y.year}年${now.getMonth() + 1}月${now.getDate()}日</b>` +
        `<span>${now.getFullYear() - y.year} 年前 · ${y.photos.length} 张</span></span></button>`).join('')
      h += `<div class="vscroll">${body}</div>`
      if (years.length > 6) {
        h += `<button class="rollmore f" data-act="hero" data-label="全部往年今天">全部 ${OTD.length} 张 <i>›</i></button>`
      } else {
        h += `<div class="rollfoot">这一天共 ${OTD.length} 张照片</div>`
      }
      h += '</div>'
    }
    h += '</div>'

    // 照片 / 相册 / 足迹 / AI 记忆：四张同款大卡并排（原来「照片+相册」两栏右侧留白太多，
    // 足迹和 AI 记忆各占一整条，首屏全被吃掉了。合成一排后层次清楚、留白消失）
    const st = DATA.stats
    const latest = DATA.photos[0]
    const firstMem = DATA.memories[0]
    const memTotal = DATA.memCounts.confirmed + DATA.memCounts.candidate
    // 四张并排时封面不能撞车（真实图库最常见的巧合：最新那张正好也是足迹头条的封面），
    // 撞了就顺位取下一个候选，实在没有才重复。
    // 注意：缩略图 URL 形状是 /api/medias/<ownerId>/<photoId>/thumbnail?size=…，
    // 里面有**两个** UUID。取第一个只会拿到所有照片都一样的 ownerId，
    // 于是每张都判成「不重复」——必须取 /thumbnail 前面那个才是照片 id。
    const idOfCover = (u: string) => {
      const m = u.match(/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/(?:thumbnail|file)/i)
        || u.match(/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})[^0-9a-f]*$/i)
      return m ? m[1] : ''
    }
    const usedCover = new Set<string>()
    const pickCover = (...cands: (string | undefined)[]) => {
      const list = cands.filter(Boolean) as string[]
      const hit = list.find(c => { const id = idOfCover(c); return !id || !usedCover.has(id) }) || list[0] || ''
      const id = idOfCover(hit)
      if (id) usedCover.add(id)
      return hit
    }
    // 按从左到右的视觉顺序取封面，先到的优先占坑
    const photoCover = pickCover(latest ? thumb(latest.id) : '', DATA.photos[1] ? thumb(DATA.photos[1].id) : '')
    const albumCover = pickCover(DATA.albums[0]?.cover, DATA.photos[3] ? thumb(DATA.photos[3].id) : '')
    const fpCover = pickCover(
      DATA.fpTop[0]?.cover, DATA.fpTop[1]?.cover, DATA.fpTop[2]?.cover,
      DATA.photos[7] ? thumb(DATA.photos[7].id) : '',
    )
    const memCover = pickCover(
      firstMem ? thumb(firstMem.cover_photo_id || (firstMem.preview_photo_ids || [])[0] || '') : '',
      DATA.photos[12] ? thumb(DATA.photos[12].id) : '',
    )
    h += '<div class="frow quadrow" data-row="入口">'
    h += quadCard({
      page: 'photos', tag: '照片', title: '所有照片',
      sub: `${DATA.total.toLocaleString()} 张`,
      note: '筛选 · 排序 · 按日看',
      cover: photoCover,
    })
    h += quadCard({
      page: 'albums', tag: '相册', title: '我的相册',
      sub: `${DATA.albums.length} 个`,
      note: '自己整理的合集',
      cover: albumCover,
    })
    h += quadCard({
      page: 'footprint', tag: '足迹', title: '足迹',
      sub: st ? `${st.provinces} 省 · ${st.cities} 市` : '按地方看',
      note: '区县 · 城市 · 省份 · 景区',
      cover: fpCover,
    })
    h += quadCard({
      page: 'memories', tag: 'AI 记忆', title: 'AI 记忆',
      sub: memTotal ? `${memTotal} 段` : '还没有',
      note: 'AI 帮你串起来的旅行片段',
      cover: memCover,
    })
    h += '</div>'

    /* 具体人物（网页版「人物」）：先摆 9 个人的头像，「全部人物」放在最后一张。
       beta1.0：原来排在「智能分类」之后，1080p 屏上正好被挤到首屏外面，
       遥控器往下按之前根本看不到 —— 用户反馈「具体人物这一栏根本看不见」。
       现在提到分类前面：首屏就能看到人，分类作为第二层入口排在最后。 */
    h += sect('具体人物', DATA.people.length ? `已识别 ${DATA.people.length} 人 · 个人 / 合影` : '还没识别人像')
    if (DATA.people.length) {
      h += frow(DATA.people.slice(0, 9).map(p => personCard(p)).join('') + peopleMoreCard(), '具体人物')
    } else {
      h += '<div class="tv-nodata">还没识别人像，去手机端跑一次识别</div>'
    }

    /* 智能分类（和网页版同一套两层结构）：首页只摆前 6 个「组」+ 一张尾卡，
       细分类别进组里再挑 —— 100 多个类别平铺在首页，遥控器要按到手指抽筋。 */
    h += sect('智能分类', DATA.catGroups.length
      ? `${DATA.catGroups.length} 个分类组 · ${DATA.cats.length} 个细分类别`
      : '还没生成智能分类')
    if (DATA.catGroups.length) {
      h += frow(DATA.catGroups.slice(0, 6).map(g => catGroupCard(g)).join('') + catsMoreCard(), '智能分类')
    } else {
      h += '<div class="tv-nodata">到手机端「智能分类」跑一次识别，这里就会出现分类</div>'
    }
    host.innerHTML = h
    startHeroRotate()
  }

  /** 「全部人物」尾卡：和四宫格同一套视觉（虚化照片 + 白字），不用白底图标卡 */
  function peopleMoreCard() {
    const cover = DATA.people.find(p => p.cover)?.cover || ''
    const bg = cover ? ` style="background-image:url('${esc(cover)}')"` : ''
    return '<button class="pmore f" data-act="open" data-page="persons" data-label="全部人物">' +
      `<span class="qbg tv-ph"${cover ? bg : ''}></span>` +
      '<span class="qveil"></span>' +
      '<span class="pmbody"><b>全部人物</b>' +
      `<small>${DATA.people.length} 人</small>` +
      '<em>个人 · 合影 ›</em></span></button>'
  }

  /** 「全部分类」尾卡：同上，用第 7 组的真实照片做虚化底 */
  function catsMoreCard() {
    const cover = DATA.catGroups[6]?.cover || DATA.catGroups[0]?.cover || ''
    const bg = cover ? ` style="background-image:url('${esc(cover)}')"` : ''
    return '<button class="pmore f" data-act="open" data-page="cats" data-label="全部分类">' +
      `<span class="qbg tv-ph"${bg}></span>` +
      '<span class="qveil"></span>' +
      '<span class="pmbody"><b>全部分类</b>' +
      `<small>${DATA.catGroups.length} 组 · ${DATA.cats.length} 类</small>` +
      '<em>进去再挑 ›</em></span></button>'
  }

  /* 智能分类两层：
       第一层 10 个组（人物 / 自然风景 / 美食饮品 …）
       第二层 组里的细分类别（中餐 / 火锅 / 烧烤 / 咖啡 …）
     两层都是页内切换（不换屏、不动栈），返回键退回上一层，和网页版的「分类 → 某组」一致。 */
  const CATS = { group: '' }

  function renderCats() {
    const host = S.cats
    if (!host) return
    if (CATS.group) { host.innerHTML = catGroupView(CATS.group); return }
    let h = topbar('智能分类',
      DATA.catGroups.length
        ? `${DATA.catGroups.length} 个分类组 · ${DATA.cats.length} 个细分类别 · 和网页版同一套标准`
        : '还没生成智能分类',
      DATA.catGroups.length ? '点开一组看细分类别' : '')
    h += gridOf(DATA.catGroups.map(g => catGroupCard(g, 'grid')), 6, '分类组') ||
      '<div class="tv-nodata">还没生成智能分类。到手机端「智能分类」跑一次识别。</div>'
    host.innerHTML = h
  }

  /** 组里的细分类别：按张数排序，点一张就是这个类别下的全部照片 */
  function catGroupView(name: string): string {
    const g = DATA.catGroups.find(x => x.name === name)
    if (!g) return '<div class="tv-nodata">这个分类组是空的。</div>'
    const cats = g.cats.slice().sort((a, b) => b.count - a.count)
    let h = topbar(g.name, `${cats.length} 个细分类别 · 点一张看这个类别下的照片`, '返回键回到全部分类')
    h += gridOf(cats.map(c => catCard(c, 'grid')), 6, '类别') ||
      '<div class="tv-nodata">这一组里还没有可看的类别。</div>'
    return h
  }

  /** 分类组卡片：和分类卡同一款（整卡铺真实照片 + 底部渐变写字），只是标题是组名 */
  function catGroupCard(g: CatGroup, extra = '') {
    const color = (g as any).color || PAL[0]
    // color 来自服务端分类数据，直接拼进 style 属性会被用来注入（如闭合引号加 onload）。
    // 这里按 CSS 颜色做白名单校验，非法值直接回落调色板。
    const safeColor = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$|^rgba?\([0-9.,\s%]+\)$/.test(String(color))
      ? String(color) : PAL[0]
    const bg = g.cover ? ` style="background-image:url('${esc(g.cover)}')"` : ''
    return `<button class="catcard f${extra ? ' ' + extra : ''}" data-act="catgroup" data-group="${esc(g.name)}" data-label="${esc(g.name)}">` +
      `<span class="cbg" data-catbg="${esc(g.name)}"${bg}></span>` +
      '<span class="cveil"></span>' +
      `<span class="cdot" style="background:${safeColor}"></span>` +
      `<b>${esc(g.name)}</b><small>${g.cats.length} 个类别</small></button>`
  }

  function personCard(p: PersonCard, g = false) {
    const pic = p.cover
      ? `<img src="${esc(p.cover)}" alt="" loading="lazy" decoding="async" style="${faceStyle(p.face)}">`
      : '<span class="tv-ph"></span>'
    return `<button class="tilecard f${g ? ' grid' : ''}" data-act="person" data-person="${esc(p.id)}" data-label="${esc(p.name)}">` +
      `<span class="tcover">${pic}</span><span class="tveil"></span>` +
      `<span class="tbody"><b>${esc(p.name)}</b><small>${p.count} 张照片</small></span></button>`
  }

  /** 分类卡片：用该分类下的一张真实照片铺满整张卡，底部压渐变写字。
   *  和「具体人物」用同一款 .tilecard，所以两页的卡片大小、圆角、字号完全一致。
   *  原来的做法是整卡 blur 虚化 + 白纱 + 深色字，电视上看就是一坨色雾，已去掉。 */
  function catCard(c: CatCard, extra = '') {
    const color = (c as any).color || PAL[0]
    const bg = c.cover ? ` style="background-image:url('${esc(c.cover)}')"` : ''
    return `<button class="catcard f${extra ? ' ' + extra : ''}" data-act="cat" data-cat="${esc(c.name)}" data-label="${esc(c.name)}">` +
      `<span class="cbg" data-catbg="${esc(c.name)}"${bg}></span>` +
      '<span class="cveil"></span>' +
      `<span class="cdot" style="background:${color}"></span>` +
      `<b>${esc(c.name)}</b><small>${c.count} 张照片</small></button>`
  }

  function albumCard(a: AlbumCard, g = false) {
    const sub = a.count > 0 ? `${a.count} 张` : (a.type === 'conditional' ? '条件相册' : '点开查看')
    return `<button class="alcard f${g ? ' grid' : ''}" data-act="album" data-album="${esc(a.id)}" data-label="${esc(a.name)}">` +
      `<span class="cover">${imgHtml(a.cover || '')}</span>` +
      `<b>${esc(a.name)}</b><small>${sub}</small></button>`
  }

  function gridOf(cards: string[], per: number, rowName: string) {
    if (!cards.length) return ''
    let h = ''
    for (let i = 0; i < cards.length; i += per) {
      h += gridRow(cards.slice(i, i + per).join(''), per, rowName)
    }
    return h
  }

  /* ================= 筛选状态 ================= */
  interface FilterState {
    file_types: string[]
    years: number[]
    cities: string[]
    people: string[]
    categories: string[]
    image_types: string[]
    makes: string[]
    models: string[]
    /** 区县（第三级地点）。服务器列表接口没有 districts 参数，这类条件走本地过滤或地点接口 */
    districts: string[]
    /** 月份 / 日期：接在「拍摄年份」后面做级联，选了年才给月，选了年月才给日 */
    months: number[]
    days: number[]
  }
  const emptyFilters = (): FilterState => ({
    file_types: [], years: [], cities: [], people: [], categories: [], image_types: [], makes: [], models: [],
    districts: [], months: [], days: [],
  })
  const FILTER_KEYS = ['file_types', 'years', 'cities', 'people', 'categories', 'image_types', 'makes', 'models', 'districts', 'months', 'days'] as const
  /** 取值是数字的条件组：勾选时要 Number() 一下，否则 '' !== 0 永远匹配不上 */
  const NUM_GROUPS = ['years', 'months', 'days'] as const

  const SORTS = [
    ['photo_time', '拍摄时间'], ['filename', '文件名'],
    ['size', '文件大小'], ['upload_time', '上传时间'],
  ] as const

  const FILE_LABEL: Record<string, string> = {
    image: '图片', video: '视频', live_photo: '实况图', panorama: '360° 全景',
  }
  const IMAGE_LABEL: Record<string, string> = { Camera: '相机拍摄', Screenshot: '截屏', Other: '其他' }

  const WALL = {
    filters: emptyFilters(),
    sort: 'photo_time',
    dir: 'desc',
    view: 'day' as 'day' | 'month' | 'year',
    /** 格子大小：小 8 列 / 中 6 列 / 大 4 列。默认中图——和相册、集合页一样是 6 列 */
    size: 'm' as 's' | 'm' | 'l',
    list: [] as Photo[],
    loading: false,
    loaded: false,
    /** 还能不能往下翻（服务端一页 300，返回不满就是到底了） */
    hasMore: false,
    loadingMore: false,
    /** 勾了区县时的取数上限：区县走地点接口、按 skip 续页不稳，改成「翻倍重取」 */
    dcap: 1200,
    /** 这批照片的地点信息补全没有（列表接口不带 metadata，得另查 detail） */
    metaDone: false,
    /** 右上角那三个数（跨度 / 城市 / 张数）：要跟着筛选条件变，所以单独存。
     *  rough = 勾了区县：这个条件服务器的时间轴聚合不认，只能报「已筛出多少张」。 */
    facts: { span: '', cities: 0, total: 0, rough: false },
  }

  /** 网格列数：全站统一从这里取，别再各页各写一个数字 */
  function gridPer(): number {
    return WALL.size === 's' ? 8 : WALL.size === 'l' ? 4 : 6
  }
  function gridCls(): string {
    return WALL.size === 's' ? 'pc grid sz-s' : WALL.size === 'l' ? 'pc grid sz-l' : 'pc grid'
  }
  const COLLF = { filters: emptyFilters(), sort: 'photo_time', dir: 'desc' }

  function sortParams(sort: string, dir: string) {
    return { order_by: sort, order_dir: dir }
  }
  function pushFilters(params: Record<string, any>, f: FilterState) {
    FILTER_KEYS.forEach(k => {
      /* 区县 / 月 / 日服务器没有对应参数，传了也是白传，只会把 URL 撑长：
         · 区县 → 走 /api/locations/{区县}/photos（见 loadCollection）
         · 年 / 月 / 日 → 统一折算成 start_time + end_time，比 years 更精确 */
      if (k === 'districts' || k === 'months' || k === 'days' || k === 'years') return
      const v = (f as any)[k] as (string | number)[]
      if (v && v.length) params[k] = v
    })
    const [s, e] = timeRange(f)
    if (s) params.start_time = s
    if (e) params.end_time = e
    return params
  }
  /** 年 / 月 / 日三级条件 → 一个时间区间。
   *  选了月份就收到那个月，选了日就收到那几天；没选年份时该端点留空（不限制）。 */
  function timeRange(f: FilterState): [string | undefined, string | undefined] {
    const ys = f.years.length ? f.years.slice().sort((a, b) => a - b) : null
    const ms = f.months.length ? f.months.slice().sort((a, b) => a - b) : null
    const ds = f.days.length ? f.days.slice().sort((a, b) => a - b) : null
    if (!ys && !ms && !ds) return [undefined, undefined]
    const pad = (n: number) => String(n).padStart(2, '0')
    const y1 = ys ? ys[0] : 1900
    const y2 = ys ? ys[ys.length - 1] : 2100
    const m1 = ms ? ms[0] : 1
    const m2 = ms ? ms[ms.length - 1] : 12
    const d1 = ds ? ds[0] : 1
    // 没有月份时日期可能不合法（2 月 31 日），夹到 28 号；本地 matchFilters 会再精确过一遍
    const d2 = ds ? Math.min(ds[ds.length - 1], ms ? 31 : 28) : 0
    const endD = d2 ? pad(d2) : pad(new Date(y2, m2, 0).getDate())
    return [
      y1 === 1900 ? undefined : `${y1}-${pad(m1)}-${pad(d1)}T00:00:00`,
      y2 === 2100 ? undefined : `${y2}-${pad(m2)}-${endD}T23:59:59`,
    ]
  }
  function activeOf(f: FilterState): number {
    return FILTER_KEYS.reduce((n, k) => n + ((f as any)[k] as unknown[]).length, 0)
  }
  function sortLabel(sort: string, dir: string) {
    const name = (SORTS.find(s => s[0] === sort) || SORTS[0])[1]
    return `${name}${dir === 'asc' ? ' ↑' : ' ↓'}`
  }

  async function loadWall() {
    WALL.loading = true
    WALL.metaDone = false
    try {
      /* 勾了区县：/api/photos 没有 districts 参数，改问地点接口。
         服务器已经按区县筛过了，本地再过一遍是为了「年月日 + 相机」这些条件。
         多选区县时逐个取回来合并（库里 78 个区县没有重名，按名字取不会串）。 */
      if (WALL.filters.districts.length) {
        const [d1, d2] = yearRange(WALL.filters)
        const res = await photosOfDistricts(WALL.filters.districts, d1, d2, WALL.dcap)
        const sel: FilterState = { ...WALL.filters, districts: [] }
        if (needsMeta(sel)) { await enrichPhotosMeta(res.list, res.list.length); WALL.metaDone = true }
        WALL.list = res.list.filter(p => matchFilters(p, sel))
        WALL.hasMore = res.more
        WALL.loading = false
        WALL.loaded = true
        return
      }
      const params = pushFilters(sortParams(WALL.sort, WALL.dir), WALL.filters)
      const page = (await albumService.getAllPhotos(0, 300, params as any)) || []
      WALL.list = page
      WALL.hasMore = page.length >= 300
    } catch {
      WALL.list = []
      WALL.hasMore = false
      say('筛选结果加载失败，检查服务器连接', 2600, true)
    }
    WALL.loading = false
    WALL.loaded = true
  }

  /** 列表接口 /api/photos 为了快，不带 metadata（城市 / 相机 / 标签）。
   *  而「按日分组」那一行要写地点，播放器要写地点，只能另查 /api/photos/detail 再按 id 合并。
   *  放在后台做，不挡首屏；回来以后只改日期条上的地点，不重画整屏（焦点不能丢）。 */
  /** 按 id 批量补 metadata。列表接口不带城市 / 相机，只有 /detail 有；
   *  而 /detail 又不认 people / districts / categories 这些参数，
   *  所以「拿同一套参数再翻一遍页」会翻到别的照片 —— 必须按 id 逐个对。 */
  /* 补过 metadata 的照片 id。翻页 / 换条件 / 重画都只补「还没补过的」，
     不会把同一批 60 张反复请求 —— 这是能把上限从 300 提到「全部」的前提。
     META_CACHE 存的是补回来的 metadata 本身：同一张照片出现在别的批次时
     直接搬过去，不用再查一遍，也不至于让新批次「有 id 没地点」。
     缓存有上限：电视内存小，翻太多页不能把整库的地点都攥在手里。 */
  const META_CACHE = new Map<string, any>()
  const META_CACHE_MAX = 20000

  /** 把这些照片的 metadata（时间 / 省市区 / 相机）补进对象里。
   *  照片列表接口本身不带地点，日期条上的「市 · 区县」全靠这一步。
   *  以前上限 300：一屏超过 300 张以后，日期条右侧就全空了 —— 用户说的
   *  「正常照片显示没有展示地点信息」就是这个。现在补全部，4 路并发跑。 */
  async function enrichPhotosMeta(list: Photo[], max = 600) {
    const byId = new Map(list.map(p => [p.id, p as any]))
    const ids: string[] = []
    for (const p of list.slice(0, max)) {
      const id = String(p?.id || '')
      if (!id) continue
      /* 这个对象自己已经带 metadata 的，跳过；
         别的批次补过的，从缓存里直接搬过来 —— 不能因为「以前查过」就跳过：
         上一批和这一批是不同的对象，跳过的话这一批就还是没有地点，
         区县条件就判不出来（判不出来只能放行 → 筛选形同虚设）。 */
      const cur = byId.get(id)
      if (cur && cur.metadata_info) continue
      const cached = META_CACHE.get(id)
      if (cached) { if (cur) cur.metadata_info = cached; continue }
      ids.push(id)
    }
    if (!ids.length) return
    const chunks: string[][] = []
    for (let i = 0; i < ids.length; i += 60) chunks.push(ids.slice(i, i + 60))
    for (let i = 0; i < chunks.length; i += 4) {
      const pages = await Promise.allSettled(
        chunks.slice(i, i + 4).map(c => albumService.getAllPhotosDetail(0, 60, { ids: c })),
      )
      pages.forEach(r => {
        if (r.status !== 'fulfilled') return
        ;((r.value || []) as any[]).forEach((d: any) => {
          const t = byId.get(d.id)
          if (t && d.metadata_info) t.metadata_info = d.metadata_info
          if (d?.id && d?.metadata_info) META_CACHE.set(String(d.id), d.metadata_info)
        })
      })
    }
    /* 缓存有上限：超了就丢掉最早的一半（Map 按插入顺序迭代）。 */
    if (META_CACHE.size > META_CACHE_MAX) {
      let n = 0
      for (const k of Array.from(META_CACHE.keys())) {
        META_CACHE.delete(k)
        if (++n >= META_CACHE_MAX / 2) break
      }
    }
  }

  async function enrichWallMeta() {
    if (!WALL.list.length) return
    WALL.metaDone = true
    try {
      // 「往下翻」之后列表会变长，这里每次都补「新增的那些」（缓存命中就不重复请求），
      // 所以滚到第 900 张，日期条上照样有地名。
      await enrichPhotosMeta(WALL.list, 1500)
      refreshDayPlaces('tv-ph-grid', WALL.list, WALL.view)
      // 城市数要等 metadata 补齐才数得准，补完再刷新一次右上角
      void refreshWallFacts()
    } catch { /* 地点补不上不影响主流程 */ }
  }

  /** 把日期条上那句地点填进去（按分组标题匹配）。
   *  照片墙和集合页共用：集合页也要「日期 + 县一级地点」，所以这里所有参数都从外面传，
   *  不再写死 WALL。 */
  function refreshDayPlaces(hostId: string, list: Photo[], view: 'day' | 'month' | 'year') {
    const host = document.getElementById(hostId)
    if (!host) return
    const map = new Map<string, Set<string>>()
    list.forEach(p => {
      const ts = photoTime(p) || Date.now()
      const key = view === 'day' ? dayLabel(ts) : view === 'month' ? monthLabel(ts) : yearLabel(ts)
      const place = placeOfPhoto(p)
      if (!place) return
      if (!map.has(key)) map.set(key, new Set())
      map.get(key)!.add(place)
    })
    host.querySelectorAll<HTMLElement>('.daybar').forEach(bar => {
      const key = bar.getAttribute('data-day') || ''
      const set = map.get(key)
      const el = bar.querySelector<HTMLElement>('.dplace')
      if (!el) return
      if (!set || !set.size) { el.textContent = '地点未记录'; return }
      const names = Array.from(set)
      el.textContent = names.slice(0, 3).join(' / ') + (names.length > 3 ? ` 等 ${names.length} 地` : '')
    })
  }

  /** 往下再要一页。真实图库动辄几万张，只给 300 等于「只看得到最近几天」。 */
  async function loadMoreWall() {
    if (WALL.loadingMore || !WALL.hasMore) return
    WALL.loadingMore = true
    const btn = curScreen()?.querySelector<HTMLElement>('[data-act="wallmore"]')
    if (btn) btn.textContent = '正在加载…'
    /* 勾了区县：没有干净的 skip 分页（一次要横向合并多个区县），
       直接把上限翻倍重取一遍，和集合页的「再看 600 张」是同一个思路。 */
    if (WALL.filters.districts.length) {
      WALL.dcap += 1200
      WALL.loadingMore = false
      await loadWall()
      const g0 = document.getElementById('tv-ph-grid')
      if (g0) g0.innerHTML = photoGrid()
      const sub0 = curScreen()?.querySelector('.psub')
      if (sub0) sub0.textContent = wallSub()
      return
    }
    try {
      const params = pushFilters(sortParams(WALL.sort, WALL.dir), WALL.filters)
      const page = (await albumService.getAllPhotos(WALL.list.length, 300, params as any)) || []
      const seen = new Set(WALL.list.map(p => p.id))
      const add = page.filter(p => p && p.id && !seen.has(p.id))
      WALL.list = WALL.list.concat(add)
      WALL.hasMore = page.length >= 300 && add.length > 0
    } catch {
      say('这一页没加载出来，再试一次', 2200, true)
    }
    WALL.loadingMore = false
    const g = document.getElementById('tv-ph-grid')
    if (g) g.innerHTML = photoGrid()
    const sub = curScreen()?.querySelector('.psub')
    if (sub) sub.textContent = wallSub()
    // 新翻出来的这一批也要补地点，否则后面几十个日期条右侧全是空的
    void enrichWallMeta()
  }

  /** 只有按拍摄时间排序时，「日 / 月 / 年」分组才有意义 */
  function timeOrdered() {
    return WALL.sort === 'photo_time'
  }

  function groupsOf(list: Photo[], view: 'day' | 'month' | 'year' = WALL.view) {
    const map = new Map<string, { title: string; ts: number; items: Photo[] }>()
    list.forEach(p => {
      const ts = photoTime(p) || Date.now()
      const key = view === 'day' ? dayLabel(ts) : view === 'month' ? monthLabel(ts) : yearLabel(ts)
      if (!map.has(key)) map.set(key, { title: key, ts, items: [] })
      map.get(key)!.items.push(p)
    })
    return Array.from(map.values()).sort((a, b) => b.ts - a.ts)
  }

  function renderPhotos() {
    const host = S.photos
    if (!host) return
    const n = activeOf(WALL.filters)
    const sub = wallSub()
    if (!WALL.facts.total) {
      WALL.facts = {
        span: defaultSpan(),
        cities: Number(DATA.stats?.cities || 0),
        total: DATA.total || WALL.list.length,
        rough: false,
      }
    }
    let h = topbar2('所有照片', sub, '<span class="tmwrap" id="tv-wallmeta">' + wallMetaHtml() + '</span>')

    /* 一条工具带：筛选 / 排序 / 按日-月-年 / 格子大小。
       原来是三行（按钮一行、视图一行、格子一行），把照片挤到屏幕下半截；
       这几样都是「怎么看这批照片」，放一行最省地方，遥控器也只需左右扫一遍。
       注意：这几段不要再套一层 .frow —— 嵌套的 .frow 会让同一颗 chip 同时落进父组和子组，
       「▼」就再也走不动了（见 collect()）。子容器只留 .chips 样式类。 */
    h += '<div class="frow phtools oneline" data-row="工具">'
    h += `<button class="btn2 f${n ? ' hot' : ''}${FILT.open && FILT.mode === 'filter' ? ' on' : ''}" data-act="filter" data-label="筛选条件">` +
      '<svg class="fic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3.6 5.4h16.8l-6.5 7.5v6.2l-3.8 2.1v-8.3z"/></svg>' +
      '筛选条件' + (n ? `<em>${n}</em>` : '') + '</button>'
    h += `<button class="btn2 f${FILT.open && FILT.mode === 'sort' ? ' on' : ''}" data-act="sort" data-label="排序方式">` +
      '<svg class="fic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h10M4 12h7M4 17h4"/><path d="M17 5.5v13M17 18.5l-2.4-2.4M17 18.5l2.4-2.4"/></svg>' +
      `排序 · ${esc(sortLabel(WALL.sort, WALL.dir))}</button>`

    if (timeOrdered()) {
      h += '<span class="psep"></span>'
      h += '<div class="chips phtabs" data-row="视图">'
      ;([['day', '按日'], ['month', '按月'], ['year', '按年']] as const).forEach(v => {
        h += chip(v[1], WALL.view === v[0], 'view', v[0])
      })
      h += '</div>'
    }

    // 格子大小：小 / 中 / 大。列数统一由这里决定（原来「按年」视图自己写了 4 列）
    h += '<span class="psep"></span>'
    h += '<div class="chips phtabs" data-row="格子">'
    h += '<span class="vslab">格子</span>'
    ;([['s', '小图'], ['m', '中图'], ['l', '大图']] as const).forEach(v => {
      h += chip(v[1], WALL.size === v[0], 'size', v[0])
    })
    h += '</div>'
    h += '</div>'

    h += ipPanel()

    h += '<div id="tv-ph-grid">' + photoGrid() + '</div>'
    host.innerHTML = h
    // 重画之后 .dplace 是空的，用已补过的 metadata 再填一次（不重新请求）
    refreshDayPlaces('tv-ph-grid', WALL.list, WALL.view)
  }

  /* 右上角那三个数：时间跨度 / 城市数 / 张数。
     张数必须是「当前条件下的真实总数」，不是「这次加载回来多少张」——
     以前写死 DATA.total（38263），筛完还是 38263，等于没跟着变。 */
  function wallMetaHtml(): string {
    const f = WALL.facts
    const span = f.span ? tmStat(f.span, f.span.includes('—') ? '时间跨度' : '年份') : ''
    const cities = f.cities ? tmStat(String(f.cities), '座城市') : ''
    const n = f.rough
      ? tmStat(`${(f.total || 0).toLocaleString()}+`, '张（已筛出）')
      : tmStat((f.total || 0).toLocaleString(), '张照片')
    return span + cities + n
  }

  /** 只选区县时，地点分布接口能给出精确总数；混入其他条件后不能拿它冒充交集。 */
  async function exactDistrictTotal(f: FilterState): Promise<number> {
    if (!f.districts.length) return -1
    const onlyDistrict = FILTER_KEYS.every(k => k === 'districts' || (f as any)[k].length === 0)
    if (!onlyDistrict) return -1
    try {
      const rows = await locationService.getDistribution('district')
      const wanted = new Set(f.districts)
      let total = 0
      for (const row of rows || []) {
        if (wanted.has(row.name)) total += Number(row.count) || 0
      }
      return total
    } catch { return -1 }
  }

  /** 问服务器要「这批条件到底多少张、跨哪几年」。筛完立刻刷新，和照片墙同步。 */
  async function refreshWallFacts() {
    const n = activeOf(WALL.filters)
    let total = -1
    let span = ''
    let rough = WALL.filters.districts.length > 0
    // 纯区县条件有精确聚合；区县再叠人物 / 分类等条件时，分布接口不能求交集，仍报已筛出数。
    if (rough) {
      const exact = await exactDistrictTotal(WALL.filters)
      if (exact >= 0) { total = exact; rough = false }
    }
    // 区县条件服务器的时间轴聚合不认：问它只会拿回整库的 38263 张，宁可不问
    if (!rough && total < 0) {
      try {
        const t: any = await albumService.getTimelineStats(undefined, pushFilters({}, WALL.filters))
        const num = Number(t?.total_photos)
        if (Number.isFinite(num)) total = num
        const y1 = Number(String(t?.time_range?.start || '').slice(0, 4))
        const y2 = Number(String(t?.time_range?.end || '').slice(0, 4))
        if (y1 > 1900 && y2 > 1900) span = y1 === y2 ? `${y1}` : `${y1} — ${y2}`
      } catch { /* 拿不到就退回本地算，别显示 0 */ }
    } else {
      // 这批照片自己的年份跨度（已经按区县取回来了，取 min/max 就是真的）
      const ys = WALL.list.map(p => new Date(photoTime(p) || 0).getFullYear()).filter(y => y > 1900).sort((a, b) => a - b)
      if (ys.length) span = ys[0] === ys[ys.length - 1] ? `${ys[0]}` : `${ys[0]} — ${ys[ys.length - 1]}`
    }

    if (!n && !span) span = defaultSpan()
    let cities = 0
    if (n) {
      // 有筛选时「城市数」只能数这批照片自己（服务器没有「按条件数城市」的接口），
      // 所以先保证 metadata 补全，再统计；没补到就先不显示，宁缺也不要假数字。
      const set = new Set<string>()
      WALL.list.forEach(p => {
        const c = cleanPlace((p as any).metadata_info?.city)
        if (c) set.add(c)
      })
      cities = set.size
    } else {
      cities = Number(DATA.stats?.cities || 0)
    }
    WALL.facts = {
      span,
      cities,
      total: rough ? WALL.list.length : (total >= 0 ? total : (n ? WALL.list.length : (DATA.total || WALL.list.length))),
      rough,
    }
    const el = curScreen()?.querySelector<HTMLElement>('#tv-wallmeta')
    if (el) el.innerHTML = wallMetaHtml()
    const sub = curScreen()?.querySelector<HTMLElement>('.psub')
    if (sub && curName() === 'photos') sub.textContent = wallSub()
  }

  /** 整库的时间跨度：用筛选选项里的年份表，而不是「已加载 300 张」的年份 */
  function defaultSpan(): string {
    const ys = ((DATA.filterOpts?.years || []) as number[]).filter(y => y > 1900).sort((a, b) => a - b)
    if (!ys.length) return ''
    return ys[0] === ys[ys.length - 1] ? `${ys[0]}` : `${ys[0]} — ${ys[ys.length - 1]}`
  }

  async function enterPhotos() {
    renderPhotos()
    go('photos')
    if (WALL.loaded) return
    await loadWall()
    if (curName() === 'photos') renderPhotos()
    void enrichWallMeta()
    void refreshWallFacts()
  }

  /** 列表末尾的「再看 300 张」：一页 300 对电视来说已经很长，翻到底再给下一批 */
  function moreRow() {
    if (!WALL.hasMore) return ''
    // 区县筛选是「翻倍重取」，一次多要 1200 张；按页取的那种才是一次 300
    const step = WALL.filters.districts.length ? '再多取一些' : '再看 300 张'
    return '<div class="frow gridmore">' +
      `<button class="btn2 f" data-act="wallmore" data-label="加载更多">${step} <i>›</i></button>` +
      `<span>已显示 ${WALL.list.length} 张</span></div>`
  }

  function photoGrid() {
    const list = WALL.list
    if (WALL.loading && !list.length) return '<div class="tv-nodata">正在加载…</div>'
    if (!list.length) {
      return '<div class="tv-nodata">没有符合条件的照片。按「筛选条件」放宽一些，或点「清除筛选」。</div>'
    }
    let h = ''
    let acc = 0
    const per = gridPer()
    const cls = gridCls()
    if (!timeOrdered()) {
      for (let k = 0; k < list.length; k += per) {
        h += '<div class="frow gridrow">'
        for (let j = k; j < Math.min(k + per, list.length); j++) {
          h += photoBtn(list[j], j, cls, `照片 ${j + 1}`)
        }
        h += '</div>'
      }
      return h + moreRow()
    }
    groupsOf(list).forEach(g => {
      // 日期条右侧补地点：单个写名字，多个写「A / B / C 等 N 地」
      h += `<div class="daybar" data-day="${esc(g.title)}"><b>${esc(g.title)}</b>` +
        `<em>${g.items.length} 张</em><span class="dplace"></span></div>`
      for (let k = 0; k < g.items.length; k += per) {
        h += '<div class="frow gridrow">'
        for (let j = k; j < Math.min(k + per, g.items.length); j++) {
          h += photoBtn(g.items[j], acc + j, cls, `照片 ${acc + j + 1}`)
        }
        h += '</div>'
      }
      acc += g.items.length
    })
    return h + moreRow()
  }

  /* ================= 条件分组 =================
     和网页版最大的不同：条件不是「整库那 9 组照抄」，而是跟着当前范围走。
       · 年份 / 媒体类型：直接从这批照片算，绝对准。
       · 相关地点 / 相关分类：服务器没有「按集合分组」的接口，所以用探针实测
         （带上这个条件在这个集合里查 1 张），查不到就不显示。
         —— 这样「植物」里不会出现「汽车」，也不会塞一堆和这个主题无关的条件。
       · 人物 / 来源 / 相机品牌型号：整库维度，在集合里算不出来，只在「所有照片」里给。
     这些条件最终绘制在「就地筛选面板」里（见下面的 FILT / ipHtml）。 */
  interface Facets {
    years: number[]
    /** 选了某一年之后，这一年里有照片的月份（1–12） */
    months: number[]
    /** 选了某年某月之后，这个月里有照片的日期（1–31） */
    days: number[]
    file_types: string[]
    cities: string[]
    districts: { name: string; count: number; city: string; key: string }[]
    categories: string[]
    makes: string[]
    models: string[]
    /** 这个范围里真的有的「来源」（相机 / 截屏 / 其他）。后端不返回 image_type 字段，
     *  只能一个一个探 —— 探不到的不列出来，免得给出「勾了就是 0 张」的假条件。 */
    image_types: string[]
    people: any[]
    /** 这个范围的真实总张数（服务器聚合，不是「已加载张数」） */
    total: number
    /** 逐日计数，给年/月/日级联用 */
    rows: StatRow[]
  }
  const FACET_CACHE = new Map<string, Facets>()
  let applyTimer = 0

  function curFilters(): FilterState {
    return FILT.draft
  }
  /** 本地匹配一组条件。
   *  srvDone = true 表示这批照片是走 /api/photos 拿的 —— 服务器已经按
   *  categories / cities / people / file_types / makes / models / image_types 筛过了，
   *  本地就不要再判这些条件。
   *
   *  为什么必须这样：列表接口 /api/photos **不返回 metadata_info**（只有 /api/photos/detail 返回），
   *  本地判城市只能读 p.metadata_info.city —— 读不到就等于「这张照片不在淮安市」，
   *  于是服务器明明返回了 1 张（实测 /api/photos?categories=小吃&cities=淮安市 → 1 条），
   *  前端二次过滤却把它整批清空，界面显示「0 张」。
   *  用户反馈的「小吃 + 淮安市 选了就无照片」就是这么来的。
   *
   *  原则：本地二次过滤只能「补充收窄」，不能「否掉服务器已经确认的结果」。
   *  拿不到 metadata 的照片一律不判死（宁可多留一张，也不把真实命中清零）。 */
  function matchFilters(p: Photo, f: FilterState, srvDone = false): boolean {
    const ts = photoTime(p) || 0
    const dt = ts ? new Date(ts) : null
    if (f.years.length) {
      const y = dt ? dt.getFullYear() : 0
      if (!f.years.includes(y)) return false
    }
    if (f.months.length) {
      const m = dt ? dt.getMonth() + 1 : 0
      if (!f.months.includes(m)) return false
    }
    if (f.days.length) {
      const d = dt ? dt.getDate() : 0
      if (!f.days.includes(d)) return false
    }
    if (f.file_types.length) {
      const ft = (p as any).panorama_projection ? 'panorama' : String((p as any).file_type || 'image')
      if (!f.file_types.includes(ft)) return false
    }
    const mi = (p as any).metadata_info || {}
    /* 城市：服务器筛过就不再本地判；没筛过才判，而且拿不到地点就不判死。 */
    if (f.cities.length && !srvDone) {
      const c = cleanPlace(mi.city)
      if (c && !f.cities.includes(c)) return false
    }
    /* 区县：服务器没有 districts 参数，只能按照片自带的 metadata 判断。
       没补到 metadata 的照片不判死 —— 否则补 metadata 这一步一失败，整批就变成 0 张。 */
    if (f.districts.length) {
      const d = cleanPlace(mi.district)
      if (d && !f.districts.includes(d)) return false
    }
    /* 相机品牌 / 型号：服务器筛过就不判；没筛过才判，且拿不到就不判死。 */
    if (!srvDone && f.makes.length) {
      const mk = String(mi.make || '')
      if (mk && !f.makes.includes(mk)) return false
    }
    if (!srvDone && f.models.length) {
      const md = String(mi.model || '')
      if (md && !f.models.includes(md)) return false
    }
    /* 来源（相机 / 截屏）：后端返回的 Photo 里**根本没有 image_type 字段**
       （PhotoBase 只有 file_type / size / width / height / duration / filename / photo_time），
       所以本地判这个条件等于「拿空值去比」→ 勾了必然一张都不剩。
       这一项完全交给服务器（/api/photos 认 image_types），本地一个字都不判。 */
    return true
  }

  /** 这批条件里有没有需要 metadata 才能判断的。
   *  srvDone = true 时，cities / makes / models 都由服务器筛过了，不用补 metadata；
   *  区县永远要补（服务器没有 districts 参数）。 */
  function needsMeta(f: FilterState, srvDone = false): boolean {
    if (f.districts.length) return true
    if (srvDone) return false
    return !!(f.cities.length || f.makes.length || f.models.length)
  }

  /** 年份条件 → 服务器端日期范围。区县 / 景区接口认 start_date / end_date，
   *  这样不必把 1600 张照片一页页翻完才能找到 2023 年那批。 */
  /** 兼容旧调用：地点接口要的是「YYYY-MM-DD」，从统一的时间区间上截一下就行 */
  function yearRange(f: FilterState): [string | undefined, string | undefined] {
    const [s, e] = timeRange(f)
    return [s ? s.slice(0, 10) : undefined, e ? e.slice(0, 10) : undefined]
  }

  function hasIn(key: keyof FilterState, val: string | number) {
    return ((curFilters() as any)[key] as (string | number)[]).includes(val)
  }
  function toggleFilter(key: keyof FilterState, val: string | number) {
    const arr = (curFilters() as any)[key] as (string | number)[]
    const i = arr.indexOf(val)
    if (i < 0) arr.push(val)
    else arr.splice(i, 1)
  }
  function clearFilters(f: FilterState) {
    FILTER_KEYS.forEach(k => { (f as any)[k].length = 0 })
  }

  /** 按出现次数取前 n 个 */
  function topKeys(m: Map<string, number>, n: number): string[] {
    return Array.from(m.entries()).sort((a, b) => b[1] - a[1]).slice(0, n).map(e => e[0])
  }
  function bump(m: Map<string, number>, k?: string | null) {
    if (!k) return
    const v = String(k).trim()
    if (v) m.set(v, (m.get(v) || 0) + 1)
  }

  /** 标签（categories）在服务器端是同组 OR：categories=A&categories=B 就是「A 或 B」，
   *  表达不了「A 且 B」。所以探针只能把候选放到别的作用域组里（相册 / 人物 / 城市 / 年份）。
   *  集合本身就是一个标签时无从求交，宁可不给条件，也不能给假条件（以前「植物」里冒出「汽车」就是这个原因）。 */
  async function probeCategory(scope: Record<string, any>, cat: string): Promise<boolean> {
    try {
      const q: Record<string, any> = { ...scope }
      const own = (q.categories as string[] | undefined) || []
      q.categories = own.indexOf(cat) >= 0 ? own : [...own, cat]
      const r = await albumService.getAllPhotos(0, 1, q)
      return !!(r && r.length)
    } catch { return false }
  }

  /** 探一个「范围 + 附加条件」有没有照片。
   *  用来验证面板上列出来的条件是不是真的：探不到就不列，
   *  免得给出「勾了就是 0 张」的假条件。 */
  async function probeScope(scope: Record<string, any>, extra: Record<string, any>): Promise<boolean> {
    try {
      const r = await albumService.getAllPhotos(0, 1, { ...scope, ...extra })
      return !!(r && r.length)
    } catch { return false }
  }

  /* ---- 集合的「真实规模」：总数 / 覆盖年份 / 到过的城市 ----
     列表接口一次最多给 300 张（按时间倒序），拿这 300 张当「全体」去统计，
     就会得到「这个人的筛选条件只有 2026 年、只有安庆市」这种假结果 ——
     实际他有 5267 张、跨 1995—2026、去过 17 个城市。
     服务器有现成聚合：/api/stats/timeline（按天计数）+ /api/location-stats/person-places。 */

  /** 把「集合范围」翻译成 /api/stats/timeline 的参数。
   *  它认 album_id / people / categories / cities / years / start_time / end_time /
   *  file_types / makes / models，而且返回的是**逐日**计数 ——
   *  一份数据同时给出「精确总数 + 年 + 月 + 日」，年/月/日的级联筛选就靠它。 */
  function timelineParams(kind: string, key: string): Record<string, any> {
    if (kind === 'album') return { album_id: key }
    if (kind === 'cat') return { categories: [key] }
    if (kind === 'person' || kind === 'pp') return { people: [key] }
    if (kind === 'place') {
      if (COLL.level === 'city') return { cities: [key] }
      if (COLL.level === 'province') return { provinces: [key] }
      return {}
    }
    if (kind === 'date') return { start_time: `${key}T00:00:00`, end_time: `${key}T23:59:59` }
    if (kind === 'month') {
      const [y, m] = key.split('-').map(x => Number(x))
      if (!y || !m) return {}
      const last = new Date(y, m, 0).getDate()
      return {
        start_time: `${y}-${String(m).padStart(2, '0')}-01T00:00:00`,
        end_time: `${y}-${String(m).padStart(2, '0')}-${last}T23:59:59`,
      }
    }
    if (kind === 'year') {
      const y = Number(key)
      return Number.isFinite(y) && y > 1900 ? { years: [y] } : {}
    }
    return {}
  }

  interface StatRow { y: number; m: number; d: number; c: number }
  const STATS_CACHE = new Map<string, { rows: StatRow[]; total: number } | null>()

  /** 一个范围里「哪年哪月哪天各有多少张」。整个集合只查一次，之后点年份/月份都在内存里算。 */
  async function scopeStats(kind: string, key: string): Promise<{ rows: StatRow[]; total: number } | null> {
    if (kind === 'memory' || kind === 'fp' || kind === 'group') return null
    const ck = `${kind}:${key}:${COLL.level}`
    if (STATS_CACHE.has(ck)) return STATS_CACHE.get(ck) as any
    let out: { rows: StatRow[]; total: number } | null = null
    try {
      const t: any = await albumService.getTimelineStats(undefined, timelineParams(kind, key))
      const rows: StatRow[] = (((t as any)?.timeline || []) as any[])
        .map((r: any) => ({ y: Number(r?.year) || 0, m: Number(r?.month) || 0, d: Number(r?.day) || 0, c: Number(r?.count) || 0 }))
        .filter(r => r.y > 1900)
      out = { rows, total: Number((t as any)?.total_photos || 0) }
    } catch { out = null }
    STATS_CACHE.set(ck, out)
    return out
  }

  /** 人物地点聚合（带 place_key / scene_id）：人物足迹的张数、下钻都靠它 */
  const PLACES_CACHE = new Map<string, any[]>()
  async function personPlaces(personId: string, level: PlaceLevel = 'district'): Promise<any[]> {
    if (!personId) return []
    const ck = `${personId}:${level}`
    if (PLACES_CACHE.has(ck)) return PLACES_CACHE.get(ck) as any[]
    let out: any[] = []
    try {
      const r: any = await locationService.getPersonPlaces(personId, level)
      out = (((r as any)?.places || []) as any[]).filter(p => cleanPlace(p?.name))
    } catch { out = [] }
    PLACES_CACHE.set(ck, out)
    return out
  }

  /** 服务器聚合出来的「2026 — 1995 · 安庆市 等 17 地」 */
  function factsMeta(f: any): string {
    const ys: number[] = (f && f.years) || []
    let span = ''
    if (ys.length) span = ys[0] === ys[ys.length - 1] ? `${ys[0]}` : `${ys[ys.length - 1]} — ${ys[0]}`
    const cities: string[] = (f && f.cities) || []
    const place = cities.length === 1 ? cities[0]
      : cities.length ? `${cities[0]} 等 ${cities.length} 地` : ''
    return [span, place].filter(Boolean).join(' · ')
  }

  /** 某个分类自己的带 metadata 照片（最多 600 张）。
   *  优先按 tag_id 一次取全；拿不到 tag_id 的老数据退化成「先取 id 再补 detail」。 */
  async function scopeCatDetails(name: string): Promise<any[]> {
    try {
      const tg = DATA.cats.find(c => c.name === name)?.tagId
      if (tg) {
        const out: any[] = []
        for (let skip = 0; skip < 600; skip += 200) {
          const page = (await albumService.getAllPhotosDetail(skip, 200, { tag_ids: [tg] })) || []
          out.push(...page)
          if (page.length < 200) break
        }
        if (out.length) return out
      }
      const ids: string[] = []
      for (let skip = 0; skip < 600; skip += 200) {
        const page = (await albumService.getAllPhotos(skip, 200, { categories: [name] })) || []
        page.forEach((p: any) => { if (p?.id) ids.push(String(p.id)) })
        if (page.length < 200) break
      }
      const rows: any[] = []
      for (let i = 0; i < ids.length; i += 60) {
        rows.push(...((await albumService.getAllPhotosDetail(0, 60, { ids: ids.slice(i, i + 60) })) || []))
      }
      return rows
    } catch { return [] }
  }

  /** 这个集合自己的带元数据样本：城市 / 相机 / 人物全部从它真实拍过的内容里统计 */
  async function scopeDetails(kind: string, key: string): Promise<any[]> {
    const p: Record<string, any> | null = (() => {
      /* 分类不能走这个通用分支：/api/photos/detail 没有 categories 参数，
         而 get_all_photos 里那个 tag（按名字）参数压根没实现 —— 传了等于没传，
         服务器把整库照片都返回来了。这就是「美食的分类下勾黄冈市 0 张」的根：
         条件里的城市是从整库样本统计的，根本不是这个分类去过的城市。
         分类单独按 tag_id 取（一个请求拿全，带 metadata）。 */
      if (kind === 'cat') return null
      if (kind === 'album') return { album_id: key }
      if (kind === 'person') return { people: [key] }
      if (kind === 'year') return { years: [Number(key)] }
      if (kind === 'place') {
        if (COLL.level === 'city') return { cities: [key] }
        if (COLL.level === 'province') return { provinces: [key] }
        return null            // 区县 / 景区没有对应的列表参数，只能本地算年份与类型
      }
      return null
    })()
    if (kind === 'cat') return scopeCatDetails(key)
    if (!p) return []
    try {
      if (kind === 'person') {
        // /api/photos/detail 不认 people（列表接口才认），所以这里取「最新 / 中间 / 最早」
        // 三段 id，再按 id 补 metadata —— 这样样本能覆盖这个人的整个时间跨度。
        const st = await scopeStats('person', key)
        const total = Number(st?.total || 0)
        const lastPage = Math.max(1, Math.ceil(total / 60))
        const pgs = Array.from(new Set([1, Math.max(1, Math.floor(lastPage / 2)), lastPage]))
        const lists = await Promise.all(pgs.map(pg => faceApi.getIdentityPhotos(key, pg, 60).catch(() => [] as any[])))
        const ids: string[] = []
        lists.forEach(list => (list || []).forEach((x: any) => { if (x?.id) ids.push(String(x.id)) }))
        const uniq = Array.from(new Set(ids)).slice(0, 180)
        const out: any[] = []
        for (let i = 0; i < uniq.length; i += 60) {
          const rows = await albumService.getAllPhotosDetail(0, 60, { ids: uniq.slice(i, i + 60) })
          out.push(...(rows || []))
        }
        return out
      }
      // 其他集合：三段取样 —— 最新一段 + 最早那一年 + 中间那一年。
      // 只取最新 240 张会让「相机品牌 / 城市」只剩最近那一套器材、那一个城市。
      const ys = (((DATA.filterOpts?.years || []) as number[]) || []).slice().sort((a, b) => a - b)
      const yOld = ys[0]
      const yMid = ys[Math.floor(ys.length / 2)]
      const jobs: Promise<any[]>[] = [albumService.getAllPhotosDetail(0, 120, p)]
      if (yOld) jobs.push(albumService.getAllPhotosDetail(0, 90, { ...p, years: [yOld] }))
      if (yMid && yMid !== yOld) jobs.push(albumService.getAllPhotosDetail(0, 90, { ...p, years: [yMid] }))
      const pages = await Promise.all(jobs)
      const seen = new Set<string>()
      const out: any[] = []
      pages.forEach(list => (list || []).forEach((d: any) => {
        const id = String(d?.id || '')
        if (id && seen.has(id)) return
        if (id) seen.add(id)
        out.push(d)
      }))
      return out
    } catch { return [] }
  }

  /** 某个范围里的区县清单（第三级地点条件）。
   *  · 人物 / 人物+地点：person-places 的 district 聚合，带 place_key，最准
   *  · 整个照片库：启动时取好的 /api/locations?level=district（78 条全能拿到）
   *  · 相册 / 分类：服务器没有「按集合分组」的区县接口，只能按这个集合自己的 metadata 样本算
   *     （样本有限，所以这些范围里的区县条件是「这批照片里出现过的」，不带假数据） */
  async function districtFacets(
    kind: string, key: string, det: any[],
  ): Promise<{ name: string; count: number; city: string; key: string }[]> {
    if (kind === 'person' || kind === 'pp') {
      const list = await personPlaces(key, 'district')
      const out = list.map((p: any) => {
        const parents = String(p.parent_label || '').split('·').map(x => x.trim()).filter(Boolean)
        return {
          name: cleanPlace(p.name),
          count: Number(p.photo_count) || 0,
          city: parents.length > 1 ? parents[parents.length - 1] : (parents[0] || ''),
          key: String(p.place_key || ''),
        }
      }).filter(x => !!x.name)
      // 人物+城市点进来的：只列这个城市下面的区县
      if (kind === 'pp' && COLL.level === 'city' && COLL.key) {
        const same = out.filter(x => x.city === COLL.key)
        if (same.length) return same
      }
      if (out.length) return out
    }
    if ((kind === 'all' || kind === 'wall') && DATA.districts.length) {
      return DATA.districts.map(d => ({ name: d.name, count: d.count, city: '', key: '' }))
    }
    const cnt = new Map<string, number>()
    det.forEach((d: any) => bump(cnt, cleanPlace(d?.metadata_info?.district)))
    return Array.from(cnt.entries()).sort((a, b) => b[1] - a[1])
      .map(([name, count]) => ({ name, count, city: '', key: '' }))
  }

  /** 集合内的可用条件：一律按这个集合真实拍过的内容来算 */
  async function computeFacets(kind: string, key: string, photos: Photo[]): Promise<Facets> {
    const ck = `${kind}:${key}:${COLL.level}`
    const hit = FACET_CACHE.get(ck)
    if (hit) return hit

    const sampleYears = Array.from(new Set(photos.map(p => new Date(photoTime(p) || 0).getFullYear())))
      .filter(y => y > 1900).sort((a, b) => b - a)
    const ft = new Set<string>()
    photos.forEach(p => {
      if (p.file_type) ft.add(p.file_type)
      if ((p as any).panorama_projection) ft.add('panorama')
    })
    const res: Facets = {
      years: sampleYears, months: [], days: [], file_types: Array.from(ft),
      cities: [], districts: [], categories: [], makes: [], models: [], image_types: [], people: [],
      total: photos.length, rows: [],
    }
    FACET_CACHE.set(ck, res)
    if (kind === 'fp' || kind === 'memory') return res

    /* 0) 时间维度改用服务器逐日聚合：
       以前是「拿这 300 张样本的年份去当全集」，所以一个人 30 年 5000 张照片，
       筛选里只有 2026 年。现在一次拿到逐日计数，年份/月份/日期都是真的，
       还能顺带给出精确总张数（用于「匹配 N 张」）。 */
    const st = await scopeStats(kind, key)
    if (st && st.rows.length) {
      res.rows = st.rows
      res.years = Array.from(new Set(st.rows.map(r => r.y))).sort((a, b) => b - a)
      if (st.total) res.total = st.total
    }

    // 1) 本地统计：城市 / 相机品牌 / 相机型号 / 人物
    const det = await scopeDetails(kind, key)
    const cityCnt = new Map<string, number>()
    const makeCnt = new Map<string, number>()
    const modelCnt = new Map<string, number>()
    const ppl = new Map<string, { id: string; name: string; photo_count: number; photo_id?: string; face_rect?: any }>()
    det.forEach((d: any) => {
      const mt = d?.metadata_info || {}
      bump(cityCnt, mt.city)
      bump(makeCnt, mt.make)
      bump(modelCnt, mt.model)
      const list = mt.faces_identities || mt.identities || []
      if (!Array.isArray(list)) return
      list.forEach((f: any) => {
        const id = String(f?.id || f?.identity_id || '')
        if (!id) return
        const cur = ppl.get(id)
        if (cur) cur.photo_count++
        else ppl.set(id, { id, name: f?.identity_name || f?.name || '未命名', photo_count: 1, photo_id: d?.id, face_rect: f?.face_rect })
      })
    })
    res.cities = topKeys(cityCnt, 60)
    res.makes = topKeys(makeCnt, 16)
    res.models = topKeys(modelCnt, 16)
    res.people = Array.from(ppl.values()).sort((a, b) => b.photo_count - a.photo_count).slice(0, 20)
    /* 整库范围有服务器给的完整城市表（38 个），别拿 160 张样本统计出来的 18 个凑数 ——
       否则「地点」条件里一半城市永远选不到。 */
    if ((kind === 'all' || kind === 'wall') && DATA.filterOpts?.cities?.length) {
      res.cities = DATA.filterOpts.cities.slice()
    }

    // 2) 区县：能问服务器的就问服务器，问不到再用样本
    res.districts = await districtFacets(kind, key, det)

    // 人物集合：城市改用服务器聚合（上面那 240 张样本只够算相机和人物）
    if (kind === 'person' || kind === 'pp') {
      const cities = await personPlaces(key, 'city')
      if (cities.length) res.cities = cities.map(p => cleanPlace(p.name)).filter(Boolean).slice(0, 18)
    }

    // 2) 类别：集合自己就是标签时无法求交，直接不给；
    //    区县 / 景区没有对应的列表参数，探针只能落到整库 —— 那样给出的条件全是假的，
    //    「勾了植物却出现汽车」就是这么来的。宁可不给，也不能给假条件。
    // 人物集合：/api/photos 不认 people，探针会落到整库，出来的类别全是假的 —— 宁可不给
    const canProbe = kind !== 'pp' && kind !== 'person' &&
      !(kind === 'place' && COLL.level !== 'city' && COLL.level !== 'province')
    if (kind !== 'cat' && canProbe) {
      const scope = scopeParams(kind, key)
      /* 候选类别用「智能分类」那套细分类别（和分类页同一个标准），
         别再混进来 yolo 检测标签（车 / 猫 / 狗），那是另一个体系。 */
      const cand = DATA.cats.map(c => c.name).filter(c => c !== key).slice(0, 12)
      const hits = await Promise.all(cand.map(c => probeCategory(scope, c)))
      res.categories = cand.filter((_, i) => hits[i])
    }

    /* 2) 来源（相机拍摄 / 截屏 / 其他）：
       后端返回的 Photo 里没有 image_type 字段，没法像城市那样本地统计，
       只能一个一个探 —— 探不到的不列出来。
       不探的后果：面板里列着「截屏」，可这个分类里一张截屏都没有，勾上就是 0 张。
       （「人物 + 地点」「区县 / 景区」这两类范围本来就是关掉来源条件的，不受影响。） */
    const canScope = kind !== 'pp' &&
      !(kind === 'place' && COLL.level !== 'city' && COLL.level !== 'province')
    if (canScope) {
      const its = (DATA.filterOpts?.image_types || []).filter(v => IMAGE_LABEL[v])
      if (its.length) {
        const scope = scopeParams(kind, key)
        const hits = await Promise.all(its.map(t => probeScope(scope, { image_types: [t] })))
        res.image_types = its.filter((_, i) => hits[i])
      }
    }
    FACET_CACHE.set(ck, res)
    return res
  }

  function buildFilterGroups(facets: Facets | null, sel?: FilterState) {
    const o = DATA.filterOpts || ({} as FilterOptions)
    const out: { key: string; label: string; hint: string; chips: { label: string; val: string }[]; people?: any[] }[] = []
    const wall = FILT.target === 'wall'
    const scoped = !!facets
    const cur = sel || FILT.draft
    /* ---- 哪些条件在这个集合里没有意义 / 做不到 ----
       · 集合本身就是某个地点：再给「地点」条件只会变成「A 或 B」，与「在这个地点里挑」矛盾；
       · 集合本身就是某个人：再给「人物」条件同理；
       · 区县 / 景区 / 人物地点没有列表参数，只能取回来本地筛，而列表接口不带来源字段，
         所以「来源」在这里做不到「勾了就只剩它」—— 宁可不给。 */
    const collKind = !wall ? COLL.kind : ''
    const hideCities = collKind === 'place' || collKind === 'pp'
    /* 区县条件只在「已经在这个区县里」时没意义；在城市集合里反而是最有用的一级。 */
    const hideDistricts = collKind === 'pp' || (collKind === 'place' && (COLL.level === 'district' || COLL.level === 'province'))
    const hidePeople = collKind === 'person' || collKind === 'pp'
    const hideImageType = collKind === 'pp' ||
      (collKind === 'place' && COLL.level !== 'city' && COLL.level !== 'province')

    /* 年份不再截断到 16 个：一个人可能横跨 30 年，截掉就等于「选不到 1995 年」。 */
    const years = (facets ? facets.years : (o.years || [])).slice().sort((a, b) => b - a)
    if (years.length) out.push({
      key: 'years', label: '拍摄年份', hint: scoped ? '这个范围里出现过的年份' : '整库出现过的年份',
      chips: years.map(y => ({ label: `${y}`, val: String(y) })),
    })

    /* ---- 月份 / 日期：接在年份后面的级联 ----
       只有「选定了唯一一年」时才给月份（不然 5 月到底哪年的 5 月说不清）；
       只有「选定了唯一一年 + 唯一一月」时才给日期。计数来自服务器的逐日聚合。 */
    const rows = (facets ? facets.rows : WALL_ROWS) || []
    if (rows.length) {
      const yr = cur.years.length === 1 ? cur.years[0] : 0
      if (yr) {
        const mCnt = new Map<number, number>()
        rows.forEach(r => { if (r.y === yr && r.m) mCnt.set(r.m, (mCnt.get(r.m) || 0) + r.c) })
        const months = Array.from(mCnt.keys()).sort((a, b) => a - b)
        if (months.length > 1) out.push({
          key: 'months', label: '月份', hint: `${yr} 年里有照片的月份`,
          chips: months.map(m => ({ label: `${m} 月`, val: String(m) })),
        })
      }
      const mo = cur.years.length === 1 && cur.months.length === 1 ? cur.months[0] : 0
      if (yr && mo) {
        const dCnt = new Map<number, number>()
        rows.forEach(r => { if (r.y === yr && r.m === mo && r.d) dCnt.set(r.d, (dCnt.get(r.d) || 0) + r.c) })
        const days = Array.from(dCnt.keys()).sort((a, b) => a - b)
        if (days.length > 1) out.push({
          key: 'days', label: '日期', hint: `${yr} 年 ${mo} 月里有照片的日子`,
          chips: days.map(d => ({ label: `${d} 日`, val: String(d) })),
        })
      }
    }

    const fts = (facets ? facets.file_types : (o.file_types || []))
      .filter(v => FILE_LABEL[v])
    if (fts.length > 1 || (fts.length === 1 && fts[0] !== 'image')) {
      out.push({
        key: 'file_types', label: '媒体类型', hint: '图片 / 视频 / 实况 / 全景',
        chips: fts.map(v => ({ label: FILE_LABEL[v] || v, val: v })),
      })
    }

    /* 城市、区县都不再截断：整库 38 个城市 / 78 个区县，截到 18 / 24 就等于
       有一半地方根本选不到 —— 用户要的是「县级筛选」，那就一个不能少。
       取值区是 8 列一行、可纵向滚动，78 个区县排 10 行，翻得到。 */
    const cities = (facets ? facets.cities : (o.cities || []))
    if (cities.length && !hideCities) {
      out.push({
        key: 'cities', label: '地点', hint: scoped ? `这个范围里拍过 ${facets!.cities.length} 个城市` : `共 ${(o.cities || []).length} 个城市`,
        chips: cities.map(c => ({ label: c, val: c })),
      })
    }

    /* ---- 区县：地点条件的第三级 ----
       市一级分不清「青岛市 294 张」里到底哪几处在青岛，区县才说得清。 */
    const dis = facets
      ? facets.districts
      : DATA.districts.map(d => ({ name: d.name, count: d.count, city: '', key: '' }))
    if (dis.length && !hideDistricts) {
      out.push({
        key: 'districts', label: '区县',
        hint: scoped ? `这个范围里拍过 ${facets!.districts.length} 个区县` : `共 ${DATA.districts.length} 个区县`,
        chips: dis.map(d => ({ label: `${d.name}${d.city ? ` · ${d.city}` : ''}`, val: d.name })),
      })
    }

    const ppl = facets ? facets.people : (o.person_options || [])
    if (ppl.length && !hidePeople) {
      out.push({
        key: 'people', label: '人物',
        hint: scoped ? `这个范围里出现 ${ppl.length} 人` : `已识别 ${ppl.length} 人`,
        chips: [], people: ppl.slice(0, 20),
      })
    }

    const cats = (facets ? facets.categories : (o.categories || [])).slice(0, wall ? 20 : 12)
    if (cats.length) {
      out.push({
        key: 'categories', label: '类别',
        hint: scoped ? '和这个范围同时出现的分类' : `共 ${(o.categories || []).length} 类`,
        chips: cats.map(c => ({ label: c, val: c })),
      })
    }

    const its = (facets ? facets.image_types : (o.image_types || [])).filter(v => IMAGE_LABEL[v])
    if (its.length && !hideImageType) {
      out.push({
        key: 'image_types', label: '来源',
        hint: scoped ? '这个范围里真的有的来源' : '相机 / 截屏',
        chips: its.map(v => ({ label: IMAGE_LABEL[v], val: v })),
      })
    }

    const makes = (facets ? facets.makes : (o.makes || [])).filter(Boolean)
    if (makes.length) {
      out.push({
        key: 'makes', label: '相机品牌', hint: scoped ? '这个范围里用过的品牌' : '来自照片 EXIF',
        chips: makes.slice(0, 16).map(v => ({ label: v, val: v })),
      })
    }

    const models = (facets ? facets.models : (o.models || [])).filter(Boolean)
    if (models.length) {
      out.push({
        key: 'models', label: '相机型号', hint: scoped ? '这个范围里用过的型号' : `共 ${models.length} 种`,
        chips: models.slice(0, 16).map(v => ({ label: v, val: v })),
      })
    }
    return out
  }

  /* ================= 就地筛选 / 排序面板 =================
     以前点「筛选条件」/「排序」会跳到一个新屏，把照片整片盖住；现在改成：
       · 按钮下方就地展开一条全宽、矮的控制带（约 150px 高）
       · 面板在文档流里，照片顺延下移，永远不会被挡
       · 勾条件 / 换排序立刻重查，只重画下面的照片墙 —— 所见即所得
       · 只有主动按「完成」或返回键才收起
     面板结构固定三行（页签 / 分组 / 取值），所以切分组时焦点不会乱跑。 */

  interface FacetGroup {
    key: string
    label: string
    hint: string
    chips: { label: string; val: string }[]
    people?: any[]
  }

  const FILT = {
    open: false,
    mode: 'filter' as 'filter' | 'sort',
    target: 'wall' as 'wall' | 'coll',
    group: 'years',
    groups: [] as FacetGroup[],
    draft: emptyFilters(),
    sort: 'photo_time',
    dir: 'desc',
    count: 0,
    counting: false,
    loadingFacets: false,
  }
  let ipTimer = 0
  /* 整库（所有照片）没有 facets 对象可算，但「年 → 月 → 日」的级联同样需要逐日聚合。
     这里单独存一份整库的逐日计数，只用一次请求，之后走 STATS_CACHE。 */
  let WALL_ROWS: StatRow[] = []
  async function ensureWallRows() {
    if (WALL_ROWS.length) return WALL_ROWS
    const st = await scopeStats('wall', '')
    WALL_ROWS = st?.rows || []
    return WALL_ROWS
  }

  /** 照片页和集合页各有一块面板，必须按「当前屏」去找，否则会拿到另一屏那块收起的 */
  function panelEl(): HTMLElement | null {
    return curScreen()?.querySelector<HTMLElement>('.inpanel') || null
  }

  function cloneFilters(f: FilterState): FilterState {
    return {
      file_types: f.file_types.slice(), years: f.years.slice(), cities: f.cities.slice(),
      people: f.people.slice(), categories: f.categories.slice(), image_types: f.image_types.slice(),
      makes: f.makes.slice(), models: f.models.slice(),
      districts: f.districts.slice(), months: f.months.slice(), days: f.days.slice(),
    }
  }

  function ipScopeTotal(): number {
    return FILT.target === 'coll' ? COLL.photos.length : WALL.list.length
  }

  function ipGroupNow(): FacetGroup | undefined {
    return FILT.groups.find(g => g.key === FILT.group) || FILT.groups[0]
  }

  /** 取值区分行摆：每行最多 8 颗（人物 5 颗，头像更宽）。
   *  原来是一整块 flex-wrap，遥控器只认「一行 = 一个 focus 组」，
   *  于是第二行往下的条件根本按不到 —— 用户说的「条件选项无法选中」就是这个。 */
  function ipValRows(items: string[], per: number, label: string): string {
    if (!items.length) return ''
    let out = ''
    for (let i = 0; i < items.length; i += per) {
      out += `<div class="frow ipvalrow" data-row="${esc(label)}" style="--n:${per}">` +
        items.slice(i, i + per).join('') + '</div>'
    }
    return out
  }

  /** 当前组里可选的取值：普通 chip，或者带人脸的 pchip */
  function ipVals(): string {
    const g = ipGroupNow()
    if (!g) return '<span class="ipempty">这个范围里没有可选条件</span>'
    if (FILT.loadingFacets) return '<span class="ipempty">正在读取这个范围的条件…</span>'

    if (g.key === 'people' && g.people?.length) {
      return ipValRows(g.people.map((p: any) =>
        pchip(p.id, p.name || '未命名', p.photo_count || 0, p.photo_id, p.face_rect)), 5, '人物')
    }
    if (!g.chips.length) return '<span class="ipempty">这个范围里没有可选值</span>'
    return ipValRows(g.chips.map(c =>
      chip(c.label, hasIn(g.key as keyof FilterState,
        (NUM_GROUPS as readonly string[]).includes(g.key) ? Number(c.val) : c.val),
        g.key, c.val)), 8, g.label)
  }

  function ipHtml(): string {
    const n = activeOf(FILT.draft)
    const tot = ipScopeTotal()
    /* 勾了区县时服务器的时间轴聚合给不出这个条件的总数，只能报「已取回来多少张」 */
    const byDist = FILT.draft.districts.length > 0
    const match = FILT.counting
      ? '正在查询…'
      : byDist
        ? `已筛出 ${Math.max(tot, FILT.count).toLocaleString()} 张`
        : `匹配 ${Math.max(tot, FILT.count).toLocaleString()} 张`
    // 第一行不再重复上面的「筛选 / 排序」两个按钮：那两颗就在头顶，再画一遍只是噪声。
    let h = '<div class="frow ipbar" data-row="面板">'
    h += `<span class="iplab">${FILT.mode === 'filter' ? '筛选条件' : '排序方式'}</span>`
    h += `<span class="ipnote">${FILT.mode === 'filter'
      ? (n ? `已选 ${n} 个 · 勾一下就生效` : '勾选即时生效，照片会跟着变')
      : esc(sortLabel(FILT.sort, FILT.dir))}</span>`
    h += '<span class="ipsp"></span>'
    h += `<span class="ipn">${esc(match)}</span>`
    if (FILT.mode === 'filter' && n) {
      h += `<button class="ipbtn f" data-act="ipclear" data-label="清除全部">清除 ${n}</button>`
    }
    h += '<button class="ipbtn done f" data-act="ipdone" data-label="完成">完成</button>'
    h += '</div>'

    if (FILT.mode === 'filter') {
      h += '<div class="frow ipgroups" data-row="条件分组">'
      FILT.groups.forEach(g => {
        const c = (FILT.draft as any)[g.key]?.length || 0
        h += `<button class="ipg f${FILT.group === g.key ? ' on' : ''}" data-act="ipgroup"` +
          ` data-g="${g.key}" data-label="${esc(g.label)}">${esc(g.label)}${c ? `<em>${c}</em>` : ''}</button>`
      })
      h += '</div>'
      h += `<div class="ipvals" data-row="${esc(ipGroupNow()?.label || '条件')}">${ipVals()}</div>`
    } else {
      h += '<div class="frow ipvals" data-row="排序">'
      SORTS.forEach(s => {
        const on = FILT.sort === s[0]
        h += `<button class="chip f${on ? ' on' : ''}" data-act="ipsort" data-sort="${s[0]}"` +
          ` data-label="${esc(s[1])}">${esc(s[1])}${on ? '<span class="ck">✓</span>' : ''}</button>`
      })
      h += '<span class="ipdiv"></span>'
      ;([['desc', '倒序 ↓'], ['asc', '正序 ↑']] as const).forEach(d => {
        const on = FILT.dir === d[0]
        h += `<button class="chip f${on ? ' on' : ''}" data-act="ipdir" data-dir="${d[0]}"` +
          ` data-label="${esc(d[1])}">${esc(d[1])}${on ? '<span class="ck">✓</span>' : ''}</button>`
      })
      h += '</div>'
    }
    return h
  }

  /** 面板容器：收起时高度为 0，不占位 */
  function ipPanel(): string {
    return `<div class="inpanel${FILT.open ? ' open' : ''}" data-ipp="${FILT.target}">${FILT.open ? ipHtml() : ''}</div>`
  }

  /** 左右走到「拍摄年份 / 媒体类型 / 地点 …」这些分组按钮时，自动展开该组的细分值。
   *  用户不必再按一下 OK：焦点停在哪个分组，下面立刻换成那一组的选项。
   *  只重画取值区（不动分组按钮本身），焦点自然留在原按钮上。 */
  function ipAutoGroup() {
    if (!FILT.open || FILT.mode !== 'filter') return
    const el = focusEl
    if (!el || el.getAttribute('data-act') !== 'ipgroup') return
    const g = el.getAttribute('data-g') || ''
    if (!g || g === FILT.group) return
    FILT.group = g
    const p = panelEl()
    if (p) {
      p.querySelectorAll<HTMLElement>('[data-act="ipgroup"]').forEach(b =>
        b.classList.toggle('on', b.getAttribute('data-g') === g))
      const vals = p.querySelector<HTMLElement>('.ipvals')
      if (vals) {
        vals.setAttribute('data-row', ipGroupNow()?.label || '条件')
        vals.innerHTML = ipVals()
      }
    }
    locate(el)
  }

  function refreshPage() {
    if (curName() === 'albumdetail') renderCollection()
    else renderPhotos()
  }

  function focusInPanel(sel: string) {
    const el = panelEl()?.querySelector<HTMLElement>(sel)
    if (el) locate(el)
  }

  /** 打开面板：把当前范围的筛选/排序复制成草稿，再就地展开 */
  async function openInline(mode: 'filter' | 'sort') {
    const target: 'wall' | 'coll' = curName() === 'albumdetail' ? 'coll' : 'wall'
    const src = target === 'coll' ? COLLF : WALL
    FILT.open = true
    FILT.mode = mode
    FILT.target = target
    FILT.draft = cloneFilters(src.filters)
    FILT.sort = src.sort
    FILT.dir = src.dir
    FILT.count = target === 'coll' ? COLL.photos.length : WALL.list.length
    FILT.counting = false
    if (!FILT.groups.some(g => g.key === FILT.group)) FILT.group = 'years'

    if (target === 'wall') {
      // 先把整库的逐日计数捞回来，月份 / 日期级联才有数据可用
      FILT.loadingFacets = true
      FILT.groups = buildFilterGroups(null, FILT.draft)
      refreshPage()
      focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
      await ensureWallRows()
      if (!FILT.open || FILT.target !== 'wall') return
      FILT.groups = buildFilterGroups(null, FILT.draft)
      FILT.loadingFacets = false
      refreshPage()
      focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
      return
    } else {
      const cached = FACET_CACHE.get(`${COLL.kind}:${COLL.key}:${COLL.level}`)
      FILT.groups = buildFilterGroups(cached || null, FILT.draft)
      FILT.loadingFacets = !cached
    }
    refreshPage()
    const sel = mode === 'filter'
      ? `[data-act="ipgroup"][data-g="${FILT.group}"]`
      : '[data-act="ipsort"].on'
    focusInPanel(sel)

    if (target === 'coll' && FILT.loadingFacets) {
      const f = await computeFacets(COLL.kind, COLL.key, COLL.photos)
      if (!FILT.open || FILT.target !== 'coll') return
      FILT.groups = buildFilterGroups(f, FILT.draft)
      FILT.loadingFacets = false
      refreshPage()
      focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
    }
  }

  /** 时间条件变了，分组要跟着重算（月份 / 日期是级联出来的）。
   *  只重画面板这一屏，照片墙等 ipApply 的防抖回来再更新，避免连点两下打两次请求。 */
  async function rebuildFilterGroups() {
    if (FILT.target === 'wall') {
      if (!FILT.open) return
      FILT.groups = buildFilterGroups(null, FILT.draft)
      refreshPage()
      focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
      return
    }
    const f = await computeFacets(COLL.kind, COLL.key, COLL.photos)
    if (!FILT.open || FILT.target !== 'coll') return
    FILT.groups = buildFilterGroups(f, FILT.draft)
    if (!FILT.groups.some(g => g.key === FILT.group)) FILT.group = 'years'
    refreshPage()
    focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
  }

  /** 收起面板。返回 true 表示「这次返回键被面板吃掉了」 */
  function closeInline(restore = true) {
    if (!FILT.open) return false
    const mode = FILT.mode
    FILT.open = false
    clearTimeout(ipTimer)
    refreshPage()
    if (restore) {
      const el = curScreen()?.querySelector<HTMLElement>(`[data-act="${mode}"]`)
      if (el) locate(el)
    }
    return true
  }

  /** 当前条件下「究竟有多少张」——问服务器的逐日聚合，不拿加载页数凑。 */
  async function exactCount(): Promise<number> {
    try {
      const base = FILT.target === 'coll'
        ? timelineParams(COLL.kind, COLL.key)
        : {}
      if (FILT.target === 'coll' && !Object.keys(base).length && !activeOf(FILT.draft)) return -1
      const p = pushFilters({ ...base }, FILT.draft)
      const t: any = await albumService.getTimelineStats(undefined, p)
      const n = Number((t as any)?.total_photos)
      return Number.isFinite(n) ? n : -1
    } catch { return -1 }
  }

  function ipSchedule() {
    clearTimeout(ipTimer)
    FILT.counting = true
    const n = panelEl()?.querySelector('.ipn')
    if (n) n.textContent = '正在查询…'
    ipTimer = window.setTimeout(() => { void ipApply() }, 380)
  }

  /** 应用草稿：只重画照片墙 + 计数，面板本身和焦点都不动 */
  async function ipApply() {
    clearTimeout(ipTimer)
    if (FILT.target === 'coll') {
      COLLF.filters = FILT.draft
      COLLF.sort = FILT.sort
      COLLF.dir = FILT.dir
      COLL.photos = await loadCollection(COLL.kind, COLL.key)
      COLL.hasMore = COLL.photos.length >= COLL.cap
      const g = document.getElementById('tv-ad-grid')
      if (g) {
        g.innerHTML = COLL.photos.length
          ? collGrid(COLL.photos)
          : '<div class="tv-nodata">没有符合条件的照片。放宽一些条件，或按「清除全部」。</div>'
        refreshDayPlaces('tv-ad-grid', COLL.photos, 'day')
      }
    } else {
      WALL.filters = FILT.draft
      WALL.sort = FILT.sort
      WALL.dir = FILT.dir
      WALL.loaded = false
      WALL.dcap = 1200
      await loadWall()
      const g = document.getElementById('tv-ph-grid')
      if (g) g.innerHTML = photoGrid()
      // 换了一批照片，日期条上的地点要跟着补（否则勾了区县以后那一行全是空的）
      if (!WALL.metaDone) void enrichWallMeta()
      // 右上角三个数跟着条件重算（否则筛完还写着整库的 38263 张 / 38 座城市）
      void refreshWallFacts()
    }
    FILT.counting = false
    /* 「匹配 N 张」改成服务器的真实计数：
       以前显示的是「这次加载回来多少张」，一页 300 就是 300+，用户永远不知道到底有多少。
       /api/stats/timeline 认全部条件，一次就能给出精确总数。
       唯一的例外是勾了区县 —— 那个条件服务器的时间轴聚合不认（照片是走地点接口取的），
       这时候不能拿整库总数糊弄，改成「已筛出 N 张」，N 就是这次真正取回来的张数。 */
    const byDistrict = FILT.draft.districts.length > 0
    if (byDistrict) {
      const got = FILT.target === 'coll' ? COLL.photos.length : WALL.list.length
      const moreTxt = FILT.target === 'coll' ? COLL.hasMore : WALL.hasMore
      const exact = FILT.target === 'wall' ? await exactDistrictTotal(FILT.draft) : -1
      FILT.count = exact >= 0 ? exact : got
      const n0 = panelEl()?.querySelector('.ipn')
      if (n0) n0.textContent = exact >= 0
        ? `匹配 ${exact.toLocaleString()} 张`
        : `已筛出 ${got.toLocaleString()} 张${moreTxt ? '以上' : ''}`
    } else {
      const real = await exactCount()
      FILT.count = real >= 0 ? real : ipScopeTotal()
      const n0 = panelEl()?.querySelector('.ipn')
      if (n0) n0.textContent = `匹配 ${FILT.count.toLocaleString()} 张`
    }
    const sub = curScreen()?.querySelector('.psub')
    if (sub) {
      sub.textContent = FILT.target === 'coll'
        ? `${COLL.total > COLL.photos.length ? `${COLL.total.toLocaleString()} 张 · 已显示 ${COLL.photos.length}` : `${COLL.photos.length} 张`}` +
          `${activeOf(COLLF.filters) ? ` · 已选 ${activeOf(COLLF.filters)} 个条件` : ''}` +
          `${COLL.metaTxt ? ` · ${COLL.metaTxt}` : ''}`
        : wallSub()
    }
    syncToolbar()
  }

  /** 工具行也得跟着变：点了「文件大小」之后，那颗按钮上不能还写着「拍摄时间」 */
  function syncToolbar() {
    const bar = curScreen()?.querySelector('.phtools')
    if (!bar) return
    const btn = bar.querySelector<HTMLElement>('[data-act="sort"]')
    if (btn) {
      const lbl = FILT.target === 'coll'
        ? `排序 · ${sortLabel(COLLF.sort, COLLF.dir)}`
        : `排序 · ${sortLabel(WALL.sort, WALL.dir)}`
      const svg = btn.querySelector('svg')
      btn.textContent = ''
      if (svg) btn.appendChild(svg)
      btn.appendChild(document.createTextNode(lbl))
      btn.setAttribute('data-label', '排序方式')
    }
    const fbtn = bar.querySelector<HTMLElement>('[data-act="filter"]')
    if (fbtn) {
      const cnt = activeOf(FILT.target === 'coll' ? COLLF.filters : WALL.filters)
      const em = fbtn.querySelector('em')
      if (cnt && em) em.textContent = String(cnt)
      else if (cnt && !em) fbtn.insertAdjacentHTML('beforeend', `<em>${cnt}</em>`)
      else if (!cnt && em) em.remove()
      fbtn.classList.toggle('hot', !!cnt)
    }
  }

  function wallSub(): string {
    const n = activeOf(WALL.filters)
    if (WALL.loading) return '正在按条件查询…'
    /* 「共 N 张」用真实总数（服务器逐日聚合给的那个），不是「这次取回多少张」。
       以前一页 300 就写「共 300 张」，跟右上角的 38263 直接打架。 */
    const total = WALL.facts.total || WALL.list.length
    const head = WALL.facts.rough
      ? `已筛出 ${WALL.list.length} 张${WALL.hasMore ? '以上' : ''}`
      : WALL.hasMore
        ? `共 ${total.toLocaleString()} 张 · 已显示 ${WALL.list.length} · 往下翻还有`
        : `共 ${total.toLocaleString()} 张`
    return head +
      `${n ? ` · 已选 ${n} 个条件` : ''}` +
      `${timeOrdered() ? '' : ' · ' + sortLabel(WALL.sort, WALL.dir)}`
  }

  /** 同一行里单选：只切 on 状态，不重画 DOM（焦点不丢） */
  function markOneIn(row: HTMLElement | null, el: HTMLElement) {
    row?.querySelectorAll<HTMLElement>('.chip').forEach(c => {
      const on = c === el
      c.classList.toggle('on', on)
      const ck = c.querySelector('.ck')
      if (on && !ck) c.insertAdjacentHTML('beforeend', '<span class="ck">✓</span>')
      if (!on && ck) ck.remove()
    })
  }

  /* ================= 我的相册 =================
     网页版「相册」就是用户自己整理的相册；人像、位置、分类各有自己的入口，
     所以这里不再塞 4 个页签 —— 那正是上一版「功能重复」的来源。 */
  function renderAlbums() {
    const host = S.albums
    if (!host) return
    let h = topbar('我的相册', `${DATA.albums.length} 个 · 从所有照片里挑选整理`, '点开看这个相册的全部照片')
    h += gridOf(DATA.albums.map(a => albumCard(a, true)), 5, '我的相册') ||
      '<div class="tv-nodata">还没有相册。在手机端或网页端新建相册、把照片放进去，这里就会出现。</div>'
    host.innerHTML = h
  }

  /* ================= 具体人物 =================
     对应网页版「人物」的「个人 / 合影」两个视图。 */
  const PPL = { tab: 'solo' as 'solo' | 'group', groups: [] as GroupCard[], loaded: false, loading: false }

  async function loadGroups() {
    if (PPL.loading) return
    PPL.loading = true
    try {
      const list = await faceApi.listGroupAlbums()
      PPL.groups = ((list || []) as any[]).map((a: any) => {
        const ids = (a.identities || []).map((i: any) => String(i.identity_id)).sort()
        const names = (a.identities || []).map((i: any) => String(i.identity_name || '未命名')).join('、')
        return { key: ids.join(','), ids, names, count: Number(a.photo_count || 0) || 0, cover: coverOf(a.cover) }
      }).filter(g => g.ids.length > 1)
    } catch {
      PPL.groups = []
      say('合影加载失败', 2600, true)
    }
    PPL.loading = false
    PPL.loaded = true
  }

  function renderPersons() {
    const host = S.persons
    if (!host) return
    if (!PPL.loaded && !PPL.loading) {
      void (async () => {
        await loadGroups()
        if (curName() === 'persons' && PPL.tab === 'group') renderPersons()
      })()
    }
    let h = topbar('具体人物', PPL.tab === 'solo'
      ? `已识别 ${DATA.people.length} 人 · 点开看这个人的全部照片`
      : `${PPL.groups.length} 组合影 · 同一张照片里出现的人`,
      '个人 / 合影')
    h += '<div class="frow tabs" data-row="分区">'
    h += tab(`个人 ${DATA.people.length}`, PPL.tab === 'solo', 'ppltab', 'solo')
    h += tab(`合影 ${PPL.groups.length || ''}`.trim(), PPL.tab === 'group', 'ppltab', 'group')
    h += '</div>'

    if (PPL.tab === 'solo') {
      h += gridOf(DATA.people.map(p => personCard(p, true)), 6, '人物') ||
        '<div class="tv-nodata">还没识别人像，去手机端跑一次识别</div>'
    } else if (PPL.loading) {
      h += '<div class="tv-nodata">正在整理合影…</div>'
    } else {
      h += gridOf(PPL.groups.map(g => groupCard(g)), 4, '合影') ||
        '<div class="tv-nodata">还没有合影。同一张照片里出现两个人以上，这里就会自动归组。</div>'
    }
    host.innerHTML = h
  }

  function groupCard(g: GroupCard) {
    return `<button class="alcard grp f grid" data-act="group" data-key="${esc(g.key)}" data-names="${esc(g.names)}" data-label="${esc(g.names)}">` +
      `<span class="cover">${imgHtml(g.cover)}</span>` +
      `<b>${esc(g.names)}</b><small>${g.count} 张</small></button>`
  }

  function switchPplTab(t: 'solo' | 'group') {
    PPL.tab = t
    renderPersons()
    ensure()
    const btn = S.persons?.querySelector<HTMLElement>(`[data-tab="${t}"]`)
    if (btn) {
      for (let i = 0; i < groups.length; i++) {
        const j = groups[i].indexOf(btn)
        if (j >= 0) { gi = i; ci = j; paint(); break }
      }
    }
    if (t === 'group' && !PPL.loaded && !PPL.loading) {
      void (async () => {
        await loadGroups()
        if (curName() === 'persons' && PPL.tab === 'group') { renderPersons(); ensure() }
      })()
    }
  }

  /* ================= 集合详情（相册 / 分类 / 人物 / 地点 / 合影 / AI 记忆） ================= */
  const COLL = {
    kind: '', key: '', title: '', story: '',
    photos: [] as Photo[],
    sub: '', place: '', people: '', dateText: '',
    level: 'city' as PlaceLevel,
    sceneId: '',
    /** 「人物足迹」点进来的：这个人 + 这个地点 */
    ppPlace: '',
    /** 精确行政区标识（place_key）。有它下钻才不会把同名区县混在一起 */
    placeKey: '',
    allowFilter: true,
    /** 这批照片的 metadata（时间 / 地点）补全没有 */
    metaDone: false,
    /** 集合的真实总数（一次只取 cap 张，标题不能写「600+」了事） */
    total: 0,
    /** 服务器聚合出来的「1995 — 2026 · 安庆市 等 17 地」，供副标题复用 */
    metaTxt: '',
    /** 一次取多少张（点「再看」翻倍）。以前写死 300/900，超过就再也看不到了 */
    cap: 600,
    hasMore: false,
    loadingMore: false,
  }

  /** 集合的「范围」：统一翻译成 /api/photos 的参数 */
  function scopeParams(kind: string, key: string): Record<string, any> {
    if (kind === 'album') return { album_id: key }
    if (kind === 'date') return { start_time: `${key}T00:00:00`, end_time: `${key}T23:59:59` }
    if (kind === 'month') {
      // key = 2026-05
      const [y, m] = key.split('-').map(x => Number(x))
      if (!y || !m) return {}
      const last = new Date(y, m, 0).getDate()
      return { start_time: `${y}-${String(m).padStart(2, '0')}-01T00:00:00`, end_time: `${y}-${String(m).padStart(2, '0')}-${last}T23:59:59` }
    }
    if (kind === 'pp') return { people: [key] }
    if (kind === 'cat') return { categories: [key] }
    if (kind === 'person') return { people: [key] }
    if (kind === 'place') {
      /* 城市 / 省份列表接口认名字（cities / provinces），区县和景区不认，
         那两级在 loadCollection 里改走 /api/locations/{地名}/photos。 */
      if (COLL.level === 'city') return { cities: [key] }
      if (COLL.level === 'province') return { provinces: [key] }
      return {}
    }
    if (kind === 'year') {
      const y = Number(key)
      return Number.isFinite(y) && y > 1900 ? { years: [y] } : {}
    }
    return {}
  }

  async function loadCollection(kind: string, key: string): Promise<Photo[]> {
    try {
      if (kind === 'fp') {
        const out: Photo[] = []
        /* 多选年份时每年取一次再合并（服务器只认一个 year 参数）。 */
        const ys = FP.yearsSel.length ? FP.yearsSel.slice() : [null]
        for (const y of ys) {
          for (let skip = 0; skip < 72; skip += 24) {
            const page = (await footprintApi.photos(key, y, skip)) || []
            out.push(...page)
            if (page.length < 24) break
          }
        }
        return out
      }
      if (kind === 'memory') return []
      /* ---- 人物 / 人物+地点 ----
         服务器 /api/photos 的 people 参数（传人物 UUID）是有效的，years / cities /
         makes / models / file_types / start_time / end_time 也全认，所以「这个人」的照片
         直接交给服务器筛。
         但「这个人 + 某个地点」不能这么拼：/api/photos 不认 districts，城市 / 省份参数
         又只能按名字匹配。这种下钻统一走 /api/locations/{地名}/photos：
         带上 level + place_key（景区带 scene_id）+ person_id，服务器一次筛干净，
         同名区县也不会串（「青岛市 294 张里混进别处照片」就是这么来的）。 */
      if (kind === 'person' || kind === 'pp') {
        const sel = COLLF.filters
        const [d1, d2] = timeRange(sel)
        const pid = key
        /* 人物足迹点进来的那个地点（层级由卡片自己带），或者筛选里勾了区县 */
        const plc = kind === 'pp' ? COLL.ppPlace : (sel.districts.length === 1 ? sel.districts[0] : '')
        if (plc) {
          const lv = (kind === 'pp' ? COLL.level : 'district') as PlaceLevel
          const pk = kind === 'pp' ? COLL.placeKey : await districtKeyOf(sel.districts[0], pid)
          const sc = kind === 'pp' ? COLL.sceneId : ''
          const out: Photo[] = []
          for (let skip = 0; skip < COLL.cap; skip += 100) {
            const page = (await locationService.getLocationPhotos(
              plc, lv, skip, 100, d1, d2, sc || undefined, pk || undefined, pid)) || []
            out.push(...page)
            if (page.length < 100) break
          }
          if (needsMeta(sel)) await enrichPhotosMeta(out, out.length)
          return out.filter(p => matchFilters(p, sel))
        }
        const params = pushFilters(
          { ...scopeParams(kind, key), ...sortParams(COLLF.sort, COLLF.dir) },
          sel,
        )
        const list = (await albumService.getAllPhotos(0, Math.min(COLL.cap, 600), params as any)) || []
        /* 走的是 /api/photos：城市 / 品牌 / 型号 / 类别服务器都已经筛过了，
           本地只再收紧「年 / 月 / 日」这种纯日期的（照片自带拍摄时间，判不伤人）。
           但区县服务器不认 —— 还得先补 metadata 才判得动。 */
        if (needsMeta(sel, true)) await enrichPhotosMeta(list, list.length)
        return list.filter(p => matchFilters(p, sel, true))
      }
      if (kind === 'group') {
        return (await faceApi.getGroupAlbumPhotos(key.split(','), 1, 300)) || []
      }
      if (kind === 'place' && COLL.level !== 'city' && COLL.level !== 'province') {
        // 区县 / 景区没有 cities 参数，用位置接口按名字 + 层级取。
        // 日期条件先转成区间交给服务器（否则只能看到最近 300 张），
        // 剩下的类型条件在本地过一遍 —— 勾了什么就只剩什么。
        const [d1, d2] = yearRange(COLLF.filters)
        const out: Photo[] = []
        for (let skip = 0; skip < COLL.cap; skip += 100) {
          const page = (await locationService.getLocationPhotos(
            key, COLL.level, skip, 100, d1, d2, COLL.sceneId || undefined,
            COLL.placeKey || undefined)) || []
          out.push(...page)
          if (page.length < 100) break
        }
        if (needsMeta(COLLF.filters)) await enrichPhotosMeta(out, out.length)
        return out.filter(p => matchFilters(p, COLLF.filters))
      }
      /* 整个照片库 + 勾了区县：/api/photos 没有 districts 参数，
         改问地点接口（按区县名 + 日期区间），再本地过一遍其余条件。 */
      if ((kind === 'all' || kind === 'place') && COLLF.filters.districts.length) {
        const [d1, d2] = yearRange(COLLF.filters)
        const res = await photosOfDistricts(COLLF.filters.districts, d1, d2, COLL.cap)
        COLL.hasMore = res.more
        if (needsMeta(COLLF.filters)) await enrichPhotosMeta(res.list, res.list.length)
        return res.list.filter(p => matchFilters(p, COLLF.filters))
      }
      const params = pushFilters(
        { ...scopeParams(kind, key), ...sortParams(COLLF.sort, COLLF.dir) },
        COLLF.filters,
      )
      const list = (await albumService.getAllPhotos(0, Math.min(COLL.cap, 600), params as any)) || []
      /* 走的是 /api/photos：城市 / 品牌 / 型号 / 类别 / 人物服务器都已经筛过，
         本地只再收紧日期那几级 —— 「小吃 + 淮安市」0 张就是这么被二次过滤清空的。
         区县服务器不认，还是得先补 metadata 才判得动。 */
      if (needsMeta(COLLF.filters, true)) await enrichPhotosMeta(list, list.length)
      return list.filter(p => matchFilters(p, COLLF.filters, true))
    } catch {
      return []
    }
  }

  /** 区县名 → place_key。有它服务器才能把「市南区」和别的城市的同名区分开；
   *  人物范围能从 person-places 直接拿到，别的范围拿不到就返回空（按名字匹配）。 */
  async function districtKeyOf(name: string, personId?: string): Promise<string> {
    if (!name) return ''
    if (personId) {
      const list = await personPlaces(personId, 'district')
      const hit = list.find((p: any) => cleanPlace(p.name) === cleanPlace(name))
      if (hit?.place_key) return String(hit.place_key)
    }
    return ''
  }

  /** 勾了区县就去问地点接口取照片（列表接口不认 districts）。
   *  单选、多选共用一条路：多选就逐个区县取回来合并。总张数按 cap 均分，
   *  免得第一个区县几千张把后面的区县挤掉。
   *  返回 more=true 表示「还有没取完的」—— 界面据此给出「再看」，
   *  不假装这就是全部。 */
  async function photosOfDistricts(names: string[], d1?: string, d2?: string, cap = 1200): Promise<{ list: Photo[]; more: boolean }> {
    const out: Photo[] = []
    const list = names.filter(Boolean).slice(0, 8)
    const per = Math.max(200, Math.floor(cap / Math.max(1, list.length)))
    let more = false
    for (const name of list) {
      let got = 0
      for (let skip = 0; skip < per; skip += 100) {
        const want = Math.min(100, per - got)
        const page = (await locationService.getLocationPhotos(name, 'district', skip, want, d1, d2)) || []
        out.push(...page)
        got += page.length
        if (page.length < want) break
        if (got >= per) more = true
      }
    }
    return { list: out, more }
  }

  /** 「再看」：把上限翻一倍重新取一次。
   *  为什么不按 skip 续取：各分支的取数方式不一样（人物 / 地点 / 标签 / 相册），
   *  逐一实现分页容易和筛选条件打架；翻倍重取最笨但一定对，而且点一次才发生一次。 */
  async function loadMoreColl() {
    if (COLL.loadingMore || !COLL.hasMore) return
    COLL.loadingMore = true
    const btn = curScreen()?.querySelector<HTMLElement>('[data-act="collmore"]')
    if (btn) btn.textContent = '正在加载…'
    COLL.cap += 600
    try {
      const list = await loadCollection(COLL.kind, COLL.key)
      COLL.photos = list
      COLL.hasMore = list.length >= COLL.cap
      const g = document.getElementById('tv-ad-grid')
      if (g) {
        g.innerHTML = collGrid(list) + collMoreRow()
        refreshDayPlaces('tv-ad-grid', list, 'day')
      }
      void enrichCollMeta()
    } catch { say('这一批没加载出来，再试一次', 2400, true) }
    COLL.loadingMore = false
    ensure()
    const nb = curScreen()?.querySelector<HTMLElement>('[data-act="collmore"]')
    if (nb) locate(nb)
  }

  /** 打开一个集合。参数用对象传：这个函数有十来种来源（相册 / 分类 / 人物 / 地点 /
   *  合影 / 年份 / 月份 / 日期 / 人物+地点），一堆位置参数读起来全是 `undefined` 占位符。 */
  interface CollOpen {
    kind: string
    key: string
    title: string
    /** 地点层级（place / pp 用） */
    level?: PlaceLevel
    /** 景区 id（景区层级用） */
    sceneId?: string
    /** 人物足迹下钻：地点名 */
    ppPlace?: string
    /** 精确行政区标识，服务器据此把同名区县分开 */
    placeKey?: string
  }

  async function openCollection(o: CollOpen) {
    const { kind, key, title } = o
    COLL.kind = kind
    COLL.key = key
    COLL.title = title
    COLL.story = ''
    COLL.sub = ''
    COLL.place = ''
    COLL.people = ''
    COLL.dateText = ''
    COLL.level = o.level || 'city'
    COLL.sceneId = o.sceneId || ''
    COLL.ppPlace = o.ppPlace || ''
    COLL.placeKey = o.placeKey || ''
    COLL.allowFilter = kind !== 'group' && kind !== 'memory'
    COLL.photos = []
    COLL.metaDone = false
    COLL.total = 0
    COLL.metaTxt = ''
    COLL.cap = 600
    COLL.hasMore = false
    COLL.loadingMore = false
    clearFilters(COLLF.filters)
    COLLF.sort = 'photo_time'
    COLLF.dir = 'desc'
    renderCollection('加载中…')
    go('albumdetail')
    const list = await loadCollection(kind, key)
    COLL.photos = list
    COLL.hasMore = list.length >= COLL.cap
    renderCollection()
    void enrichCollMeta()
    if (curName() === 'albumdetail') {
      focusEl = S.albumdetail?.querySelector<HTMLElement>('.frow .f') || null
      ensure()
    }
  }

  /** 打开一段 AI 记忆：标题 + 元信息 + AI 写的 story + 照片墙。
   *  TV 端不生成、不编辑、不确认，只把手机端 / 网页端跑出来的成果原样呈现。 */
  async function openMemory(id: string) {
    if (!id) return
    const hit = DATA.memories.find(m => m.id === id) || MEM.items.find(m => m.id === id)
    COLL.kind = 'memory'
    COLL.key = id
    COLL.title = hit ? memoryTitle(hit.title, hit.start_time) : 'AI 记忆'
    COLL.story = hit?.story || ''
    COLL.sub = hit ? `${hit.photo_count} 张` : ''
    COLL.place = ''
    COLL.people = ''
    COLL.dateText = ''
    COLL.photos = []
    COLL.allowFilter = false
    if (hit) fillMemoryMeta(hit)
    renderCollection('正在打开这段记忆…')
    go('albumdetail')
    try {
      const d = await memoryApi.detail(id)
      if (d?.title) COLL.title = memoryTitle(d.title, d.start_time)
      if (d?.story) COLL.story = d.story
      COLL.photos = ((d as any)?.photos || []) as Photo[]
      COLL.sub = d ? `${d.photo_count} 张` : COLL.sub
      if (d) fillMemoryMeta(d)
    } catch {
      say('记忆加载失败，检查服务器连接', 2600, true)
    }
    renderCollection()
    if (curName() === 'albumdetail') { ensure() }
  }

  function fillMemoryMeta(m: MemoryItem) {
    COLL.place = (m.places || []).map((p: any) => p.name).filter(Boolean).slice(0, 3).join(' · ')
    COLL.people = (m.people || []).map((p: any) => p.name).filter((n: string) => n && n !== '未命名').slice(0, 4).join('、')
    COLL.dateText = memoryDate(m.start_time, m.end_time)
  }

  function memoryDate(start: string | null, end: string | null) {
    const a = start ? new Date(start) : null
    if (!a || Number.isNaN(a.getTime())) return '时间待确认'
    const b = end ? new Date(end) : a
    const one = (d: Date, withYear = true) =>
      `${withYear ? d.getFullYear() + '年' : ''}${d.getMonth() + 1}月${d.getDate()}日`
    if (a.toDateString() === b.toDateString()) return one(a)
    return `${one(a)} – ${one(b, a.getFullYear() !== b.getFullYear())}`
  }

  /** 系统标题是「2026 年 08 月 02 日 · 呼和浩特市」，日期在 meta 行已经写了一遍，
   *  这里去掉前缀只留地点，和网页版 MemoryCard 一致。 */
  function memoryTitle(title: string, start: string | null) {
    const t = String(title || '').trim()
    const m = t.match(/^([^·•]{4,26})[·•]\s*(.+)$/)
    if (!m) return t
    if (!/年/.test(m[1]) || !/月/.test(m[1]) || !/日/.test(m[1])) return t
    if (start) {
      const d = new Date(start)
      if (!Number.isNaN(d.getTime()) && !m[1].includes(String(d.getFullYear()))) return t
    }
    return m[2].trim() || t
  }

  /** 头像用真实人脸裁切：face_rect 是相对坐标 [x1,y1,x2,y2]，
   *  把脸放大到容器 62.5%（与网页版 PersonAvatar 一致）。 */
  function faceStyle(rect?: number[] | null) {
    if (!rect || rect.length !== 4) return ''
    const [x1, y1, x2, y2] = rect
    if (!(x2 > x1 && y2 > y1)) return ''
    // 脸在图里太小时放大倍数会到 5 倍以上，缩略图直接被拉成马赛克，
    // 这种情况宁可退回「普通填充」，让人看清是哪张照片。
    if (x2 - x1 < 0.07) return ''
    const scale = 1.6
    const w = 100 / ((x2 - x1) * scale)
    const hh = 100 / ((y2 - y1) * scale)
    const cx = ((x1 + x2) / 2 * 100).toFixed(2)
    const cy = ((y1 + y2) / 2 * 100).toFixed(2)
    const size = w < hh ? `width:${w.toFixed(2)}%;height:auto` : `width:auto;height:${hh.toFixed(2)}%`
    return `left:50%;top:50%;transform:translate(-${cx}%,-${cy}%);${size}`
  }

  function pchip(id: string, name: string, count: number, photoId?: string | null, rect?: number[] | null) {
    const on = hasIn('people', id)
    const src = photoId ? thumb(photoId, 'small') : ''
    const st = faceStyle(rect)
    return `<button class="pchip f${on ? ' on' : ''}" data-act="pick" data-group="people" data-val="${esc(id)}"` +
      ` data-label="${esc(name)}">` +
      `<span class="pav">${src ? `<img src="${esc(src)}" alt="" style="${st}">` : '<span class="pno"></span>'}</span>` +
      `<span class="pn">${esc(name)}</span><span class="pc2">${count}</span>` +
      (on ? '<span class="ck">✓</span>' : '') + '</button>'
  }

  /** 集合页右上角那行小字：时间跨度 + 地点。
   *  网页版的集合页就是这么写的（"2016 — 2026 · 安庆市 等 5 地"），
   *  光一个「22 张」等于什么都没说。 */
  function collMeta(): string {
    const list = COLL.photos
    if (!list.length) return ''
    const ts = list.map(p => photoTime(p)).filter(Boolean).sort((a, b) => a - b)
    let span = ''
    if (ts.length) {
      const y1 = new Date(ts[0]).getFullYear()
      const y2 = new Date(ts[ts.length - 1]).getFullYear()
      if (y1 > 1900) span = y1 === y2 ? `${y1}` : `${y1} — ${y2}`
    }
    const set = new Set<string>()
    list.forEach(p => {
      const v = placeOfPhoto(p)
      if (v) set.add(v)
    })
    const names = Array.from(set)
    // 地点名本身已经带「市 · 区县」，再用「·」连多个地方就分不清层级了，这里只写第一个 + 计数
    const place = names.length === 1 ? names[0] : names.length > 1 ? `${names[0]} 等 ${names.length} 地` : ''
    return [span, place].filter(Boolean).join(' · ')
  }

  /** 集合页也补一次 metadata：照片列表接口不带地点，只能另查。
   *  同时把「日期条右侧的地名」填上（和「所有照片」一个口径），所以这里要补全部已加载的照片，
   *  不是随便给 120 张了事 —— 少补一张，那一天的日期条上就少一个地点。 */
  async function enrichCollMeta() {
    if (COLL.metaDone || !COLL.photos.length) return
    COLL.metaDone = true
    try {
      await enrichPhotosMeta(COLL.photos, COLL.photos.length)
      refreshDayPlaces('tv-ad-grid', COLL.photos, 'day')
      const own = collMeta()
      const psub = curScreen()?.querySelector<HTMLElement>('.psub')
      // 人物 / 地点集合：总数 / 年份跨度 / 城市个数一律用服务器聚合，别用「前 300 张」拼出来
      const st = await scopeStats(COLL.kind, COLL.key)
      const places = (COLL.kind === 'person' || COLL.kind === 'pp')
        ? await personPlaces(COLL.key, 'city') : []
      /* 人物+地点：真实总量是「这个人在这个区县的张数」，不是这个人的总张数 ——
         副标题写错会让人以为没筛住（和「青岛 294 张却全是别处照片」是同一类误解）。 */
      let scopeTotal = st?.total || 0
      let scopeYears: number[] = st?.rows?.length
        ? Array.from(new Set(st.rows.map(r => r.y))).sort((a, b) => b - a) : []
      let scopeCities = places.map((p: any) => cleanPlace(p.name)).filter(Boolean)
      if (COLL.kind === 'pp' && COLL.ppPlace) {
        const hit = (await personPlaces(COLL.key, COLL.level))
          .find((p: any) => cleanPlace(p.name) === cleanPlace(COLL.ppPlace))
        if (hit) {
          scopeTotal = Number(hit.photo_count) || scopeTotal
          // 跨度 / 城市也用这个区县自己的，别把「这个人 30 年 17 城」抄到「迎江区」头上
          const y1 = Number(String(hit.first_date || '').slice(0, 4))
          const y2 = Number(String(hit.last_date || '').slice(0, 4))
          if (y1 > 1900 && y2 > 1900) scopeYears = [y2, y1]
          const parents = String(hit.parent_label || '').split('·').map((x: string) => x.trim()).filter(Boolean)
          if (parents.length) scopeCities = [parents[parents.length - 1]]
        }
      }
      const facts = { total: scopeTotal, years: scopeYears, cities: scopeCities }
      if (facts.total || facts.years.length) {
        if (facts.total) COLL.total = Number(facts.total)
        if (psub) {
          const total = Math.max(COLL.total || 0, COLL.photos.length)
          const cntTxt = total > COLL.photos.length
            ? `${total.toLocaleString()} 张 · 已显示 ${COLL.photos.length}`
            : `${total.toLocaleString()} 张`
          const seg = factsMeta(facts) || own
          if (factsMeta(facts)) COLL.metaTxt = factsMeta(facts)
          const selTxt = activeOf(COLLF.filters) ? ` · 已选 ${activeOf(COLLF.filters)} 个条件` : ''
          psub.textContent = [cntTxt + selTxt, seg].filter(Boolean).join(' · ')
        }
        return
      }
      if (psub && own) {
        // 副标题里可能已经有「2026」这类片段（dateText），整句拼上去会变成「2026 · 2026 · 安庆市」，
        // 所以按片段去重，只补真正缺的那一段。
        const base = psub.textContent || ''
        const extra = own.split(' · ').filter(x => x && !base.includes(x)).join(' · ')
        if (extra) psub.textContent = `${base} · ${extra}`
      }
    } catch { /* 补不上不影响 */ }
  }

  function renderCollection(placeholder?: string) {
    const host = S.albumdetail
    if (!host) return
    const isMem = COLL.kind === 'memory'
    const n = activeOf(COLLF.filters)
    const metaBits = [COLL.dateText, COLL.place, COLL.people].filter(Boolean)
    // 「22 张」这种副标题等于没说。把拍摄时间跨度和地点补在标题下面（网页版也是这么写的）
    const own = metaBits.length ? '' : (COLL.metaTxt || collMeta())
    const total = Math.max(COLL.total || 0, COLL.photos.length)
    const cntTxt = total > COLL.photos.length
      ? `${total.toLocaleString()} 张 · 已显示 ${COLL.photos.length}`
      : `${COLL.photos.length} 张`
    const subTxt = `${cntTxt}` +
      `${isMem ? ' · AI 记忆' : ''}${n ? ` · 已选 ${n} 个条件` : ''}${own ? ` · ${own}` : ''}`
    let h = topbar(COLL.title, subTxt, metaBits.join(' · '))

    if (isMem) {
      const tags = [COLL.dateText, COLL.place, COLL.people ? '人物 ' + COLL.people : ''].filter(Boolean)
      if (tags.length) {
        h += '<div class="mmrow">' + tags.map(t => `<span class="mmtag">${esc(t)}</span>`).join('') + '</div>'
      }
      if (COLL.story) h += `<div class="mstory full">${esc(COLL.story)}</div>`
    } else if (COLL.allowFilter) {
      h += '<div class="frow phtools" data-row="工具">'
      h += `<button class="btn2 f${n ? ' hot' : ''}${FILT.open && FILT.mode === 'filter' ? ' on' : ''}" data-act="filter" data-label="筛选条件">` +
        '<svg class="fic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3.6 5.4h16.8l-6.5 7.5v6.2l-3.8 2.1v-8.3z"/></svg>' +
        '筛选' + (n ? `<em>${n}</em>` : '') + '</button>'
      h += `<button class="btn2 f${FILT.open && FILT.mode === 'sort' ? ' on' : ''}" data-act="sort" data-label="排序方式">` +
        `排序 · ${esc(sortLabel(COLLF.sort, COLLF.dir))}</button>`
      if (n && !FILT.open) h += `<span class="fnote inline">这个范围本身 ${total.toLocaleString()} 张</span>`
      h += '</div>'
      h += ipPanel()
    }

    if (placeholder) {
      h += `<div class="tv-nodata">${esc(placeholder)}</div>`
    } else if (!COLL.photos.length) {
      h += '<div class="tv-nodata">这里还没有照片</div>'
    } else {
      h += '<div id="tv-ad-grid">' + collGrid(COLL.photos) + collMoreRow() + '</div>'
    }
    host.innerHTML = h
    refreshDayPlaces('tv-ad-grid', COLL.photos, 'day')
  }

  /** 集合页尾部的「再看 N 张」：一个区县上千张照片，不能只给前 600 张就没了。 */
  function collMoreRow(): string {
    if (!COLL.hasMore) return ''
    return '<div class="frow gridmore">' +
      `<button class="btn2 f" data-act="collmore" data-label="加载更多">再看 ${COLL.cap} 张 <i>›</i></button>` +
      `<span>已显示 ${COLL.photos.length} 张${COLL.total > COLL.photos.length ? ` · 共 ${COLL.total.toLocaleString()} 张` : ''}</span></div>`
  }

  /** 集合页的照片墙：和「所有照片」完全一个口径 —— 先按日期分组，再在日期条上写
   *  「2025年8月20日 周三 · 8 张 · 福建省 · 泉州市 · 鲤城区」。
   *  原来这里是一整片密铺的格子：一趟旅行几天的照片糊成一片，看不出哪天拍的、在哪儿拍的。 */
  function collGrid(list: Photo[]): string {
    if (!list.length) return ''
    const per = gridPer()
    const cls = gridCls()
    let h = ''
    let acc = 0
    groupsOf(list, 'day').forEach(g => {
      h += `<div class="daybar" data-day="${esc(g.title)}"><b>${esc(g.title)}</b>` +
        `<em>${g.items.length} 张</em><span class="dplace"></span></div>`
      for (let k = 0; k < g.items.length; k += per) {
        h += '<div class="frow gridrow">'
        const end = Math.min(k + per, g.items.length)
        for (let j = k; j < end; j++) h += photoBtn(g.items[j], acc + j, cls, `照片 ${acc + j + 1}`)
        h += '</div>'
      }
      acc += g.items.length
    })
    return h
  }

  /* ================= AI 记忆 ================= */
  const MEM = {
    status: 'confirmed' as 'confirmed' | 'candidate',
    items: [] as MemoryItem[],
    loading: false,
  }

  async function loadMemories() {
    MEM.loading = true
    try {
      // 服务端 /api/memories 的 limit 上限是 50（Query(le=50)），传 60 会 422，
      // 表现就是「页签有数量、列表空白」。
      const res = await memoryApi.list(MEM.status, 0, 50)
      MEM.items = ((res as any)?.items || []) as MemoryItem[]
      const total = Number((res as any)?.total ?? MEM.items.length) || MEM.items.length
      DATA.memCounts[MEM.status] = total
    } catch {
      MEM.items = []
      say('记忆加载失败，检查服务器连接', 2600, true)
    }
    MEM.loading = false
  }

  async function enterMemories() {
    MEM.loading = true
    MEM.items = []
    renderMemories()
    go('memories')
    await loadMemories()
    if (curName() === 'memories') renderMemories()
  }

  function renderMemories() {
    const host = S.memories
    if (!host) return
    let h = topbar('AI 记忆', MEM.status === 'confirmed'
      ? '手机端 / 网页端用 AI 生成的记忆，这里直接看'
      : 'AI 挖到但还没确认的片段（电视端只读）', '')
    h += '<div class="frow tabs" data-row="分区">'
    h += tab(`我的记忆 ${DATA.memCounts.confirmed || ''}`.trim(), MEM.status === 'confirmed', 'memtab', 'confirmed')
    h += tab(`待确认 ${DATA.memCounts.candidate || ''}`.trim(), MEM.status === 'candidate', 'memtab', 'candidate')
    h += '</div>'

    if (MEM.loading) {
      h += '<div class="tv-nodata">正在读取记忆…</div>'
    } else if (!MEM.items.length) {
      h += MEM.status === 'confirmed'
        ? '<div class="tv-nodata">还没有已确认的记忆。在手机端「记忆」里生成并确认后，这里就会出现。</div>'
        : '<div class="tv-nodata">没有待确认的记忆。手机上点「发现记忆」后，候选片段会出现在这里。</div>'
    } else {
      h += gridOf(MEM.items.map(m => memCardRich(m)), 4, 'AI 记忆')
    }
    host.innerHTML = h
  }

  /** 记忆卡：封面 + 右侧两张补充图（和网页版 MemoryCard 的三图结构一致）。
   *  卡面只写「标题 / 时间 · 地点 · 张数」三项，不写正文摘要 ——
   *  摘要长短不一，一行 4 张卡的文字区高度参差不齐，整排看着就是错位的。
   *  想看故事，按 OK 进详情，正文在那儿完整显示。 */
  function memCardRich(m: MemoryItem) {
    // thumb() 要的是照片 id，不是 URL。之前写成 thumb(thumb(id))，
    // 等于把完整 URL 又当 id 拼了一次，封面全变成裂图。
    const coverId = m.cover_photo_id || (m.preview_photo_ids || [])[0] || ''
    const coverSrc = coverId ? thumb(coverId) : ''
    const strip = (m.preview_photo_ids || []).filter(id => id && id !== coverId).slice(0, 2)
    const date = memoryDate(m.start_time, m.end_time)
    const place = (m.places || [])[0]?.name || ''
    const cand = m.status === 'candidate'
    const title = memoryTitle(m.title, m.start_time)
    return `<button class="memc f" data-act="memory" data-mem="${esc(m.id)}" data-label="${esc(title)}">` +
      '<span class="mtop">' +
      `<span class="mcover">${imgHtml(coverSrc)}${cand ? '<span class="mbadge">待确认</span>' : ''}</span>` +
      (strip.length
        ? '<span class="mstrip">' + strip.map(id => `<span class="msi">${imgHtml(thumb(id, 'small'))}</span>`).join('') + '</span>'
        : '') +
      '</span>' +
      '<span class="mbody">' +
      `<b>${esc(title)}</b>` +
      `<span class="mmeta"><i>${esc(date)}</i>${place ? `<i>${esc(place)}</i>` : ''}<i>${m.photo_count} 张</i></span>` +
      '</span></button>'
  }

  function switchMemTab(t: 'confirmed' | 'candidate') {
    if (MEM.status === t) return
    MEM.status = t
    MEM.items = []
    renderMemories()
    void (async () => {
      await loadMemories()
      if (curName() === 'memories') renderMemories()
      const btn = S.memories?.querySelector<HTMLElement>(`[data-tab="${t}"]`)
      if (btn) {
        ensure()
        for (let i = 0; i < groups.length; i++) {
          const j = groups[i].indexOf(btn)
          if (j >= 0) { gi = i; ci = j; paint(); break }
        }
      }
    })()
  }

  /* ================= 足迹 =================
     对照网页版「位置」：右上角「区县 / 城市 / 省份 / 景区」×「网格 / 时间轴 / 统计」，
     两组互相独立、可以任意搭配。3D 地球和瓦片地图遥控器拖不动，这两块不做。
       · 网格：/api/locations?level=…（每个地方一张实拍封面 + 张数）
       · 时间轴：/api/locations/timeline?level=…（按行程/日期聚合的节点）
       · 统计：/api/locations/statistics + /api/location-stats/(overview|annual-trend)
     老版本这四个层级里只有「城市」能用 —— 层级按钮走的是 data-act="fplevel"，
     但 activate() 里没有这个分支，点了只会弹一句「这个功能暂时没有」。现已补齐。 */
  type FpView = 'grid' | 'timeline' | 'stats'
  const FP = {
    level: 'city' as PlaceLevel,
    view: 'grid' as FpView,
    /** 选中的拍摄年份（可多选）。空数组 = 全部时间。
     *  以前只有一个 year，选完就收起下拉、焦点跳回按钮，用户想连着看几年得重新按好几次方向键。 */
    yearsSel: [] as number[],
    sort: 'photos' as 'photos' | 'recent' | 'name',
    places: [] as PlaceCard[],
    nodes: [] as any[],
    stat: null as any,
    ov: null as any,
    trend: [] as any[],
    years: [] as number[],
    loading: false,
    key: '',
    /** 统计页里正在看「多日记录 / 最近记录」的整页列表（空 = 正常的统计页） */
    all: '' as '' | 'rev' | 'rec',
    /** 年份下拉是否展开 */
    yearOpen: false,
    /** 每个地方「最近一次记录」的时间戳，用来排序（网页版的「最近记录」） */
    last: new Map<string, number>(),
    /** 区县 / 景区层级时，按「哪一天」记下所属城市 —— 时间轴卡片才能写出「安庆市 · 大观区」 */
    cityByDate: new Map<string, string>(),
    /* ---- 统计页专用（都是对照网页版取的数） ---- */
    /** 趋势：按年 / 按月 */
    trendMode: 'year' as 'year' | 'month',
    /** 趋势：照片数 / 记录天数 */
    trendField: 'photos' as 'photos' | 'days',
    /** 12 个月的汇总（/api/location-stats/monthly-radar） */
    monthly: [] as any[],
    /** 逐日拍摄次数（/api/location-stats/heatmap），趋势的「记录天数」和拍摄日历都用它 */
    heat: [] as { date: string; count: number }[],
    heatYear: 0,
    heatMonth: 0,
    heatMonthYear: 0,
    /** 拍摄日历的年份/月份步进器：按 OK 展开的「全部年份/月份」浮层（空 = 收起） */
    calPick: '' as '' | 'heatyear' | 'heatmonth',
    /** 日历背景：每月一张当月照片虚化。key = `年-月`，value = 缩略图地址。
     *  只补一次（成功才记），翻回去不会重新请求，也不打断遥控器焦点。 */
    calBg: new Map<string, string>(),
    calBgPending: new Set<string>(),
    /** 人物足迹（/api/location-stats/top-person-places） */
    people: [] as any[],
    /** 多日记录（/api/location-stats/places 的 revisits） */
    revisits: [] as any[],
  }

  /** NO.01 那张大图要用中号缩略图。原先直接拿 small 缩略图铺 700px 宽，
   *  放大了就是一片糊 —— 用户一眼就看出来了。 */
  function bigThumb(url: string): string {
    if (!url) return ''
    return url.replace(/(\?|&)v=privacy(?!&size)/, '$1v=privacy&size=medium')
  }

  /** 选中的年份 → 一段一段的时间区间。
   *  服务器只认一个起止时间，表达不了「2025 或 2026」这种不连续区间，
   *  所以多选年份就按每年一段分别查，最后再合并（见 loadFp）。
   *  没选年份 = 全部时间 = 一段空的区间。 */
  function fpRanges(): [string, string][] {
    const ys = FP.yearsSel.slice().sort((a, b) => a - b)
    if (!ys.length) return [['', '']]
    return ys.map(y => [`${y}-01-01`, `${y}-12-31`] as [string, string])
  }

  /** 把所有选中的年份包成一段整体区间（统计页那类「一段时间内」的接口用）。 */
  function fpSpan(): [string, string] {
    const ys = FP.yearsSel.slice().sort((a, b) => a - b)
    if (!ys.length) return ['', '']
    return [`${ys[0]}-01-01`, `${ys[ys.length - 1]}-12-31`]
  }

  /** 多选年份时用：选中的年份里最新的那个（月份下钻、统计柱状图按它跳）。 */
  function fpPrimaryYear(): number | null {
    if (!FP.yearsSel.length) return null
    return Math.max.apply(null, FP.yearsSel)
  }

  /** 地点 → 最后一次拍摄时间（毫秒）。网格的「最近记录」排序、统计页的「最近记录」卡都用它。 */
  function buildLastMap(nodes: any[]): Map<string, number> {
    const last = new Map<string, number>()
    nodes.forEach(n => {
      const t = new Date(n.startDate || n.startTime || '').getTime()
      if (!t) return
      const k = String(n.locationName || '')
      if (!k) return
      if (!last.has(k) || (last.get(k) as number) < t) last.set(k, t)
    })
    return last
  }

  /** 多选年份时把几段结果并成一份：
   *  · 地点表：同一个地方的照片数相加，封面取先查到的
   *  · 时间轴节点：直接接起来（不同年份的日期不会撞） */
  function mergePlaceLists(parts: any[][]): any[] {
    const byName = new Map<string, any>()
    parts.forEach(list => (list || []).forEach(p => {
      const name = String(p?.name || '')
      if (!name) return
      const cur = byName.get(name)
      const c = Number(p?.count ?? 0) || 0
      if (!cur) { byName.set(name, { ...p, count: c }); return }
      cur.count = (Number(cur.count ?? 0) || 0) + c
    }))
    return Array.from(byName.values())
  }
  function mergeNodeLists(parts: any[][]): any[] {
    const out: any[] = []
    const seen = new Set<string>()
    parts.forEach(list => (list || []).forEach((n: any) => {
      const k = `${n?.startDate || n?.startTime || ''}|${n?.locationName || ''}`
      if (seen.has(k)) return
      seen.add(k)
      out.push(n)
    }))
    return out
  }

  async function loadFp(force = false) {
    const key = `${FP.level}|${FP.view}|${FP.yearsSel.join(',') || 'all'}`
    if (!force && FP.key === key) return
    FP.loading = true
    /* 多选年份 → 每年查一次再合并；单选 / 全年就是原来那一段，行为完全不变。 */
    const rs = fpRanges()
    const multi = rs.length > 1
    const [sp, ep] = fpSpan()
    const s = sp || undefined
    const e = ep || undefined
    try {
      // 地点列表（带封面）三个视图都要：网格自己用，统计页的「留下最多照片的地方」也拿它做封面
      const places = multi
        ? Promise.all(rs.map(r => locationService.getLocations(FP.level, 0, 500, r[0] || undefined, r[1] || undefined)))
          .then(parts => mergePlaceLists(parts))
        : locationService.getLocations(FP.level, 0, 500, s, e)
      // 时间轴节点顺手也取（一次请求，几十 KB），用来算「最近记录」的排序键
      const nodesP = multi
        ? Promise.all(rs.map(r => locationService.getTimelineNodes(0, 200, r[0] || undefined, r[1] || undefined, FP.level)))
          .then(parts => ({ nodes: mergeNodeLists(parts.map(p => ((p as any)?.nodes || []) as any[])) }))
        : locationService.getTimelineNodes(0, 200, s, e, FP.level)
      if (FP.view === 'grid') {
        const [list, nodes] = await Promise.all([places, nodesP])
        FP.places = ((list || []) as any[]).map((p: any) => ({
          name: String(p.name || ''),
          level: FP.level,
          count: Number(p.count ?? 0) || 0,
          cover: coverOf(p.cover),
          sceneId: p.id || '',
        })).filter(p => cleanPlace(p.name))
        const arr = ((nodes as any)?.nodes || []) as any[]
        FP.last = buildLastMap(arr)
      } else if (FP.view === 'timeline') {
        // 区县 / 景区层级的时间轴节点只有「大观区」这种名字，没有上级城市。
        // 顺手多取一次城市级节点：同一天只出现在一个城市时，就拿它当父级，
        // 卡片写成「安庆市 · 大观区」，和播放器、集合页的口径一致。
        const needCity = FP.level === 'district'
        const tl = (skip: number, lim: number, lv: string) => multi
          ? Promise.all(rs.map(r => locationService.getTimelineNodes(skip, lim, r[0] || undefined, r[1] || undefined, lv)))
            .then(parts => ({ nodes: mergeNodeLists(parts.map(p => ((p as any)?.nodes || []) as any[])) }))
          : locationService.getTimelineNodes(skip, lim, s, e, lv)
        const [res, cityRes] = await Promise.all([
          tl(0, 120, FP.level),
          needCity ? tl(0, 200, 'city') : Promise.resolve(null),
        ])
        FP.nodes = (((res as any)?.nodes || []) as any[])
        buildCityMap((((cityRes as any)?.nodes) || []) as any[])
        void places
      } else {
        // 区县层级在统计页也要「市 · 区县」（最近记录 / 多日记录都用到）
        const needCity = FP.level === 'district'
        const [list, st, ov, tr, nodes, mon, heat, ppl, pls, cnodes] = await Promise.allSettled([
          places,
          locationService.getStatistics(),
          locationService.getOverview(s || undefined, e || undefined),
          locationService.getAnnualTrend(),
          nodesP,
          locationService.getMonthlyRadar(s || undefined, e || undefined),
          locationService.getHeatmapRange(s || undefined, e || undefined),
          /* 人物足迹跟着上面的层级走：选「城市」就按城市统计，选「区县」就按区县。
             每种层级都带 place_key（景区带 scene_id），下钻才能精确到那一个地方 ——
             这正是「青岛市 294 张里混着别处照片」的教训。 */
          locationService.getTopPersonPlaces(FP.level, s || undefined, e || undefined),
          locationService.getPlaces(FP.level, s || undefined, e || undefined, undefined, 50),
          needCity ? locationService.getTimelineNodes(0, 200, s || undefined, e || undefined, 'city') : Promise.resolve(null),
        ])
        /* 统计页那几个「一段时间内」的接口只认一段区间：
           多选年份时按最早到最晚算（概览 / 月度雷达 / 热力图），
           地点表和时间轴则是按每年分别查再合并的（见上面）。 */
        if (list.status === 'fulfilled') {
          FP.places = ((list.value || []) as any[]).map((p: any) => ({
            name: String(p.name || ''),
            level: FP.level,
            count: Number(p.count ?? 0) || 0,
            cover: coverOf(p.cover),
            sceneId: p.id || '',
          })).filter(p => cleanPlace(p.name))
        }
        FP.stat = st.status === 'fulfilled' ? st.value : null
        FP.ov = ov.status === 'fulfilled' ? (ov.value as any) : null
        FP.trend = tr.status === 'fulfilled' ? (tr.value as any[]) : []
        FP.nodes = nodes.status === 'fulfilled' ? (((nodes.value as any)?.nodes || []) as any[]) : []
        buildCityMap(cnodes.status === 'fulfilled' ? ((((cnodes.value as any)?.nodes) || []) as any[]) : [])
        FP.monthly = mon.status === 'fulfilled' ? ((mon.value as any[]) || []) : []
        const hm: any = heat.status === 'fulfilled' ? heat.value : null
        FP.heat = Array.isArray(hm?.data) ? hm.data.map((d: any) => ({ date: String(d.date || ''), count: Number(d.count) || 0 })) : []
        const pp: any = ppl.status === 'fulfilled' ? ppl.value : null
        FP.people = Array.isArray(pp) ? pp : Array.isArray(pp?.data) ? pp.data : []
        const pv: any = pls.status === 'fulfilled' ? pls.value : null
        FP.revisits = Array.isArray(pv?.revisits) ? pv.revisits : []
        // top_places 带着每个地点的首末日期与记录天数：并进 FP.places，排行行才写得出
        // 「2017.02.04 — 2026.11.19 · 223 个记录日」，和网页版一致。
        const tops = Array.isArray(pv?.top_places) ? pv.top_places : []
        if (tops.length) {
          const byName = new Map<string, any>(tops.map((t: any) => [String(t.name || ''), t]))
          FP.places.forEach(p => {
            const t = byName.get(p.name)
            if (!t) return
            p.first = t.first_date
            p.last = t.last_date
            p.days = t.visit_count
          })
        }
        /* 「最近记录」要按最后一次拍摄排序：时间轴节点覆盖最近的行程，
           top_places 补上更早的那些地点，两边取更晚的日期。 */
        FP.last = buildLastMap(FP.nodes)
        FP.places.forEach(p => {
          const t = p.last ? new Date(p.last).getTime() : 0
          if (t && t > (FP.last.get(p.name) || 0)) FP.last.set(p.name, t)
        })
      }
      FP.key = key
    } catch {
      say('足迹加载失败，检查服务器连接', 2600, true)
    }
    FP.loading = false
  }

  async function enterFootprint() {
    FP.all = ''
    FP.yearOpen = false
    if (!FP.years.length) {
      try {
        const ys = await locationService.getYears()
        /* 年份一个都不能少：以前那排快捷 chips 只放得下 6~8 个，
           更早的年份根本选不到（用户实测「时间选项不全」）。
           现在收进下拉列表里，接口给多少年就是多少年。 */
        FP.years = ((ys || []) as number[])
          .filter(y => y > 1900)
          .sort((a, b) => b - a)
      } catch { FP.years = [] }
    }
    FP.loading = true
    renderFootprint()
    go('footprint')
    await loadFp(true)
    if (curName() === 'footprint') { renderFootprint(); ensure() }
  }

  const LEVELS: [PlaceLevel, string][] = [['district', '区县'], ['city', '城市'], ['province', '省份'], ['scene', '景区']]
  const VIEWS: [FpView, string][] = [['grid', '网格'], ['timeline', '时间轴'], ['stats', '统计']]

  /** 换层级/视图/年份/排序后统一走这里：先亮 loading，再查，再重画，最后把焦点放回刚点的那个按钮 */
  function reloadFp(sel: string, apply: () => void) {
    apply()
    FP.key = ''
    FP.loading = true
    renderFootprint()
    ensure()
    void (async () => {
      await loadFp(true)
      if (curName() !== 'footprint') return
      renderFootprint()
      ensure()
      if (sel) {
        const el = S.footprint?.querySelector<HTMLElement>(sel)
        if (el) locate(el)
      }
    })()
  }

  /* 足迹三个视图的版式（这一版是对照网页版重做的）
       · 网格：超大数字 + 覆盖卡 + NO.01 头条大卡 + 封面网格（网页版「城市 · 网格视图」）
       · 时间轴：时间手卷，左侧「第 N 章 / 大号章号」竖栏 + 右侧两列封面卡（网页版「时间轴」）
       · 统计：概览四格 + 省份覆盖 + 逐年柱状图 + 地方排行（网页版「足迹统计」） */
  const LEVEL_UNIT: Record<string, string> = {
    district: '个区县', city: '座城市', province: '个省份', scene: '个景区',
  }

  function fpTotals() {
    const ov = (FP.ov || {}) as any
    const stat = (FP.stat || {}) as any
    /* 数字自相矛盾是这里的老毛病：overview 的 city_count 会把「有城市、但拍摄时间缺失」的
       照片也算进去（33 张无时间的照片就能多出一座城市），而网格里能列出来的地点必须有封面，
       于是同一屏出现「37 座城市」和「累计 38 座城市」两个数。以看得见的为准 ——
       当前层级的地点数一律用已加载的 places 长度，别的层级继续用接口统计。 */
    const n = FP.places.length
    const at = (api: number, mine: boolean) => (mine && n ? n : api)
    return {
      provinces: at(Number(ov.province_count ?? stat.province_count ?? DATA.stats?.provinces ?? 0), FP.level === 'province'),
      cities: at(Number(ov.city_count ?? stat.city_count ?? DATA.stats?.cities ?? 0), FP.level === 'city'),
      districts: at(Number(stat.district_count ?? DATA.stats?.districts ?? 0), FP.level === 'district'),
      scenes: at(Number(ov.scene_count ?? 0), FP.level === 'scene'),
    }
  }

  function renderFootprint() {
    const host = S.footprint
    if (!host) return
    /* 「查看全部」是统计页里的一层整页列表：不换屏、不动栈，
       只把这一屏的内容换成全部地点，返回键回到统计页原处。 */
    if (FP.all) {
      host.innerHTML = fpAllView(FP.all)
      return
    }
    const t = fpTotals()
    const sub = `${t.provinces} 个省份 · ${t.cities} 个城市` +
      (t.districts ? ` · ${t.districts} 个区县` : '') +
      (t.scenes ? ` · ${t.scenes} 个景区` : '')

    // 右上角不再重复「多少省份 / 多少城市」—— 网格视图的大数字和统计视图的概览都已经说明过了
    let h = topbar('足迹', sub, '')

    // ① 层级：区县 / 城市 / 省份 / 景区
    h += '<div class="frow tabs fplevels" data-row="层级">'
    LEVELS.forEach(l => { h += tab(l[1], FP.level === l[0], 'fplevel', l[0]) })
    h += '</div>'

    /* ② 一条工具带：视图 / 年份 / 排序（只在网格视图有意义）并成一行。
       年份不再是「一排快捷 chips」—— 那一排只能塞下 8 个，2011 年的照片永远选不到。
       改成一颗按钮 + 按 OK 展开的年份列表（上下选、OK 勾选，和网页版的下拉一个用法）。
       注意：子容器不要再套 .frow —— 嵌套的 .frow 会让同一颗 chip 同时落进父组和子组，
       方向键的「▼」会一直卡在同一颗 chip 上（见 collect()）。 */
    h += '<div class="frow fptools" data-row="工具">'
    h += '<div class="chips fptabs" data-row="视图">'
    VIEWS.forEach(v => { h += chip(v[1], FP.view === v[0], 'fpview', v[0]) })
    h += '</div>'
    h += '<span class="fpgap"></span>'
    /* 年份按钮连同它的下拉一起包在一个 relative 的壳里：
       下拉用绝对定位浮在上层，不会把下面的照片界面顶走（用户要求「下层不要动」）。 */
    h += '<div class="fpyearwrap">'
    h += `<button class="chip f yrbtn${FP.yearOpen ? ' on' : ''}" data-act="fpyearpop" data-label="拍摄年份">` +
      `${fpYearLabel()}<i class="yrc">▾</i></button>`
    if (FP.yearOpen) h += fpYearPanel()
    h += '</div>'
    if (FP.view === 'grid') {
      h += '<span class="fpgap"></span>'
      h += '<div class="chips fptabs" data-row="排序">'
      h += '<span class="vslab">排序</span>'
      ;([['photos', '影像最多'], ['recent', '最近记录'], ['name', '按名称']] as const).forEach(v => {
        h += chip(v[1], FP.sort === v[0], 'fpsort', v[0])
      })
      h += '</div>'
    }
    h += '</div>'

    if (FP.loading) {
      host.innerHTML = h + '<div class="tv-nodata">正在整理足迹…</div>'
      return
    }

    if (FP.view === 'grid') h += fpGridView()
    else if (FP.view === 'timeline') h += fpTimeline()
    else h += fpStatsView()
    host.innerHTML = h
    // 日历背景：当月照片虚化。直接改 DOM 样式，不重画整屏（否则焦点会丢）
    if (FP.view === 'stats') void enrichCalBg()
  }

  /** 给拍摄日历找一张当月照片做虚化背景。
   *  取「当月第一天到月末」的任意一张（服务器按时间区间取 1 张），
   *  拿到后只设置 .calwrap 的 CSS 变量 —— 数字/格子全是 DOM，不受影响。 */
  async function enrichCalBg() {
    const wrap = S.footprint?.querySelector<HTMLElement>('.calwrap[data-ym]')
    if (!wrap) return
    const key = wrap.getAttribute('data-ym') || ''
    if (!key || FP.calBg.has(key) || FP.calBgPending.has(key)) return
    const [ys, ms] = key.split('-')
    const y = Number(ys), m = Number(ms)
    if (!y || !m) return
    FP.calBgPending.add(key)
    try {
      const s = `${y}-${fpPad(m)}-01T00:00:00`
      const e = `${y}-${fpPad(m)}-${fpPad(new Date(y, m, 0).getDate())}T23:59:59`
      const list = await albumService.getAllPhotos(0, 1, { start_time: s, end_time: e } as any)
      const p: any = Array.isArray(list) && list[0]
      if (p?.id) {
        const url = thumb(String(p.id), 'medium')
        FP.calBg.set(key, url)
        const now = S.footprint?.querySelector<HTMLElement>(`.calwrap[data-ym="${key}"]`)
        if (now) {
          now.style.setProperty('--calbg', `url('${url}')`)
          now.classList.add('hasbg')
        }
      }
    } catch { /* 背景拿不到不影响日历本身 */ }
    finally { FP.calBgPending.delete(key) }
  }

  /** 年份按钮上写的字：没选就是「全部时间」，选一个写那一年，选多个写「N 个年份」。 */
  function fpYearLabel(): string {
    const n = FP.yearsSel.length
    if (!n) return '全部时间'
    if (n === 1) return `${FP.yearsSel[0]} 年`
    return `${FP.yearsSel.slice().sort((a, b) => b - a).join('、')} 年`
  }

  /** 年份下拉：竖向列表，▲▼ 选、OK 勾选、返回键收起。
   *  可以连着勾好几年 —— 勾完不收起、焦点就停在这一项上，
   *  想再勾一个就接着按 ▼（以前按完 OK 焦点跳回按钮，得重新按几下才能回到年份列表）。 */
  function fpYearPanel(): string {
    const ys = FP.years.slice().sort((a, b) => b - a)
    const sel = FP.yearsSel
    let h = '<div class="yearpop"><div class="yphd"><b>拍摄年份</b><i>OK 勾选</i></div>'
    h += '<div class="frow yplist vscroll" data-row="年份" data-vlist="1">'
    h += `<button class="f yritem${sel.length ? '' : ' on'}" data-act="pick" data-group="fpyear"` +
      ` data-val="all" data-label="全部时间">全部时间${sel.length ? '' : '<em>✓</em>'}</button>`
    ys.forEach(y => {
      const on = sel.indexOf(y) >= 0
      h += `<button class="f yritem${on ? ' on' : ''}" data-act="pick" data-group="fpyear"` +
        ` data-val="${y}" data-label="${y} 年">${y} 年${on ? '<em>✓</em>' : ''}</button>`
    })
    h += '</div></div>'
    return h
  }

  /* ---------------- 网格视图 ---------------- */
  function fpGridView(): string {
    const list = FP.places.slice().sort((a, b) => {
      if (FP.sort === 'name') return a.name.localeCompare(b.name, 'zh-CN')
      if (FP.sort === 'recent') {
        const ta = FP.last.get(a.name) || 0
        const tb = FP.last.get(b.name) || 0
        if (ta !== tb) return tb - ta
        return b.count - a.count
      }
      return b.count - a.count
    })
    if (!list.length) return '<div class="tv-nodata">这个范围里没有带定位的照片。</div>'

    const t = fpTotals()
    const unit = LEVEL_UNIT[FP.level] || '个地方'
    const total = list.reduce((a, b) => a + b.count, 0)
    const head = list[0]
    const rest = list.slice(1)
    const pct = Math.max(0, Math.min(100, Math.round(t.provinces / 34 * 100)))

    // 头部：左边超大数字，右边「足迹覆盖」卡 —— 原来这里是一行干巴巴的文字
    let h = '<div class="fphead">'
    h += '<div class="fphl">'
    h += `<div class="fpnum"><b>${list.length}</b><em>${esc(unit)}</em></div>`
    h += `<div class="fpsub2">${total.toLocaleString()} 张影像 · 平均每个地方 ${Math.max(1, Math.round(total / list.length))} 张</div>`
    h += '</div>'
    h += '<div class="fpcover">'
    h += `<div class="fcc"><span>足迹覆盖</span><b>${t.provinces}<em>个省份</em></b></div>`
    h += `<div class="fcline"><i style="width:${pct}%"></i></div>`
    h += `<div class="fcm">累计 <b>${t.provinces}</b> 个省份${t.cities ? ` · <b>${t.cities}</b> 座城市` : ''}` +
      `${t.scenes ? ` · <b>${t.scenes}</b> 个景区` : ''}</div>`
    h += '</div></div>'

    // NO.01 头条大卡：左大图 + 右信息区 + 右下超大数字（照抄网页版的分量感）
    // 必须包一层 .frow，否则 collect() 收不到它，遥控器就选不到这张卡。
    h += '<div class="frow fpbigwrap" data-row="头条">'
    h += `<button class="fpbig f" data-act="place" data-place="${esc(head.name)}" data-level="${esc(head.level)}"` +
      ` data-scene="${esc(head.sceneId || '')}" data-label="${esc(head.name)}">`
    h += `<span class="fpbpic">${imgHtml(bigThumb(head.cover))}<span class="fpbveil"></span><em class="fpno">NO. 01</em></span>`
    h += '<span class="fpbinfo">'
    h += '<span class="fpkick"><i></i>影像最多<em>MOST CAPTURED</em></span>'
    h += `<b class="fpname">${esc(head.name)}</b>`
    h += `<span class="fpmeta">${head.count} 张影像 · 占全部 ${Math.max(1, Math.round(head.count / total * 100))}%</span>`
    h += '<span class="fpgo">走进这里 <i>↗</i></span>'
    h += '<em class="fpgnum">01</em>'
    h += '</span></button></div>'

    if (rest.length) {
      h += '<div class="fpmorehead"><b>其余 ' + rest.length + ' ' + esc(unit) + '</b>' +
        `<span>${FP.sort === 'name' ? '按名称' : FP.sort === 'recent' ? '最近记录' : '影像最多'}</span></div>`
      /* 以前这里只画 15 个，剩下的用一句「还有 N 个地方没显示」带过 ——
         那是我图省电压 DOM 的写法，不是产品设计。用户数出来 78 个区县只看到 16 个，就是这儿。
         现在全画：一屏放不下就靠方向键往下翻，绝不藏数据。 */
      h += gridOf(rest.map(p => fpPlaceCard(p)), 5, '地点')
    }
    return h
  }

  function fpPlaceCard(p: PlaceCard) {
    const at = FP.last.get(p.name) || (p.last ? new Date(p.last).getTime() : 0)
    const when = p.badge
      || (at ? `${new Date(at).getFullYear()}.${String(new Date(at).getMonth() + 1).padStart(2, '0')}` : '')
    return `<button class="fpcard f" data-act="place" data-place="${esc(p.name)}" data-level="${esc(p.level)}"` +
      ` data-scene="${esc(p.sceneId || '')}" data-label="${esc(p.name)}">` +
      `<span class="fcover">${imgHtml(bigThumb(p.cover))}<span class="fveil"></span>` +
      `<span class="fcap"><b>${esc(p.name)}</b></span>` +
      `<span class="fnum">${p.count} 张</span>` +
      (when ? `<span class="fwhen">${when}</span>` : '') +
      '</span></button>'
  }

  /* ---------------- 时间轴（时间手卷） ---------------- */
  function fpTimeline(): string {
    const nodes = FP.nodes.slice()
    if (!nodes.length) return '<div class="tv-nodata">这个范围里还没有带定位的行程。</div>'

    // 按月分组（保持接口返回的倒序）
    const groups: { key: string; y: number; m: number; items: any[] }[] = []
    nodes.forEach(n => {
      const d = new Date(n.startDate || n.start_time || '')
      const bad = Number.isNaN(d.getTime())
      const y = bad ? 0 : d.getFullYear()
      const m = bad ? 0 : d.getMonth() + 1
      const k = `${y}-${m}`
      let g = groups.find(x => x.key === k)
      if (!g) { g = { key: k, y, m, items: [] }; groups.push(g) }
      g.items.push(n)
    })
    const dated = groups.filter(g => g.y > 1900)
    const span = dated.length
      ? `${dated[dated.length - 1].y}.${String(dated[dated.length - 1].m).padStart(2, '0')} — ` +
        `${dated[0].y}.${String(dated[0].m).padStart(2, '0')}`
      : ''

    let h = '<div class="tlhead">'
    h += '<div class="tlhl"><b>时间手卷</b>'
    h += `<span>${groups.length} 个月 · ${nodes.length} 条记录${span ? ` · ${span}` : ''}</span></div>`
    h += '</div>'

    const g0 = groups[0]
    h += '<div class="tlprog"><b>' + (g0.y > 1900 ? `${g0.y} 年 ${g0.m} 月` : '未标注日期') + '</b>' +
      `<em>${g0.items.length} 条</em><span class="tlline"><i style="width:${Math.max(2, Math.round(100 / groups.length))}%"></i></span>` +
      `<em class="tlpct">1 / ${groups.length} 个月</em></div>`

    groups.forEach((g, gi) => {
      const chap = g.m || (groups.length - gi)
      const places = new Set(g.items.map(x => x.locationName)).size
      h += '<div class="tlsec">'
      h += '<div class="tlchap">'
      // 章号用「第几个月」数序号，大字给月号：原来两者都写 11，重复了一遍
      h += `<em>第 ${gi + 1} 章</em>`
      h += `<b>${String(chap).padStart(2, '0')}<i>月</i></b>`
      h += `<span>${g.y > 1900 ? g.y : ''}</span>`
      h += `<small>${places} 个地点 · ${g.items.length} 条记录</small>`
      h += '</div>'
      h += '<div class="tlcols">'
      /* 以前每个月只画前 6 条，剩下的用一句「还有 N 条记录 · 用年份缩小范围」带过。
         那是为了少铺 DOM 偷的懒：想看第 7 条就得先去点年份。现在全画。 */
      for (let i = 0; i < g.items.length; i += 2) {
        h += '<div class="frow tlrow">'
        g.items.slice(i, i + 2).forEach(n => { h += tlCard(n) })
        h += '</div>'
      }
      h += '</div></div>'
    })
    return h
  }

  function tlCard(n: any): string {
    const d = new Date(n.startDate || n.start_time || '')
    const bad = Number.isNaN(d.getTime())
    const md = bad ? '' : `${d.getMonth() + 1}.${d.getDate()}`
    // 区县层级补上所属城市：「大观区」单独写出来，用户不知道是哪个市的
    const name0 = String(n.locationName || '')
    const placeName = nodePlace(n)
    return `<button class="tcard f" data-act="place" data-place="${esc(name0)}"` +
      ` data-level="${esc(n.level || FP.level)}" data-label="${esc(placeName)}">` +
      `<span class="tpic">${imgHtml(n.coverId ? thumb(n.coverId) : '')}` +
      (md ? `<em class="tdate">${md}</em>` : '') +
      `<em class="tnum">${n.photoCount} 张</em>` +
      `<span class="tplace">${esc(placeName)}</span></span></button>`
  }

  /** 时间轴 / 最近记录里的地名：区县层级补上所属城市（「大观区」单独写出来不知道是哪个市） */
  function nodePlace(n: any): string {
    const name0 = String(n?.locationName || '')
    const city = (FP.level === 'district'
      ? FP.cityByDate.get(dateKeyOf(n?.startDate || n?.startTime))
      : '') || ''
    return city && city !== name0 ? `${city} · ${name0}` : name0
  }

  /** 城市级节点 → 「某一天属于哪个城市」的映射。
   *  注意城市级节点是**按行程聚合**的（startDate=2026-11-08、endDate=2026-11-29 是一整段），
   *  而区县节点是一天一条，所以要按「日期落在哪段行程里」来对，不能直接比日期。
   *  同一天被两段行程覆盖（换城那天）就放弃，猜错还不如不补。 */
  function buildCityMap(cityNodes: any[]) {
    const acc = new Map<string, Set<string>>()
    ;(cityNodes || []).forEach(n => {
      const c = cleanPlace(n.locationName)
      if (!c) return
      const a0 = new Date(n.startDate || n.startTime || '')
      const b0 = new Date(n.endDate || n.endTime || n.startDate || '')
      if (Number.isNaN(a0.getTime()) || Number.isNaN(b0.getTime())) return
      const a = new Date(a0.getFullYear(), a0.getMonth(), a0.getDate())
      const b = new Date(b0.getFullYear(), b0.getMonth(), b0.getDate())
      for (let t = a; t.getTime() <= b.getTime(); t.setDate(t.getDate() + 1)) {
        const k = ymd(t.getTime())
        let set = acc.get(k)
        if (!set) { set = new Set(); acc.set(k, set) }
        set.add(c)
        if (set.size > 1) break
      }
    })
    FP.cityByDate = new Map()
    acc.forEach((set, k) => { if (set.size === 1) FP.cityByDate.set(k, Array.from(set)[0]) })
  }

  /* ---------------- 统计视图（对照网页版逐块重做） ----------------
     网页版是两列瀑布：左「足迹随时间变化」、右「留下最多照片的地方」。
     两列并排放在电视上会让 ◀▶ 失去方向感（用户实测「不符合上下左右的逻辑」），
     所以这里全部改成横幅，一块一块往下排：▲▼ 顺着看，◀▶ 在同一块里挑。
       · 概览：压成一行，不再占掉小半屏
       · 足迹随时间变化：按年 / 按月 × 照片数 / 记录天数，柱子按 OK 进明细
       · 留下最多照片的地方：NO.01 大卡 + 02–05 行（网页版同名卡片）
       · 拍摄日历：右上角选年份、中间选月份，每个有照片的日子都能点进去
       · 人物足迹：每人前三个地点（统计层级跟着页签走），点进去是这个人在那儿的照片
       · 多日记录 / 最近记录：两块并排、各 6 张卡，「查看全部」进整页列表
   */
  function fpPad(n: number) { return String(n).padStart(2, '0') }
  function fpDate(d: string) { return d ? String(d).replaceAll('-', '.') : '' }
  function fpRangeTxt(a?: string | null, b?: string | null) {
    const x = fpDate(a || ''), y = fpDate(b || '')
    if (!x) return ''
    return y && y !== x ? `${x} — ${y}` : x
  }
  function fpNum(n: number) {
    const v = Number(n) || 0
    return v >= 10000 ? `${(v / 10000).toFixed(1)} 万` : v.toLocaleString()
  }

  /** 概览：一行四格 + 覆盖条。原来四个大数字占掉 130px，翻下去才看得见真正的图表。 */
  function fpOverviewCard(): string {
    const ov = (FP.ov || {}) as any
    const t = fpTotals()
    const km = Number(ov.total_distance_km || 0)
    const days = Number(ov.travel_days || 0)
    const kmTxt = km ? (km >= 10000 ? String(Math.round(km / 1000) / 10) : Math.round(km).toLocaleString()) : '—'
    const pct = Math.max(0, Math.min(100, Math.round(t.provinces / 34 * 100)))
    const cells: [string, string, string][] = [
      ['到访城市', String(t.cities || '—'), '座'],
      ['覆盖省份', String(t.provinces || '—'), '个'],
      ['记录天数', days ? days.toLocaleString() : '—', '天'],
      ['移动距离', kmTxt, km >= 10000 ? '万公里' : '公里'],
    ]
    let h = '<div class="ov3">'
    h += '<div class="ov3top"><em>FOOTPRINT OVERVIEW</em><b>足迹概览</b>' +
      `<span>${esc(LEVELS.find(l => l[0] === FP.level)?.[1] || '全部')}${FP.yearsSel.length ? ` · ${esc(fpYearLabel())}` : ''}</span></div>`
    h += '<div class="ov3row">'
    cells.forEach(([lb, v, u], i) => {
      h += `<div class="ov3c"><em>0${i + 1}</em><b>${esc(v)}<i>${esc(u)}</i></b><span>${esc(lb)}</span></div>`
    })
    h += '</div>'
    h += `<div class="ov3cover"><b>省份覆盖 ${pct}%</b><span class="bar"><i style="width:${pct}%"></i></span>` +
      `<em>累计 ${t.provinces} 个省份${t.scenes ? ` · ${t.scenes} 个景区` : ''}` +
      `${ov.farthest_place ? ` · 最远到过 ${esc(ov.farthest_place)}` : ''}</em></div>`
    h += '</div>'
    return h
  }

  /** 趋势柱：12 根（按月）或近年（按年），每根都是按钮 */
  function fpTrendCard(): string {
    const byYear = FP.trendMode === 'year'
    const days = FP.trendField === 'days'
    // 记录天数直接从拍摄日历的逐日数据算，和「拍摄日历」永远对得上
    const dayByYear = new Map<string, number>()
    const dayByMonth = new Map<number, number>()
    FP.heat.forEach(d => {
      if (!(d.count > 0)) return
      const y = d.date.slice(0, 4)
      dayByYear.set(y, (dayByYear.get(y) || 0) + 1)
      const m = Number(d.date.slice(5, 7))
      dayByMonth.set(m, (dayByMonth.get(m) || 0) + 1)
    })

    type Item = { key: string; short: string; full: string; value: number }
    let items: Item[] = []
    if (byYear) {
      items = FP.trend.filter(x => Number(x.photo_count) > 0).slice(-12).map(x => ({
        key: String(x.year), short: String(x.year), full: `${x.year} 年`,
        value: days ? (dayByYear.get(String(x.year)) || 0) : Number(x.photo_count) || 0,
      }))
    } else {
      const src = FP.monthly.length ? FP.monthly : Array.from({ length: 12 }, (_, i) => ({ month: i + 1, photo_count: 0 }))
      items = src.map((x: any) => ({
        key: String(x.month), short: `${x.month}月`, full: `${x.month} 月`,
        value: days ? (dayByMonth.get(Number(x.month)) || 0) : Number(x.photo_count) || 0,
      }))
    }

    let h = '<div class="fpcbox fptrendbox">'
    h += '<div class="fpch"><b>足迹随时间变化</b>' +
      `<span>${byYear ? '按年' : '按月'} · ${days ? '记录天数' : '照片数'} · 选一根看明细</span></div>`

    // 两个查询条件：按年/按月、照片数/记录天数。都是单选，一行放得下
    h += '<div class="frow fpmode" data-row="趋势条件">'
    h += chip('按年', byYear, 'trendmode', 'year')
    h += chip('按月', !byYear, 'trendmode', 'month')
    h += '<span class="fpvgap"></span>'
    h += chip('照片数', !days, 'trendfield', 'photos')
    h += chip('记录天数', days, 'trendfield', 'days')
    h += '</div>'

    if (!items.length || !items.some(x => x.value > 0)) {
      h += '<div class="tv-nodata">这个范围里还没有可统计的记录。</div></div>'
      return h
    }

    const max = Math.max(...items.map(x => x.value), 1)
    const best = items.reduce((a, b) => (b.value > a.value ? b : a))
    h += '<div class="frow fpbars" data-row="趋势">'
    items.forEach(x => {
      const hp = Math.max(3, Math.round(x.value / max * 76))
      h += `<button class="fpbar f${x.value === max ? ' top' : ''}" data-act="fpbar"` +
        ` data-mode="${byYear ? 'year' : 'month'}" data-key="${esc(x.key)}" data-label="${esc(x.full)}">` +
        `<i style="height:${hp}%"></i><b>${fpNum(x.value)}</b><em>${esc(x.short)}</em></button>`
    })
    h += '</div>'
    h += `<div class="fpcfoot"><b>${esc(best.full)}</b>${days ? '记录天数最多' : '照片最多'}，共 ${fpNum(best.value)} ${days ? '天' : '张'} · 柱子按 OK 可进明细</div>`
    h += '</div>'
    return h
  }

  /** 留下最多照片的地方：照网页版做 NO.01 + 02–05 行 */
  function fpRankCard(): string {
    const list = FP.places.slice().sort((a, b) => b.count - a.count).slice(0, 5)
    if (!list.length) return ''
    const head = list[0]
    const max = head.count || 1
    const unit = LEVELS.find(l => l[0] === FP.level)?.[1] || '地点'
    let h = '<div class="fpcbox fprankbox">'
    h += '<div class="fpch"><b>留下最多照片的地方</b>' +
      `<span>${esc(unit)} · 按照片数排名 · 前 ${list.length}</span></div>`

    h += '<div class="frow fprankfeat" data-row="NO.01">'
    h += `<button class="fpfeat f" data-act="place" data-place="${esc(head.name)}" data-level="${esc(head.level)}"` +
      ` data-scene="${esc(head.sceneId || '')}" data-label="${esc(head.name)}">`
    h += `<span class="fpfcov">${imgHtml(bigThumb(head.cover))}<em class="fpno2">NO.01</em>` +
      `<em class="fpcnt">${head.count} 张</em></span>`
    h += '<span class="fpfbody">'
    h += '<em class="fpfk">MOST PHOTOGRAPHED</em>'
    h += `<b>${esc(head.name)}</b>`
    h += `<span class="fpfm">${head.count.toLocaleString()} 张照片 · ${esc(unit)}里最多</span>`
    h += '<span class="fpfgo">走进去看 ↗</span>'
    h += '</span>'
    // 右侧补上首末日期与记录天数：头条卡整幅铺满，右边空着不好看，信息也和 02–05 行对齐
    h += '<span class="fpfside">'
    if ((head as any).first || (head as any).last) {
      h += `<em class="fpfrange">${esc(fpRangeTxt((head as any).first, (head as any).last))}</em>`
    }
    if ((head as any).days) h += `<span class="fpfdays"><b>${(head as any).days}</b>个记录日</span>`
    h += '</span></button></div>'

    list.slice(1).forEach((p, i) => {
      h += '<div class="frow fprankrow" data-row="第 ' + (i + 2) + ' 名">'
      h += `<button class="fpr2 f" data-act="place" data-place="${esc(p.name)}" data-level="${esc(p.level)}"` +
        ` data-scene="${esc(p.sceneId || '')}" data-label="${esc(p.name)}">`
      h += `<em class="rn">${fpPad(i + 2)}</em>`
      h += `<span class="rc">${imgHtml(p.cover)}</span>`
      h += '<span class="rb">'
      h += `<span class="rt"><b>${esc(p.name)}</b><em>${p.count.toLocaleString()} 张</em></span>`
      h += `<span class="rline"><i style="width:${Math.max(4, Math.round(p.count / max * 100))}%"></i></span>`
      h += `<span class="rmeta">${esc(fpRangeTxt((p as any).first, (p as any).last))}` +
        `${(p as any).days ? ` · ${(p as any).days} 个记录日` : ''}</span>`
      h += '</span></button></div>'
    })
    if (FP.places.length > 5) {
      h += `<div class="fpfmore">以上为照片最多的前 5 个${esc(unit)}，共 ${FP.places.length} 个。</div>`
    }
    h += '</div>'
    return h
  }

  /** 拍摄日历里有照片的全部年份（新→旧），步进器与浮层共用 */
  function calYears(): number[] {
    return Array.from(new Set(FP.heat.filter(d => d.count > 0).map(d => Number(d.date.slice(0, 4)))))
      .sort((a, b) => b - a)
  }

  /** 年份/月份「全部列表」浮层：多列网格，每行一个焦点组（上下跨行、左右同行） */
  function calPickPanel(group: 'heatyear' | 'heatmonth', vals: string[], cur: string): string {
    const per = 6
    let h = `<div class="calpick"><div class="cpphead"><b>${group === 'heatyear' ? '全部年份' : '全部月份'}</b>` +
      '<i>◀▶ 选 · OK 确认 · 返回收起</i></div>'
    for (let i = 0; i < vals.length; i += per) {
      h += `<div class="frow cprow" data-row="${group}">`
      vals.slice(i, i + per).forEach(v => {
        const label = group === 'heatyear' ? `${v} 年` : `${v} 月`
        h += `<button class="chip f cpitem${v === cur ? ' on' : ''}" data-act="pick" data-group="${group}"` +
          ` data-val="${v}" data-label="${label}">${label}${v === cur ? '<span class="ck">✓</span>' : ''}</button>`
      })
      h += '</div>'
    }
    h += '</div>'
    return h
  }

  /** 步进器：◀ / ▶ 直接切上一年/下一年、上一月/下一月，焦点停在步进器上 */
  function calStep(group: 'heatyear' | 'heatmonth', delta: number) {
    if (group === 'heatyear') {
      const ys = calYears()
      const at = ys.indexOf(FP.heatYear)
      const next = Math.max(0, Math.min(ys.length - 1, at + delta))
      if (next === at) return
      FP.heatYear = ys[next]
      FP.heatMonthYear = 0
    } else {
      const next = FP.heatMonth + delta
      if (next < 1 || next > 12) return
      FP.heatMonth = next
    }
    FP.calPick = ''
    renderFootprint()
    ensure()
    const hit = S.footprint?.querySelector<HTMLElement>(`[data-act="calstep"][data-group="${group}"]`)
    if (hit) locate(hit)
  }

  /** 拍摄日历：右上角年份、上面月份、下面日格；有照片的日子都能点 */
  function fpCalendarCard(): string {
    const heat = FP.heat.filter(d => d.count > 0)
    if (!heat.length) {
      return '<div class="fpcbox fpcalbox"><div class="fpch"><b>拍摄日历</b><span>还没有逐日记录</span></div>' +
        '<div class="tv-nodata">这个范围里没有带日期的照片。</div></div>'
    }
    /* 以前只给最近 6 年，更早的年份在日历里根本选不到（有 30 年照片就丢 24 年）。
       现在全部给出来；不再是「一行铺开」（十几年就溢出屏幕），改成步进器 + 全列表浮层。 */
    const ys = calYears()
    if (!ys.includes(FP.heatYear)) FP.heatYear = ys[0]
    const y = FP.heatYear
    const byDate = new Map(heat.map(d => [d.date, d.count]))
    const monOf = (m: number) => heat.filter(d => d.date.startsWith(`${y}-${fpPad(m)}`))
    const monCount = (m: number) => monOf(m).reduce((a, b) => a + b.count, 0)
    const monDays = (m: number) => monOf(m).length

    // 换年 / 首次进入：自动跳到照片最多的那个月
    if (FP.heatMonthYear !== y) {
      FP.heatMonthYear = y
      let best = 1, bestN = -1
      for (let m = 1; m <= 12; m++) { const n = monCount(m); if (n > bestN) { bestN = n; best = m } }
      FP.heatMonth = bestN > 0 ? best : new Date().getMonth() + 1
    }
    const mCur = FP.heatMonth
    const yearDays = heat.filter(d => d.date.startsWith(`${y}-`)).length
    const yearPhotos = heat.filter(d => d.date.startsWith(`${y}-`)).reduce((a, b) => a + b.count, 0)

    let h = '<div class="fpcbox fpcalbox">'
    h += '<div class="fpch"><b>拍摄日历</b>' +
      `<span>${y} 年 · ${yearDays} 个记录日 · ${yearPhotos.toLocaleString()} 张照片</span></div>`

    /* 年份 / 月份：原来是「年份一字排开、月份 12 颗挤一行」。
       年份一多（2011–2026 十几年）就直接从右边溢出屏幕，连最后几颗都按不到；
       月份虽然放得下，但每颗又扁又挤，遥控器根本看不清选中了哪个月。
       改成「步进器」：一屏只放一颗当前值，◀ ▶ 直接切，按 OK 也能打开列表挑，
       遥控器左右就能换年换月，永不溢出。 */
    h += '<div class="frow fpcalyears" data-row="年份">'
    h += '<span class="vslab">年份</span>'
    h += '<div class="calstepwrap">'
    h += `<button class="calstep f" data-act="calstep" data-group="heatyear" data-label="拍摄年份">` +
      `<i class="csa">◀</i><b>${y} 年</b><i class="csa">▶</i>` +
      `<small>共 ${ys.length} 年 · ◀▶ 切换 · OK 全列表</small></button>`
    if (FP.calPick === 'heatyear') h += calPickPanel('heatyear', ys.map(v => String(v)), String(y))
    h += '</div>'
    h += '</div>'

    // 月份
    h += '<div class="frow fpcalmons" data-row="月份">'
    h += '<span class="vslab">月份</span>'
    const mn = monCount(mCur)
    h += '<div class="calstepwrap">'
    h += `<button class="calstep f" data-act="calstep" data-group="heatmonth" data-label="月份">` +
      `<i class="csa">◀</i><b>${mCur} 月<em>${mn ? `${mn.toLocaleString()} 张` : '无记录'}</em></b>` +
      `<i class="csa">▶</i><small>◀▶ 切换 · OK 全列表</small></button>`
    if (FP.calPick === 'heatmonth') {
      const ms = Array.from({ length: 12 }, (_, i) => i + 1).filter(mm => monCount(mm) > 0)
      h += calPickPanel('heatmonth', ms.map(v => String(v)), String(mCur))
    }
    h += '</div>'
    h += '</div>'

    // 日历本体：7 列 × 6 行，一行一个 .frow
    const days = new Date(y, mCur, 0).getDate()
    const first = new Date(y, mCur - 1, 1).getDay()
    const cells: string[] = []
    for (let i = 0; i < first; i++) cells.push('<span class="calcell pad"></span>')
    for (let d = 1; d <= days; d++) {
      const ds = `${y}-${fpPad(mCur)}-${fpPad(d)}`
      const c = byDate.get(ds) || 0
      if (c) {
        const lv = c >= 20 ? 3 : c >= 6 ? 2 : 1
        cells.push(`<button class="calcell f has lv${lv}" data-act="calday" data-date="${ds}"` +
          ` data-label="${y} 年 ${mCur} 月 ${d} 日 · ${c} 张"><b>${d}</b><em>${c} 张</em></button>`)
      } else {
        cells.push(`<span class="calcell none"><b>${d}</b></span>`)
      }
    }
    while (cells.length % 7) cells.push('<span class="calcell pad"></span>')

    // 图例：格子里有两个数字，不说明的话「5 1」确实看不懂哪个是日期哪个是张数
    h += '<div class="callegend"><span><b>15</b>日期</span><span><em>99 张</em>当天照片数</span></div>'
    // 背景用当月一张照片虚化（异步补到 DOM 上，不重画日历、不动焦点）
    const bgKey = `${y}-${fpPad(mCur)}`
    const bg = FP.calBg.get(bgKey)
    h += `<div class="calwrap${bg ? ' hasbg' : ''}" data-ym="${bgKey}"${bg ? ` style="--calbg:url('${esc(bg)}')"` : ''}>`
    h += '<div class="calweek">' + ['日', '一', '二', '三', '四', '五', '六'].map(x => `<em>${x}</em>`).join('') + '</div>'
    for (let i = 0; i < cells.length; i += 7) {
      h += `<div class="frow calrow" data-row="${mCur} 月第 ${i / 7 + 1} 周">` + cells.slice(i, i + 7).join('') + '</div>'
    }
    h += '</div>'
    h += `<div class="fpcfoot">${mCur} 月 · ${monDays(mCur)} 天有记录，共 ${monCount(mCur).toLocaleString()} 张 · 选中有颜色的日子按 OK 看当天照片</div>`
    h += '</div>'
    return h
  }

  /** 人物足迹：每人一行地点卡（网页版同名卡片）。
   *  统计层级跟着页面上的「区县 / 城市 / 省份 / 景区」走 —— 选了哪一级就按哪一级算，
   *  卡片上的地名、下钻用的键（place_key / scene_id）都取自同一级，不会再张冠李戴。 */
  function fpPeopleCard(): string {
    const list = FP.people.slice(0, 5)
    if (!list.length) return ''
    const unit = LEVELS.find(l => l[0] === FP.level)?.[1] || '地点'
    let h = '<div class="fpcbox fppplbox">'
    h += `<div class="fpch"><b>人物足迹</b><span>按${esc(unit)}统计 · 地点照片最多的前 ${list.length} 位</span></div>`
    list.forEach((person: any, idx: number) => {
      const places = (person.places || []).filter((x: any) => cleanPlace(x?.name)).slice(0, 3)
      h += '<div class="pphead">'
      h += `<em class="pn">${fpPad(idx + 1)}</em>`
      h += `<span class="pav">${person.cover_photo_id ? imgHtml(thumb(String(person.cover_photo_id), 'small')) : ''}</span>`
      h += `<b>${esc(person.person_name || '未命名')}</b>`
      h += `<span class="pm">${person.total_places || places.length} 个${esc(unit)} · ` +
        `${Number(person.total_photos || 0).toLocaleString()} 张 · ${person.total_days || 0} 个记录日</span>`
      h += '</div>'
      if (!places.length) {
        h += '<div class="ppempty">这个人还没有带地点的照片</div>'
      } else {
        const top = places[0].photo_count || 1
        h += '<div class="frow ppplaces" data-row="' + esc(String(person.person_name || '人物')) + '">'
        places.forEach((pl: any) => {
          /* parent_label 是「上级地名」，逐级拼接而成的：
             区县 →「省 · 市」，城市 →「省」，省份 / 景区 → 空。
             卡片第一行大字是本级地名，第二行小字写它属于哪儿 —— 只看「市南区」三个字，
             没人知道是青岛的还是别处的。 */
          const parent = String(pl.parent_label || '')
          const parents = parent.split('·').map((x: string) => x.trim()).filter(Boolean)
          const owner = parents[parents.length - 1] || ''
          h += `<button class="ppplace f" data-act="ppplace" data-person="${esc(String(person.person_id))}"` +
            ` data-pname="${esc(String(person.person_name || ''))}" data-place="${esc(pl.name)}"` +
            ` data-level="${esc(pl.level || FP.level)}" data-place-scene="${esc(pl.scene_id || '')}"` +
            ` data-key="${esc(String(pl.place_key || ''))}"` +
            ` data-label="${esc(String(person.person_name || '') + ' · ' + pl.name)}">`
          h += `<span class="ppt"><b>${esc(pl.name)}</b><em>${Number(pl.photo_count || 0).toLocaleString()} 张</em></span>`
          if (owner) h += `<span class="pps">${esc(owner)}</span>`
          h += `<span class="ppb"><i style="width:${Math.max(4, Math.round(pl.photo_count / top * 100))}%"></i></span>`
          h += `<span class="ppd"><em>${pl.record_days || 0} 个记录日</em>` +
            `<span>${esc(fpRangeTxt(pl.first_date, pl.last_date))}</span></span>`
          h += '</button>'
        })
        h += '</div>'
      }
    })
    h += '<div class="fpfmore">按出现该人物的照片统计 · 选一个地点按 OK 看明细</div>'
    h += '</div>'
    return h
  }

  /* ---------------- 多日记录 / 最近记录 ----------------
     以前是两块竖排长列表：条目一多（多日记录能有几十条），遥控器得连按十几下 ▼
     才够得着下面那一块，中间还容易按过头。现在两块并排、等宽等高、左右对称：
       · 每块只摆前 6 个地点，用和网格视图一样的封面卡（不是一行行细条）
       · 两块各自「查看全部 N 个 ›」，进去是整页列表，返回键回到这一屏
     方向键：◀▶ 在同一行的两块之间跳，▲▼ 沿着你所在的那一列上下走。 */
  const DUO_COLS = 3
  const DUO_ROWS = 2

  function fpRevTiles(): PlaceCard[] {
    const byName = new Map(FP.places.map(p => [p.name, p]))
    return FP.revisits
      .map((r: any): PlaceCard => {
        const hit = byName.get(String(r.name || ''))
        const days = Number(r.visit_count || 0)
        return {
          name: String(r.name || ''), level: FP.level, count: Number(r.photo_count || 0),
          cover: hit?.cover || '', sceneId: hit?.sceneId || '',
          first: r.first_date, last: r.last_date, days,
          badge: `${days} 天`,
        }
      })
      .filter(t => cleanPlace(t.name) && (t.days || 0) > 1)
      .sort((a, b) => (b.days || 0) - (a.days || 0))
  }

  function fpRecTiles(): PlaceCard[] {
    return FP.places
      .filter(p => (FP.last.get(p.name) || 0) > 0)
      .sort((a, b) => (FP.last.get(b.name) || 0) - (FP.last.get(a.name) || 0))
  }

  function fpDuoCard(): string {
    const rev = fpRevTiles()
    const rec = fpRecTiles()
    if (!rev.length && !rec.length) return ''
    const unit = LEVELS.find(l => l[0] === FP.level)?.[1] || '地点'
    const cols: [string, string, PlaceCard[], 'rev' | 'rec'][] = [
      ['多日记录的地方', `按记录天数 · 共 ${rev.length} 个${unit}`, rev, 'rev'],
      ['最近记录', `按最后一次拍摄 · 近 ${rec.length} 个${unit}`, rec, 'rec'],
    ]
    let h = '<div class="fpcbox fpduo">'
    h += '<div class="fpduogrid">'
    cols.forEach(([title, hint]) => {
      h += `<div class="fpduohd"><b>${esc(title)}</b><span>${esc(hint)}</span></div>`
    })
    for (let r = 0; r < DUO_ROWS; r++) {
      h += `<div class="fpduorow" data-hrow="duo${r}">`
      cols.forEach(([title, , list]) => {
        const slice = list.slice(r * DUO_COLS, r * DUO_COLS + DUO_COLS)
        h += `<div class="frow fpduocells" data-row="${esc(title)} 第 ${r + 1} 行">`
        h += slice.map(p => fpPlaceCard(p)).join('')
        h += '</div>'
      })
      h += '</div>'
    }
    h += '<div class="fpduorow" data-hrow="duofoot">'
    cols.forEach(([title, , list, kind]) => {
      h += '<div class="frow fpduocells" data-row="' + esc(title) + ' 全部">'
      h += `<button class="fpball f" data-act="fpball" data-all="${kind}"` +
        ` data-label="${esc(title + ' 查看全部')}">` +
        `查看全部 ${list.length} 个 <i>›</i></button>`
      h += '</div>'
    })
    h += '</div>'
    h += '</div></div>'
    return h
  }

  /** 「查看全部」整页：和网格视图一样的 5 列封面卡，翻到底就是全部 */
  function fpAllView(kind: 'rev' | 'rec'): string {
    const isRev = kind === 'rev'
    const list = isRev ? fpRevTiles() : fpRecTiles()
    const unit = LEVELS.find(l => l[0] === FP.level)?.[1] || '地点'
    const title = isRev ? '多日记录的地方' : '最近记录'
    const sub = `${list.length} 个${unit} · ${isRev ? '按记录天数排序' : '按最后一次拍摄排序'} · 返回键回到统计`
    let h = topbar(title, sub, FP.yearsSel.length ? fpYearLabel() : '')
    h += list.length
      ? gridOf(list.map(p => fpPlaceCard(p)), 5, '地点')
      : '<div class="tv-nodata">这个范围里还没有记录。</div>'
    return h
  }

  /* 统计页的顺序按「先看趋势、再看日历、再看记录、最后看榜」排：
       · 足迹随时间变化 → 拍摄日历：都是「什么时候拍的」，连着看最顺
       · 多日记录 / 最近记录 → 留下最多照片的地方：都是「去过哪儿」，记录在前、榜单在后
     用户实测时遥控器要一路按 ▼ 才能找到想看的块，所以把同类的挨到一起。 */
  function fpStatsView(): string {
    let h = ''
    h += fpOverviewCard()
    h += fpTrendCard()
    h += fpCalendarCard()
    h += fpDuoCard()
    h += fpRankCard()
    h += fpPeopleCard()
    return h
  }

  /* ================= 搜索（语义搜索 + AI 助手） ================= */
  let SEARCH_Q = ''
  let SEARCH_MODE: 'semantic' | 'ai' = 'semantic'
  let SEARCH_RESULT: Photo[] = []
  let SEARCH_ANSWER = ''
  let SEARCH_ASKING = false

  function renderSearch() {
    const host = S.search
    if (!host) return
    let h = topbar('搜索', '说一句话找照片 · 选到搜索框按 OK 用电视输入法打字', '')
    // 搜索框 / 方式 / 例句 / 结果 四段之间留够呼吸位：
    // 原来 chips 行的负边距把「语义搜索」顶到输入框下沿，两行字几乎叠在一起。
    h += '<div class="frow sboxrow" data-row="搜索框" data-default="1">'
    h += '<label class="sbox f" data-act="edit" data-k="query" data-label="搜索">' +
      '<svg class="sic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="10.8" cy="10.8" r="6.6"/><path d="M15.7 15.7 20.6 20.6"/></svg>' +
      `<input class="tin live" type="text" autocomplete="off" spellcheck="false" placeholder="试试「去年在海边拍的日落」" value="${esc(SEARCH_Q)}">` +
      '<span class="hint">OK 输入</span></label>'
    h += '</div>'

    h += '<div class="frow chips srow" data-row="方式">'
    h += chip('语义搜索', SEARCH_MODE === 'semantic', 'smode', 'semantic')
    h += chip('AI 助手', SEARCH_MODE === 'ai', 'smode', 'ai')
    h += '<button class="chip f accent" data-act="sgo" data-label="开始搜索">开始搜索</button>'
    h += '</div>'

    h += '<div class="frow chips srow quick" data-row="试试">'
    ;['海边的日落', '和妈妈的合影', '今年吃过的火锅', '有猫的照片', '2025 年夏天'].forEach(qs => {
      h += `<button class="chip f" data-act="quick" data-msg="${esc(qs)}" data-label="${esc(qs)}">${esc(qs)}</button>`
    })
    h += '</div>'

    if (SEARCH_ASKING) {
      h += '<div class="aians"><b>AI 助手正在思考…</b><span>第一次问会慢一些，最多等 25 秒；超时会自动用语义搜索。</span></div>'
    } else if (SEARCH_ANSWER) {
      h += `<div class="aians"><b>AI 助手</b><span>${esc(SEARCH_ANSWER)}</span></div>`
    }

    h += `<div class="sresults" id="tv-sr-body">${searchBody()}</div>`
    host.innerHTML = h
  }

  function searchBody() {
    let h = sect('结果', SEARCH_Q ? `「${SEARCH_Q}」· ${SEARCH_RESULT.length} 张` : '输入一句话后按 OK 开始')
    h += SEARCH_RESULT.length
      ? gridOf(SEARCH_RESULT.slice(0, 36).map((p, i) => photoBtn(p, i, 'pc grid', `结果 ${i + 1}`)), 6, '结果')
      : `<div class="tv-nodata">${SEARCH_Q ? '没有匹配的照片。换个说法试试，比如「海」或「火锅」。' : '试试上面的例句，或直接说你在找什么'}</div>`
    return h
  }

  async function runSearch(text: string) {
    const qv = (text || '').trim()
    SEARCH_Q = qv
    if (!qv) { SEARCH_RESULT = []; renderSearch(); return }
    say('正在搜索…', 3000)
    SEARCH_RESULT = []
    SEARCH_ANSWER = ''
    SEARCH_ASKING = SEARCH_MODE === 'ai'
    if (curName() === 'search') renderSearch()

    const sem = (async () => {
      try {
        const res = await searchService.searchByText({ text: qv, limit: 36 })
        SEARCH_RESULT = (res || []).map((r: any) => r.photo).filter(Boolean)
      } catch {
        SEARCH_RESULT = []
      }
    })()

    const ai = SEARCH_MODE === 'ai' ? askAgent(qv) : Promise.resolve('')
    const [answer] = await Promise.all([ai, sem])
    SEARCH_ASKING = false
    if (answer === '__fail__') {
      SEARCH_ANSWER = '服务器没启用 AI 助手（或模型没配好），已经用语义搜索给你找好了。'
      say('AI 助手不可用，已改用语义搜索', 3200, true)
    } else if (answer) {
      SEARCH_ANSWER = answer
    }
    if (curName() === 'search') {
      renderSearch()
      ensure()
    }
    say(SEARCH_RESULT.length ? `找到 ${SEARCH_RESULT.length} 张` : '没有匹配的照片')
  }

  /** 调用网页版同一个 AI 助手接口（SSE）。25 秒没回就放弃，
   *  不要让用户对着「正在思考」干等。 */
  async function askAgent(q: string): Promise<string> {
    const url = toServerUrl('/api/agent/chat')
    const token = (() => { try { return localStorage.getItem('user_token') || '' } catch { return '' } })()
    const ctrl = new AbortController()
    const timer = window.setTimeout(() => ctrl.abort(), 25000)
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ message: q, mode: 'search', stream: true }),
        signal: ctrl.signal,
      })
      if (!res.ok || !res.body) return '__fail__'
      const reader = res.body.getReader()
      const dec = new TextDecoder('utf-8')
      let buf = ''
      let out = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const raw = line.slice(6).trim()
          if (raw === '[DONE]') { try { reader.cancel() } catch { /* ignore */ } return out || '__fail__' }
          try {
            const j = JSON.parse(raw)
            if (typeof j.content === 'string') out += j.content
          } catch { /* 忽略半个包 */ }
        }
      }
      return out || '__fail__'
    } catch {
      return '__fail__'
    } finally {
      clearTimeout(timer)
    }
  }


  /* ================= 查看器（全屏播放） ================= */
  const VIEW = {
    list: [] as Photo[], idx: 0,
    playing: false, timer: 0,
    interval: 5000,
    /** 全屏查看（OK 键默认动作）：藏掉右侧操作栏、左下信息、底部胶片条，只留照片 */
    clean: false,
  }

  function openViewer(list: Photo[], idx: number) {
    VIEW.list = list && list.length ? list : DATA.photos
    VIEW.idx = Math.max(0, Math.min(VIEW.list.length - 1, idx))
    VIEW.clean = false
    stopPlay()
    renderViewer()
    go('viewer')
  }

  /* 播放器版式（对着网页版的查看器重做）
     上一版把「页码 + 日期地点」压在左上、把「已暂停 / 每张 2 秒」压在右上、
     把播放条压在画面正下方 —— 三块都盖在照片上，电视上看着很脏。
     现在的分工：
         画面：整屏 contain，什么都不压
         右上：三颗操作（幻灯片 / 间隔 / 喜欢）竖着排在右侧黑边里，常显
         左下：一行照片信息（日期 · 地点 · 尺寸 · 体积 · 第几张），压在画面外的黑边上
         底部：胶片条（保留）
     默认焦点在画面上，按 OK 是「全屏看」，不是播放 —— 这才符合看电视的习惯。 */
  function renderViewer() {
    const host = S.viewer
    if (!host) return
    const p = VIEW.list[VIEW.idx]
    if (!p) { host.innerHTML = '<div class="tv-nodata">没有照片</div>'; return }
    const t = photoTime(p)
    const secs = Math.round(VIEW.interval / 1000)
    const mi = (p as any)?.metadata_info || {}
    const place = placeFull(mi)

    // 文件名多是 hash，放出来只是噪声；换成「尺寸 · 体积」，一眼能看出画质
    const pw = Number((p as any)?.width || 0)
    const ph = Number((p as any)?.height || 0)
    const dim = pw && ph ? `${pw}×${ph}` : ''
    const bySize = Number((p as any)?.size || 0)
    const vol = bySize ? (bySize >= 1048576 ? `${(bySize / 1048576).toFixed(1)} MB` : `${Math.round(bySize / 1024)} KB`) : ''
    const day = t ? dayLabel(t) : ''
    const liked = isLiked(p.id)
    // 机身 / 镜头：电视上放大看片时，「用什么拍的」是有用的信息
    const devTxt = [cleanPlace(mi?.make), cleanPlace(mi?.model)]
      .filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(' ')

    const kind = fileKind(p)
    let h = `<div class="vw${VIEW.clean ? ' clean' : ''}">`
    h += '<div class="frow vstagewrap" data-row="画面" data-default="1"><div class="vstage">'
    if (kind === 'image') {
      h += `<button id="tv-vstage" class="f" data-act="vfull" data-label="全屏查看">` + imgHtml(thumb(p.id, 'medium')) + '</button>'
    } else {
      // 实况照片：静帧上叠一段自动播放的短片（静音循环），和手机相册里一样是「活的」；
      // 视频：先出封面 + 播放键，按 OK 进全屏才开始播（电视外放声音要用户自己决定）。
      h += `<button id="tv-vstage" class="f vmedia ${kind}" data-act="vfull" data-label="全屏查看">` +
        `<img class="vposter" src="${esc(thumb(p.id, 'medium'))}" alt="">` +
        `<video class="vclip" src="${esc(motionUrl(p))}" poster="${esc(thumb(p.id, 'medium'))}" ${kind === 'live_photo' ? 'muted autoplay loop' : 'preload="metadata"'} playsinline></video>` +
        `<em class="vkind">${kind === 'live_photo' ? '<i></i>实况照片' : '视频'}</em>` +
        (kind === 'video' ? '<span class="vplaymark"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M9.2 6.4 18 12l-8.8 5.6z"/></svg></span>' : '') +
        '</button>'
    }
    h += '</div></div>'

    /* 右侧操作栏：直接摊开，5 颗竖排。
       上一版为了「不压照片」收成了一颗「⋯ 操作」，用户说多按一下没必要 —— 黑边够宽就摊开。
       fitViewerBars() 会量出右侧黑边（--rbi），操作栏就摆在那条黑边里；
       放不下时它会主动把画面收窄一点，保证按钮永远落在黑边上。
       遥控器在组内用 ▲▼ 走（data-vlist），◀▶ 仍然是翻照片。 */
    h += '<div class="frow vacts" data-row="操作" data-vlist="1">'
    h += `<button class="vact f${VIEW.playing ? ' on' : ''}" data-act="vplay" data-label="${VIEW.playing ? '暂停' : '播放'}">` +
      (VIEW.playing
        ? '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="5.5" width="3.6" height="13" rx="1.4"/><rect x="13.4" y="5.5" width="3.6" height="13" rx="1.4"/></svg>'
        : '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8.6 5.4 18.6 12 8.6 18.6z"/></svg>') +
      '<b>幻灯片</b></button>'
    h += `<button class="vact f" data-act="vint" data-sec="${secs}" data-label="播放间隔">` +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="7.6"/><path d="M12 8.2V12l2.6 1.9"/></svg>' +
      `<b>${secs}s</b></button>`
    h += `<button class="vact f${liked ? ' on' : ''}" data-act="vlike" data-label="喜欢">` +
      `<svg viewBox="0 0 24 24" fill="${liked ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 19.6s-7.2-4.3-7.2-9.1a4 4 0 0 1 7.2-2.4 4 4 0 0 1 7.2 2.4c0 4.8-7.2 9.1-7.2 9.1z"/></svg>` +
      '<b>喜欢</b></button>'
    /* 只保留三颗：幻灯片 / 间隔 / 喜欢。
       「下载」在电视上没有落盘权限（点了也只能提示去手机上下），「全屏」在照片上按 OK
       本身就能进（没有按钮也一样），摆在黑边里只会让人多点一下 —— 删掉。 */
    h += '</div>'

    /* 照片信息：能放进左侧黑边就竖着排在黑边里（一行一个字段），
       放不进去（照片铺满整屏，或竖图黑边太窄）再退回底部一行。
       具体位置由 fitViewerBars() 算出来的 --lbi / --tbi 决定，见 CSS。 */
    h += '<div class="vinfo">'
    h += `<b>${VIEW.idx + 1}<em> / ${VIEW.list.length}</em></b>`
    h += '<span class="vline"></span>'
    h += `<span class="vtxt">${[day, place].filter(Boolean).map(esc).join('\n') || esc(String(p.filename || ''))}</span>`
    h += `<span class="vmeta">${[(kind === 'live_photo' ? '实况照片' : kind === 'video' ? '视频' : ''), dim, vol, devTxt].filter(Boolean).map(esc).join('\n')}</span>`
    h += '</div>'

    h += '<div class="frow vstrip" data-row="胶片条">'
    const start = Math.max(0, VIEW.idx - 6)
    for (let k = 0; k < 14; k++) {
      const id = start + k
      if (id >= VIEW.list.length) break
      h += `<button class="f${id === VIEW.idx ? ' on' : ''}" data-act="vphoto" data-idx="${id}" data-label="缩略图 ${id + 1}">` +
        imgHtml(thumb(VIEW.list[id].id)) + '</button>'
    }
    h += '</div></div>'
    host.innerHTML = h

    // 实况照片：autoplay 属性在个别电视浏览器上不生效，这里再补一次 play()。
    // 静音 + 没有声音，不需要用户手势；真播不出来也不弹提示（封面照照样能看）。
    if (kind === 'live_photo') {
      const lv = host.querySelector('.vmedia.live_photo video') as HTMLVideoElement | null
      if (lv) {
        lv.muted = true
        lv.play().catch(() => { /* 静默失败，保留封面 */ })
      }
    }
    // 全屏状态下一张张翻页时，翻到视频就直接播（不然全屏里只有一张静止封面）
    if (VIEW.clean && kind === 'video') {
      const vv = host.querySelector('.vmedia.video video') as HTMLVideoElement | null
      const bx = host.querySelector('.vmedia.video') as HTMLElement | null
      if (vv) { if (vv.muted) vv.muted = false; playVideo(vv, bx) }
    }
    void ensureViewMeta(p)
    /* 先用照片接口自带的 width/height 同步算一遍黑边（赶在首次绘制之前）。
       这样信息栏/操作栏一出现就是最终位置，不会再「先底部一行、再跳左侧竖排」。 */
    const dims = { w: Number(p.width) || 0, h: Number(p.height) || 0 }
    fitViewerBars(dims)
    // 缩略图还没解码完时 naturalWidth 是 0，load 之后再量一次（结果应和上面一致）
    const im = host.querySelector<HTMLImageElement>('.vstage img')
    if (im) {
      if (im.complete && im.naturalWidth) fitViewerBars()
      else im.addEventListener('load', () => fitViewerBars(), { once: true })
    }
    const vd = host.querySelector<HTMLVideoElement>('.vstage video')
    if (vd) vd.addEventListener('loadedmetadata', () => fitViewerBars(), { once: true })
    window.setTimeout(() => { if (curName() === 'viewer') fitViewerBars(dims) }, 260)
    // 兜底：极端情况下图一直解不出来，也别让信息栏永远隐形
    window.setTimeout(() => {
      if (curName() !== 'viewer') return
      const vw = S.viewer?.querySelector('.vw')
      if (!vw || vw.classList.contains('barsready')) return
      fitViewerBars(dims)
      if (!vw.classList.contains('barsready')) vw.classList.add('barsready')
    }, 900)
  }

  /* ---- 让操作栏和信息条永远不压画面 ----
     画面是 object-fit:contain，照片没铺满的地方就是纯黑边。这里量出四条黑边的大小，
     写进 CSS 变量，操作栏和信息条按变量摆放：
       --lbi 左边黑边宽度   --rbi 右边黑边宽度（不够宽时主动让出来）   --tbi 上下黑边高度
     黑边够宽就把信息竖排在左侧黑边里、操作竖排在右侧黑边里。
     照片正好铺满宽度（16:9 那种）时没有黑边，就把画面往左收一点点，硬留一条 ——
     宁可画面小一点，也不让按钮压在照片上。 */
  function fitViewerBars(fallback?: { w: number; h: number }) {
    const w = S.viewer?.querySelector<HTMLElement>('.vw')
    if (!w) return
    const stage = w.querySelector<HTMLElement>('.vstage')
    const media = stage?.querySelector<HTMLImageElement | HTMLVideoElement>('img, video')
    if (!stage || !media) return
    // 上一次为了让出操作栏加的右内边距，量之前必须先撤掉，否则会越量越窄
    stage.style.paddingRight = '0px'
    const W = stage.clientWidth
    const H = stage.clientHeight
    /* 图片没解码完时 naturalWidth 是 0。以前这时候直接 return，信息栏先按「底部一行」
       排一遍，等图片 load 再改成「左侧竖排」—— 用户看到的就是「先旧样式、不到一秒变新样式」。
       这里允许传照片自带的宽高，第一次就能算对，不会再跳。 */
    const nw = (media instanceof HTMLImageElement ? media.naturalWidth : media.videoWidth) || fallback?.w || 0
    const nh = (media instanceof HTMLImageElement ? media.naturalHeight : media.videoHeight) || fallback?.h || 0
    if (!W || !H || !nw || !nh) return
    const ar = nw / nh
    const br = W / H
    const dw = ar > br ? W : H * ar
    const dh = ar > br ? W / ar : H
    const lbi = Math.max(0, (W - dw) / 2)
    const tbi = Math.max(0, (H - dh) / 2)

    /* 右侧竖排操作栏需要 112px（92px 按钮 + 两侧留白）。
       照片本身的黑边不够宽时，按「缩一点就能刚好留出 112px」解出需要的内边距：
         有黑边 → 缩 2×(112−现有黑边)，画面在剩余宽度里重新居中，右边正好 112
         满宽   → 直接缩 112，整个画面左移，右边留一条干净的栏 */
    const RAIL = 112
    const pad = lbi >= RAIL ? 0 : Math.max(0, Math.min(RAIL, 2 * RAIL - W + dw))
    if (pad > 0) stage.style.paddingRight = `${pad}px`

    w.style.setProperty('--lbi', `${lbi.toFixed(1)}px`)
    w.style.setProperty('--rbi', `${(lbi + pad).toFixed(1)}px`)
    w.style.setProperty('--tbi', `${tbi.toFixed(1)}px`)
    /* 148px：竖排信息栏（页码 / 日期地点 / 参数）需要这么宽才不至于挤成两行字 */
    w.classList.toggle('lbinfo', lbi >= 148)
    // 布局算准了才让信息栏/操作栏显形，避免先闪一下错误排布
    w.classList.add('barsready')
  }

  /* 列表接口不带 metadata，所以从相册 / 记忆 / 时间轴直接进播放器时经常没有地点，
     左下角就只剩「日期 尺寸 体积」——用户看到的就是「位置信息被删了」。
     这里按 id 补一次 detail，回来只改那一行文字，不重绘画面（焦点和全屏状态都不丢）。 */
  const VIEW_META = new Set<string>()
  async function ensureViewMeta(p: Photo) {
    const mi = (p as any)?.metadata_info
    if (mi && (mi.city || mi.district || mi.province)) return
    const id = String(p?.id || '')
    if (!id || VIEW_META.has(id)) return
    VIEW_META.add(id)
    try {
      const rows = await albumService.getAllPhotosDetail(0, 1, { ids: [id] })
      const d = rows && rows[0]
      if (!d || !d.metadata_info) return
      ;(p as any).metadata_info = d.metadata_info
      // 用户可能已经翻到别的照片了，别把别人的地点写上去
      if (VIEW.list[VIEW.idx]?.id !== p.id) return
      const txt = S.viewer?.querySelector<HTMLElement>('.vinfo .vtxt')
      if (!txt) return
      const t2 = photoTime(p)
      const line = [t2 ? dayLabel(t2) : '', placeFull(d.metadata_info)].filter(Boolean).join(' · ')
      if (line) txt.textContent = line
    } catch { /* 补不上就保持原样 */ }
  }

  /* ---- 喜欢（本地记，不上传，不改服务器上的任何数据） ---- */
  function likedSet(): Set<string> {
    try { return new Set(JSON.parse(localStorage.getItem('trailsnap.tv.liked') || '[]')) } catch { return new Set() }
  }
  function isLiked(id: string) { return likedSet().has(id) }
  function toggleLike(id: string) {
    const s = likedSet()
    if (s.has(id)) s.delete(id); else s.add(id)
    try { localStorage.setItem('trailsnap.tv.liked', JSON.stringify(Array.from(s))) } catch { /* 忽略 */ }
    return s.has(id)
  }

  /** 播一个 <video>：出错要分开说，别把「浏览器不让自动播」说成「格式不支持」。
   *  Android WebView 里我们已经把 mediaPlaybackRequiresUserGesture 关掉了，
   *  但部分 ROM 的电视浏览器仍然会拦，这时退一步静音播（静音一定放得出来）。 */
  function playVideo(v: HTMLVideoElement, box?: HTMLElement | null) {
    const on = () => box?.classList.add('playing')
    v.play().then(on).catch((err: any) => {
      if (err && err.name === 'NotAllowedError') {
        v.muted = true
        v.play().then(() => { on(); say('电视不让直接出声，先静音播放', 2200) })
          .catch(() => say('这台电视不允许自动播放，按 OK 键试试', 2600, true))
      } else {
        say('这个视频没法在电视上播放', 2400, true)
      }
    })
  }

  /* ---- 全屏查看 ---- */
  /** OK 键默认动作。只切一个 class，不重绘 —— 画面不会闪，焦点也不会丢。 */
  function toggleClean(on?: boolean) {
    VIEW.clean = typeof on === 'boolean' ? on : !VIEW.clean
    const w = S.viewer?.querySelector('.vw') as HTMLElement | null
    if (w) w.classList.toggle('clean', VIEW.clean)
    // 视频：全屏才开始播（封面阶段一直被 video 的黑色底盖着，看不见画面）
    const box = S.viewer?.querySelector('.vmedia.video') as HTMLElement | null
    const v = box?.querySelector('video') as HTMLVideoElement | null
    if (box && v) {
      if (VIEW.clean) {
        if (v.muted) v.muted = false
        playVideo(v, box)
      } else {
        v.pause()
        v.currentTime = 0
        box.classList.remove('playing')
      }
    }
    if (VIEW.clean) say('全屏查看 · 按返回键回到预览', 2200)
  }

  /** 离开播放器时把视频停掉：电视上声音不会跟着页面一起消失 */
  function stopMedia() {
    S.viewer?.querySelectorAll('video').forEach(v => {
      try { v.pause() } catch { /* 忽略 */ }
    })
  }


  function viewerStep(dir: number) {
    const n = VIEW.idx + dir
    if (n < 0 || n >= VIEW.list.length) {
      if (VIEW.playing) { VIEW.idx = 0; renderViewer(); focusEl = q('#tv-vstage'); ensure(); return }
      return
    }
    VIEW.idx = n
    renderViewer()
    focusEl = q('#tv-vstage')
    ensure()
  }

  function togglePlay() {
    if (VIEW.playing) { stopPlay(); return }
    if (VIEW.list.length < 2) { say('只有一张照片，没法播放', 2200); return }
    VIEW.playing = true
    root.classList.add('playing')
    clearInterval(VIEW.timer)
    VIEW.timer = window.setInterval(() => viewerStep(1), VIEW.interval)
    renderViewer()
    focusEl = q('#tv-vstage')
    ensure()
    say(`播放中 · 每 ${Math.round(VIEW.interval / 1000)} 秒一张 · 按返回退出`, 3000)
  }

  function stopPlay() {
    const was = VIEW.playing
    VIEW.playing = false
    clearInterval(VIEW.timer)
    VIEW.timer = 0
    root.classList.remove('playing')
    if (was && curName() === 'viewer') {
      renderViewer()
      focusEl = q('#tv-vstage')
      ensure()
    }
  }

  function setIntervalSec(s: number) {
    VIEW.interval = s * 1000
    savePrefs()
    if (VIEW.playing) {
      clearInterval(VIEW.timer)
      VIEW.timer = window.setInterval(() => viewerStep(1), VIEW.interval)
    }
    renderViewer()
    ensure()
    say(`每张停留 ${s} 秒`)
  }

  /* ================= 激活 ================= */
  function locate(el: HTMLElement) {
    ensure()
    for (let i = 0; i < groups.length; i++) {
      const j = groups[i].indexOf(el)
      if (j >= 0) { gi = i; ci = j; paint(); savePos(); return }
    }
  }

  function activate() {
    ensure()
    const el = groups[gi] && groups[gi][ci]
    if (!el) return
    const act = el.getAttribute('data-act')

    switch (act) {
      case 'calstep': {
        const g = el.getAttribute('data-group') as 'heatyear' | 'heatmonth'
        FP.calPick = FP.calPick === g ? '' : g
        renderFootprint()
        ensure()
        // 展开就落到列表里当前那一项，收起就回到步进器
        const to = FP.calPick
          ? S.footprint?.querySelector<HTMLElement>(`.calpick [data-act="pick"][data-group="${g}"].on`) ||
            S.footprint?.querySelector<HTMLElement>(`.calpick [data-act="pick"]`)
          : S.footprint?.querySelector<HTMLElement>(`[data-act="calstep"][data-group="${g}"]`)
        if (to) locate(to)
        break
      }
      case 'pick':
        pick(el)
        break
      case 'open': {
        const page = el.getAttribute('data-page') as ScreenName
        closeDock(false)
        if (page === 'photos') void enterPhotos()
        else if (page === 'albums') { renderAlbums(); go('albums') }
        else if (page === 'persons') { PPL.tab = 'solo'; renderPersons(); go('persons') }
        else if (page === 'cats') { CATS.group = ''; renderCats(); go('cats') }
        else if (page === 'memories') void enterMemories()
        else if (page === 'footprint') void enterFootprint()
        else if (page === 'search') { renderSearch(); go('search') }
        break
      }
      case 'album': void openCollection({ kind: 'album', key: el.getAttribute('data-album') || '', title: el.getAttribute('data-label') || '相册' }); break
      case 'cat': void openCollection({ kind: 'cat', key: el.getAttribute('data-cat') || '', title: el.getAttribute('data-label') || '分类' }); break
      case 'catgroup': {
        CATS.group = el.getAttribute('data-group') || ''
        renderCats()
        if (curName() !== 'cats') go('cats')
        ensure()
        break
      }
      case 'person': void openCollection({ kind: 'person', key: el.getAttribute('data-person') || '', title: el.getAttribute('data-label') || '人物' }); break
      case 'place':
        void openCollection({
          kind: 'place',
          key: el.getAttribute('data-place') || '',
          title: el.getAttribute('data-label') || '地点',
          level: (el.getAttribute('data-level') || 'city') as PlaceLevel,
          sceneId: el.getAttribute('data-scene') || '',
        })
        break
      case 'group':
        void openCollection({ kind: 'group', key: el.getAttribute('data-key') || '', title: el.getAttribute('data-names') || '合影' })
        break
      case 'memory': void openMemory(el.getAttribute('data-mem') || ''); break
      case 'year': {
        const y = el.getAttribute('data-year') || ''
        void openCollection({ kind: 'year', key: y, title: `${y} 年` })
        break
      }
      case 'ppltab': switchPplTab((el.getAttribute('data-tab') || 'solo') as 'solo' | 'group'); break
      case 'memtab': switchMemTab((el.getAttribute('data-tab') || 'confirmed') as 'confirmed' | 'candidate'); break
      case 'wallmore': {
        // 记下这一批的起点，加载完把焦点落到新照片的第一张上，
        // 否则重画之后焦点留在已经被替换掉的按钮上，遥控器就没反应了
        if (WALL.loadingMore) break
        const from = WALL.list.length
        void loadMoreWall().then(() => {
          const first = curScreen()?.querySelector<HTMLElement>(`[data-act="photo"][data-idx="${from}"]`)
          if (first) locate(first)
        })
        break
      }
      case 'filter':
        if (FILT.open && FILT.mode === 'filter') closeInline()
        else void openInline('filter')
        break
      case 'sort':
        if (FILT.open && FILT.mode === 'sort') closeInline()
        else void openInline('sort')
        break
      case 'ipmode':
        FILT.mode = (el.getAttribute('data-mode') || 'filter') as 'filter' | 'sort'
        refreshPage()
        focusInPanel(`[data-act="ipmode"][data-mode="${FILT.mode}"]`)
        break
      case 'ipgroup':
        FILT.group = el.getAttribute('data-g') || 'years'
        refreshPage()
        focusInPanel(`[data-act="ipgroup"][data-g="${FILT.group}"]`)
        break
      case 'ipdone':
        closeInline()
        break
      case 'ipclear':
        clearFilters(FILT.draft)
        FILT.count = 0
        refreshPage()
        focusInPanel('[data-act="ipdone"]')
        void ipApply()
        say('已清除全部条件')
        break
      case 'ipsort': {
        const v = el.getAttribute('data-sort') || 'photo_time'
        FILT.sort = v
        FILT.dir = v === 'filename' ? 'asc' : 'desc'
        markOneIn(el.closest('.ipvals') as HTMLElement | null, el)
        void ipApply()
        say(`排序：${sortLabel(FILT.sort, FILT.dir)}`)
        break
      }
      case 'ipdir': {
        const d = el.getAttribute('data-dir') || 'desc'
        FILT.dir = d
        markOneIn(el.closest('.ipvals') as HTMLElement | null, el)
        void ipApply()
        break
      }
      case 'fpbar': {
        // 统计页的柱子：按年 → 切回网格看那年去了哪；按月 → 直接进这个月的照片
        const mode = el.getAttribute('data-mode') || 'year'
        const key = el.getAttribute('data-key') || ''
        if (!key) break
        if (mode === 'month') {
          const m = Number(key)
          if (!m) break
          const y = fpPrimaryYear() || FP.heatYear || new Date().getFullYear()
          void openCollection({ kind: 'month', key: `${y}-${String(m).padStart(2, '0')}`, title: `${y} 年 ${m} 月` })
          break
        }
        const y = Number(key)
        if (!y) break
        if (FP.yearsSel.length === 1 && FP.yearsSel[0] === y && FP.view === 'grid') { say(`已经在看 ${y} 年`); break }
        reloadFp(`[data-act="fpyear"][data-val="${y}"]`, () => {
          FP.yearsSel = [y]
          FP.view = 'grid'
        })
        break
      }
      case 'calday': {
        const ds = el.getAttribute('data-date') || ''
        if (!ds) break
        const [yy, mm, dd] = ds.split('-').map(x => Number(x))
        void openCollection({ kind: 'date', key: ds, title: `${yy} 年 ${mm} 月 ${dd} 日` })
        break
      }
      case 'fpball': {
        const kind = (el.getAttribute('data-all') || 'rev') as 'rev' | 'rec'
        FP.all = kind
        renderFootprint()
        if (curName() === 'footprint') {
          const sc = S.footprint?.querySelector<HTMLElement>('.pscroll')
          if (sc) sc.scrollTop = 0
          ensure()
          if (groups.length) { gi = 0; ci = 0; paint(); savePos() }
        }
        break
      }
      case 'ppplace': {
        const pid = el.getAttribute('data-person') || ''
        const pname = el.getAttribute('data-pname') || '人物'
        const place = el.getAttribute('data-place') || ''
        if (!pid || !place) break
        /* place_key 一定要带上：没有它服务器只按「区县名」匹配，同名区县会串，
           而且「这个人到底在青岛哪几个区」也说不清 —— 用户反馈的
           「青岛 294 张点进去全是别处照片」就是这里没带 key。 */
        void openCollection({
          kind: 'pp', key: pid, title: `${pname} · ${place}`,
          level: (el.getAttribute('data-level') || 'district') as PlaceLevel,
          sceneId: el.getAttribute('data-place-scene') || '',
          ppPlace: place,
          placeKey: el.getAttribute('data-key') || '',
        })
        break
      }
      case 'fpyearpop': {
        FP.yearOpen = !FP.yearOpen
        renderFootprint()
        ensure()
        // 展开就把焦点送到当前选中的那一年，收起就回到这颗按钮上
        const to = FP.yearOpen
          ? (S.footprint?.querySelector<HTMLElement>('.yplist .yritem.on') ||
             S.footprint?.querySelector<HTMLElement>('.yplist .yritem'))
          : S.footprint?.querySelector<HTMLElement>('[data-act="fpyearpop"]')
        if (to) locate(to)
        break
      }
      case 'fplevel': {
        const lv = (el.getAttribute('data-tab') || 'city') as PlaceLevel
        if (!LEVELS.some(l => l[0] === lv) || FP.level === lv) {
          // 重复点当前层级：只把焦点留在原地，不重查
          if (FP.level === lv) say(`已经在「${el.getAttribute('data-label') || lv}」`)
          break
        }
        reloadFp(`[data-act="fplevel"][data-tab="${lv}"]`, () => { FP.level = lv })
        break
      }
      case 'closemodal': closeModal(); break
      case 'clearwall': {
        const f = curName() === 'albumdetail' ? COLLF : WALL
        clearFilters(f.filters)
        f.sort = 'photo_time'
        f.dir = 'desc'
        if (curName() === 'albumdetail') {
          void (async () => {
            COLL.photos = []
            renderCollection('正在重新查询…')
            COLL.photos = await loadCollection(COLL.kind, COLL.key)
            renderCollection()
            if (curName() === 'albumdetail') { ensure() }
          })()
        } else {
          void (async () => {
            WALL.loaded = false
            renderPhotos()
            await loadWall()
            if (curName() === 'photos') { renderPhotos(); ensure() }
          })()
        }
        break
      }
      case 'photo': {
        const idx = parseInt(el.getAttribute('data-idx') || '0', 10) || 0
        const page = curName()
        if (page === 'albumdetail') openViewer(COLL.photos, idx)
        else if (page === 'search') openViewer(SEARCH_RESULT, idx)
        else if (page === 'home') openViewer(DATA.photos, idx)
        else openViewer(WALL.list, idx)
        break
      }
      case 'hero':
        openViewer(OTD.length ? OTD : DATA.photos, OTD.length ? Math.min(HERO.i, OTD.length - 1) : 0)
        break
      case 'otdyear':
        openViewer(OTD, parseInt(el.getAttribute('data-idx') || '0', 10) || 0)
        break
      case 'collmore': void loadMoreColl(); break
      case 'vphoto': openViewer(VIEW.list, parseInt(el.getAttribute('data-idx') || '0', 10) || 0); break
      case 'vplay': togglePlay(); break
      case 'vfull': toggleClean(); break
      case 'vlike': {
        const p = VIEW.list[VIEW.idx]
        if (!p) break
        const on = toggleLike(p.id)
        renderViewer()
        ensure()
        say(on ? '已标记喜欢（只记在本机）' : '已取消喜欢')
        break
      }
      // 间隔：按一次跳到下一个档位。原来是一排 5 颗小胶囊，遥控器要点 3 次才换得动，
      // 现在一颗按钮循环 2 → 3 → 5 → 8 → 12 秒，按一次换一档，按钮上直接写当前秒数。
      case 'vint': {
        const IVS = [2, 3, 5, 8, 12]
        const cur = Math.round(VIEW.interval / 1000)
        const i = IVS.indexOf(cur)
        setIntervalSec(IVS[(i + 1) % IVS.length] || IVS[0])
        break
      }
      case 'edit': {
        const k = el.getAttribute('data-k') || ''
        const input = el.querySelector('input.tin') as HTMLInputElement | null
        if (tvNative()?.beginInput) {
          askIme(k)
        } else if (input) {
          input.focus()
          try { const n = input.value.length; input.setSelectionRange(n, n) } catch { /* ignore */ }
          say('浏览器里直接打字，回车搜索', 2200)
        } else {
          askIme(k)
        }
        break
      }
      case 'sgo': void runSearch(SEARCH_Q); break
      case 'quick': void runSearch(el.getAttribute('data-msg') || ''); break
      case 'scan': void scanServers(); break
      case 'useserver': useServer(el.getAttribute('data-url') || ''); break
      case 'login': void doLogin(); break
      case 'logout': doLogout(); break
      case 'forget': forgetCred(); break
      case 'forgetall': doLogout(); forgetCred(); break
      default: say(el.getAttribute('data-msg') || '这个功能暂时没有')
    }
  }

  function pick(el: HTMLElement) {
    const group = el.getAttribute('data-group') || ''
    const val = el.getAttribute('data-val') || ''

    // 照片墙的「日 / 月 / 年」：纯本地重排
    if (group === 'view') {
      WALL.view = val as 'day' | 'month' | 'year'
      el.closest('.chips')?.querySelectorAll<HTMLElement>('.chip').forEach(c => {
        c.classList.toggle('on', c === el)
        const ck = c.querySelector('.ck')
        if (c === el && !ck) c.insertAdjacentHTML('beforeend', '<span class="ck">✓</span>')
        if (c !== el && ck) ck.remove()
      })
      const grid = q('#tv-ph-grid')
      if (grid) grid.innerHTML = photoGrid()
      refreshDayPlaces('tv-ph-grid', WALL.list, WALL.view)
      ensure()
      paint()
      say(`已切换：${el.getAttribute('data-label') || ''}`)
      return
    }

    // 格子大小：小 / 中 / 大（只改列数和行高，不重新请求）
    if (group === 'size') {
      WALL.size = (val === 's' || val === 'l') ? val : 'm'
      el.closest('.chips')?.querySelectorAll<HTMLElement>('.chip').forEach(c => {
        c.classList.toggle('on', c === el)
        const ck = c.querySelector('.ck')
        if (c === el && !ck) c.insertAdjacentHTML('beforeend', '<span class="ck">✓</span>')
        if (c !== el && ck) ck.remove()
      })
      const grid = q('#tv-ph-grid')
      if (grid) grid.innerHTML = photoGrid()
      refreshDayPlaces('tv-ph-grid', WALL.list, WALL.view)
      ensure()
      paint()
      return
    }

    // 足迹：视图 / 排序 / 年份（层级走 data-act="fplevel"，在 activate 里）
    if (group === 'fpview' || group === 'fpsort' || group === 'fpyear') {
      if (group === 'fpyear') {
        /* 勾完不收起下拉，焦点就停在这一项上 —— 用户可能要连着勾好几年，
           以前按完 OK 焦点跳回「拍摄年份」按钮，想再勾一个得重新按几下方向键。
           「全部时间」= 清空选择；再点已勾中的年份 = 取消勾选。 */
        reloadFp(`[data-act="pick"][data-group="fpyear"][data-val="${val}"]`, () => {
          if (val === 'all') FP.yearsSel = []
          else {
            const y = Number(val)
            const i = FP.yearsSel.indexOf(y)
            if (i >= 0) FP.yearsSel.splice(i, 1)
            else FP.yearsSel.push(y)
          }
        })
        return
      }
      reloadFp(`[data-act="pick"][data-group="${group}"][data-val="${val}"]`, () => {
        if (group === 'fpview') { FP.view = val as FpView; FP.yearOpen = false }
        else FP.sort = (val === 'name' || val === 'recent') ? val : 'photos'
      })
      return
    }

    // 统计页：趋势的两个查询条件 / 拍摄日历的年月
    if (group === 'trendmode' || group === 'trendfield') {
      if (group === 'trendmode') FP.trendMode = val === 'month' ? 'month' : 'year'
      else FP.trendField = val === 'days' ? 'days' : 'photos'
      renderFootprint()
      ensure()
      const hit = S.footprint?.querySelector<HTMLElement>(`[data-act="pick"][data-group="${group}"][data-val="${val}"]`)
      if (hit) locate(hit)
      return
    }

    if (group === 'heatyear' || group === 'heatmonth') {
      if (group === 'heatyear') {
        const y = Number(val)
        if (y && y !== FP.heatYear) { FP.heatYear = y; FP.heatMonthYear = 0 }
      } else {
        const m = Number(val)
        if (m) FP.heatMonth = m
      }
      FP.calPick = ''
      renderFootprint()
      ensure()
      // 从全列表勾完回到步进器（焦点不再去找已经被收起的浮层条目）
      const hit = S.footprint?.querySelector<HTMLElement>(`[data-act="calstep"][data-group="${group}"]`)
      if (hit) locate(hit)
      say(group === 'heatyear' ? `拍摄日历：${FP.heatYear} 年` : `拍摄日历：${FP.heatMonth} 月`)
      return
    }

    if (group === 'smode') {
      SEARCH_MODE = val === 'ai' ? 'ai' : 'semantic'
      renderSearch()
      ensure()
      locate(S.search?.querySelector<HTMLElement>(`[data-act="pick"][data-group="smode"][data-val="${val}"]`) as HTMLElement)
      return
    }

    // 筛选条件：多选，原地切换这颗 chip，然后即时查一次
    if (group === 'years' || group === 'file_types' || group === 'cities' || group === 'people'
      || group === 'categories' || group === 'image_types' || group === 'makes' || group === 'models'
      || group === 'districts' || group === 'months' || group === 'days') {
      const key = group as keyof FilterState
      const raw: string | number = (NUM_GROUPS as readonly string[]).includes(group) ? Number(val) : val
      toggleFilter(key, raw)
      const on = hasIn(key, raw)
      el.classList.toggle('on', on)
      const ck = el.querySelector('.ck')
      if (on && !ck) el.insertAdjacentHTML('beforeend', '<span class="ck">✓</span>')
      if (!on && ck) ck.remove()
      // 分组上的「N 项」跟着变（面板里的 ipg 按钮）
      const cnt = (FILT.draft as any)[key].length
      const rail = panelEl()?.querySelector<HTMLElement>(`[data-act="ipgroup"][data-g="${key}"]`)
      if (rail) {
        const em = rail.querySelector('em')
        if (cnt && em) em.textContent = String(cnt)
        else if (cnt && !em) rail.insertAdjacentHTML('beforeend', `<em>${cnt}</em>`)
        else if (!cnt && em) em.remove()
      }
      // 顶部「已选 N 个 / 清除 N / 匹配 X 张」跟着变（按钮常驻，不动 DOM 结构）
      const total = activeOf(FILT.draft)
      const note = panelEl()?.querySelector('.ipnote')
      if (note) note.textContent = total ? `已选 ${total} 个 · 勾一下就生效` : '勾选即时生效，照片会跟着变'
      const clr = panelEl()?.querySelector<HTMLElement>('[data-act="ipclear"]')
      if (clr) {
        clr.textContent = `清除 ${total}`
        clr.setAttribute('data-label', '清除全部')
      } else if (total && FILT.mode === 'filter') {
        const bar = panelEl()?.querySelector('.ipbar')
        const done = bar?.querySelector('[data-act="ipdone"]')
        done?.insertAdjacentHTML('beforebegin', '<button class="ipbtn f" data-act="ipclear" data-label="清除全部">清除 ' + total + '</button>')
      }
      ipSchedule()
      // 年 / 月 / 日 是级联的：选了年份才会冒出「月份」，选了年月才会冒出「日期」。
      // 所以这三组勾完必须重算一次分组，否则用户永远看不到下一级条件。
      if (group === 'years' || group === 'months' || group === 'days') void rebuildFilterGroups()
      say(on ? `已加入：${el.getAttribute('data-label') || ''}` : `已取消：${el.getAttribute('data-label') || ''}`)
      return
    }
  }

  /* ================= 事件 ================= */
  /** 焦点在右上操作组里时，◀▶ 应该在组内横移，而不是直接翻照片。
   *  （旧的左下播放条已经并进右上角，这里跟着改名；组名仍是「操作」。） */
  function inPlaybar() {
    const el = groups[gi] && groups[gi][ci]
    return !!el?.closest('.vacts')
  }

  /* ---- 返回键回顶部 ----
     电视遥控器没有 Home 键，长页面（统计页、照片墙）翻到下面想回顶只能一路按 ▲。
     上一版做的是「连按两次 ▲」，实测手感很差（容易和「上一条」打架），已删掉。
     现在的约定：**往下翻过一屏半以后，返回键先回顶部，再按一次才真的退回上一级**。
     短页面（没翻多远）返回键行为完全不变，不会多出一次「莫名其妙回到顶部」。 */
  const BACK_TOP_MIN = 900
  function backTopTarget(): HTMLElement | null {
    const name = curName()
    if (name === 'home' || name === 'login' || name === 'viewer') return null
    const sc = curScreen()?.querySelector<HTMLElement>('.pscroll')
    if (!sc || sc.scrollTop < BACK_TOP_MIN) return null
    return sc
  }
  function jumpTop(sc: HTMLElement) {
    if (dockOpen()) closeDock(false)
    // 电视上 behavior:'smooth' 是逐帧改 scrollTop，弱 GPU 会卡成「慢慢爬」；
    // 这里直接跳顶，再用一次 paint 落焦点，手感更跟手。
    sc.scrollTop = 0
    ensure()
    if (groups.length) { gi = 0; ci = 0; paint(); savePos() }
    say('已回到顶部 · 再按返回退出', 1800)
  }

  /* ---- 菜单键 ----
     电视遥控器只有「方向 / OK / 返回 / 菜单」这几类键，菜单键不能空着（老版本按了没反应）。
     约定：任何页面按菜单键都必有反应，且都能用返回键退回原处。
       弹层开着   → 关弹层（等同返回第一层，不会一路退回上一级）
     顶部条开着 → 收起顶部条，焦点回原位
       播放器里 → 先叫回界面（全屏时），再把焦点落在右上操作条
       其他页面 → 呼出顶部快捷条（搜索 / 退出登录）
     另外把「播放/暂停」媒体键也接上：电视遥控器上一般有这颗键，
     播放器里按它就是播放/暂停当前视频，其他页面忽略（不抢焦点）。 */
  function openMenu() {
    if (modalOpen()) { closeModal(); return }
    if (FILT.open) { closeInline(); return }
    if (dockOpen()) { closeDock(true); return }
    if (curName() === 'login') { say('请先登录账号', 1600); return }
    if (curName() === 'viewer') {
      if (VIEW.clean) toggleClean(false)
      // 菜单键直接把焦点送到右侧操作栏第一颗
      const act = curScreen()?.querySelector<HTMLElement>('.vacts .vact')
      if (act) {
        ensure()
        const i = groups.findIndex(g => g.indexOf(act) >= 0)
        if (i >= 0) { gi = i; ci = groups[i].indexOf(act); paint(); savePos() }
      }
      say('菜单 · 焦点在右侧操作栏', 1500)
      return
    }
    openDock(true)
  }

  /** 媒体键：只管播放器里的视频，其他页面什么都不做 */
  function mediaToggle() {
    if (curName() !== 'viewer') return false
    const v = S.viewer?.querySelector('video') as HTMLVideoElement | null
    if (!v) { say('这张不是视频', 1400); return true }
    if (v.paused) {
      const box = v.closest('.vmedia') as HTMLElement | null
      playVideo(v, box)
      say('播放', 1000)
    } else {
      v.pause()
      say('暂停', 1000)
    }
    return true
  }

  function onKey(e: KeyboardEvent) {
    const k = e.key
    if (EDIT_FIELD) {
      const ae0 = document.activeElement as HTMLElement | null
      if (!ae0 || ae0.tagName !== 'INPUT') {
        EDIT_FIELD = null
        markEditing(false)
        hideIme()
        if (k === 'Enter' || k === 'Escape') { e.preventDefault(); ensure(); return }
      }
    }
    // 输入框聚焦：按键让给输入法（桌面浏览器里方向键移动光标）
    const ae = document.activeElement as HTMLElement | null
    if (ae && ae.tagName === 'INPUT') {
      if (k === 'Enter') {
        e.preventDefault()
        const v = (ae as HTMLInputElement).value
        ae.blur()
        hideIme()
        if ((ae as HTMLInputElement).classList.contains('live')) void runSearch(v)
        return
      }
      if (k === 'Escape') {
        e.preventDefault()
        ae.blur()
        hideIme()
        return
      }
      if (k === 'ArrowUp' || k === 'ArrowDown') {
        e.preventDefault()
        ae.blur()
        hideIme()
        move(k === 'ArrowUp' ? 'up' : 'down')
        return
      }
      return
    }
    if (q('#tv-exitveil')?.classList.contains('on')) {
      q('#tv-exitveil')?.classList.remove('on')
      e.preventDefault()
      return
    }
    // 全屏查看时：◀ ▶ 直接翻页（全屏看片最常做的就是一张张翻），
    // ▲ ▼ 才把界面叫回来 —— 原来任何方向键都退出全屏，等于全屏里翻不了页。
    if (curName() === 'viewer' && VIEW.clean) {
      if (k === 'ArrowLeft' || k === 'ArrowRight') {
        e.preventDefault()
        viewerStep(k === 'ArrowLeft' ? -1 : 1)
        return
      }
      if (k.startsWith('Arrow')) {
        toggleClean(false)
        e.preventDefault()
        return
      }
    }
    if (k === 'ContextMenu' || k === 'Apps' || k === 'Info') { openMenu(); e.preventDefault(); return }
    if (k === 'MediaPlayPause' || k === 'MediaPlay' || k === 'MediaPause') {
      if (mediaToggle()) { e.preventDefault(); return }
    }
    if (k === 'MediaStop') { stopMedia(); e.preventDefault(); return }
    if (k === 'ArrowUp') { move('up'); e.preventDefault() }
    else if (k === 'ArrowDown') { move('down'); e.preventDefault() }
    else if (k === 'ArrowLeft') {
      if (curName() === 'viewer' && !inPlaybar()) { viewerStep(-1); e.preventDefault(); return }
      move('left'); ipAutoGroup(); e.preventDefault()
    } else if (k === 'ArrowRight') {
      if (curName() === 'viewer' && !inPlaybar()) { viewerStep(1); e.preventDefault(); return }
      move('right'); ipAutoGroup(); e.preventDefault()
    } else if (k === 'Enter' || k === ' ') {
      /* 焦点在分组按钮上按 OK：保持原样的「整页刷新 + 定位」，
         和左右自动展开走的是同一组数据，不会打架。 */
      activate(); e.preventDefault()
    }
    else if (k === 'Escape' || k === 'Backspace') { back(); e.preventDefault() }
  }

  function onClick(e: MouseEvent) {
    const target = e.target as HTMLElement
    if (modalOpen() && !target.closest('#tv-modal')) return
    const el = target.closest('.f') as HTMLElement | null
    if (!el) return
    const scr = el.closest('.screen') as HTMLElement | null
    if (scr && !scr.classList.contains('active')) return
    ensure()
    for (let i = 0; i < groups.length; i++) {
      const j = groups[i].indexOf(el)
      if (j >= 0) { gi = i; ci = j; break }
    }
    paint()
    POS[curName()] = { g: gi, c: ci }
    activate()
  }

  function onFocusIn(e: Event) {
    const el = e.target as HTMLElement
    if (!el || !el.classList || !el.classList.contains('f')) return
    for (let i = 0; i < groups.length; i++) {
      const j = groups[i].indexOf(el)
      if (j >= 0) { gi = i; ci = j; focusEl = el; paint(); return }
    }
  }

  const screensEl = q('#tv-screens')
  const modalEl = q('#tv-modal')
  const exitEl = q('#tv-exitveil')

  document.addEventListener('keydown', onKey)
  screensEl?.addEventListener('click', onClick)
  modalEl?.addEventListener('click', onClick)
  q('#tv-dock')?.addEventListener('click', onClick)
  exitEl?.addEventListener('click', () => exitEl.classList.remove('on'))
  root.addEventListener('focusin', onFocusIn)

  /* ================= 自适应缩放 =================
     版式按 1280×720 画，任何分辨率都靠 transform 等比放大/缩小，
     所以 720p / 1080p / 2K / 4K 走的是同一套代码，不会出现「按比例固定 px 溢出」。 */
  function viewSize() {
    const doc = document.documentElement
    let W = doc.clientWidth || window.innerWidth || 1280
    let H = doc.clientHeight || window.innerHeight || 720
    /* 有些电视 WebView 会先报一个偏大的尺寸（窗口含过扫描区），随后才报真实值；
       visualViewport / innerWidth 通常更贴近肉眼可见的区域，取最小值更安全。 */
    const vv = (window as any).visualViewport
    if (vv && vv.width > 0 && vv.height > 0) {
      W = Math.min(W, Math.round(vv.width))
      H = Math.min(H, Math.round(vv.height))
    }
    if (window.innerWidth > 0 && window.innerWidth < W) W = window.innerWidth
    if (window.innerHeight > 0 && window.innerHeight < H) H = window.innerHeight
    return { W: Math.max(320, W), H: Math.max(240, H) }
  }

  /* 电视过扫描补偿（这是「卡片被切、左侧信息被遮挡」的真正原因）：
     几乎所有电视——尤其是内置 Android 的整机——都会把画面四周裁掉 1%~3%，
     但 WebView 仍按整幅尺寸排版：贴着边缘画的内容就永远看不见。
     这里整幅画布四周各留 2%（TV_SAFE=0.04），内容永远落在可视区内。
     留边颜色和页面底色一致（首页浅灰 / 查看器纯黑），肉眼看不出来。 */
  const TV_SAFE = 0.04

  function fit() {
    const frame = q('.tv-frame') as HTMLElement | null
    if (!frame) return
    const ae = document.activeElement as HTMLElement | null
    if (ae && ae.tagName === 'INPUT') return

    const { W, H } = viewSize()
    const s = Math.min(W / 1280, H / 720) * (1 - TV_SAFE)
    SCALE = s || 1
    // 手写居中：Android WebView 上 place-items + transform-origin:center 会算偏
    const x = Math.round((W - 1280 * s) / 2)
    const y = Math.round((H - 720 * s) / 2)
    frame.style.transform = `translate(${x}px, ${y}px) scale(${s})`
  }
  /* 电视上报视口尺寸经常晚一两拍（尤其 HDMI 切分辨率、开机后系统栏收起），
     多次补算一遍，避免首屏按错尺寸定格。 */
  const fitTimers: number[] = []
  function refit() {
    fit()
    for (const t of fitTimers) window.clearTimeout(t)
    fitTimers.length = 0
    for (const d of [180, 600, 1500, 3000]) fitTimers.push(window.setTimeout(fit, d))
  }
  window.addEventListener('resize', refit)
  window.addEventListener('orientationchange', () => window.setTimeout(fit, 120))
  const vvAny = (window as any).visualViewport
  if (vvAny && vvAny.addEventListener) vvAny.addEventListener('resize', fit)
  document.addEventListener('visibilitychange', fit)
  fit()
  refit()

  /* ================= 启动 ================= */
  VIEW.interval = loadPrefs().interval
  renderLogin()
  stack = ['login']
  show('login')

  // 上次登录的 token 还在，直接进首页；读不到数据再退回登录页
  if (deps.hasSession()) {
    void (async () => {
      await loadCore()
      if (DATA.error) {
        say('登录状态已失效，请重新登录', 3000, true)
        return
      }
      LOGGED = true
      stack = ['home']
      renderHome()
      show('home')
      rememberBg()
      void loadCatCovers()
    })()
  }

  return {
    destroy() {
      document.removeEventListener('keydown', onKey)
      screensEl?.removeEventListener('click', onClick)
      modalEl?.removeEventListener('click', onClick)
      root.removeEventListener('focusin', onFocusIn)
      window.removeEventListener('resize', refit)
      if (vvAny && vvAny.removeEventListener) vvAny.removeEventListener('resize', fit)
      for (const t of fitTimers) window.clearTimeout(t)
      clearTimeout(sayTimer)
      clearTimeout(exitTimer)
      clearTimeout(dockTimer)
      clearInterval(VIEW.timer)
    },
    pressBack() {
      // 输入法开着时，返回键只用来收键盘，不要顺手把页面/应用退掉
      if (EDIT_FIELD) {
        const k = EDIT_FIELD
        EDIT_FIELD = null
        markEditing(false)
        setLoginIme(false)
        hideIme()
        ;(S.search?.querySelector('.sbox') as HTMLElement | null)?.classList.remove('editing')
        ensure()
        if (k === 'query' && SEARCH_Q.trim()) {
          void runSearch(SEARCH_Q)
        } else {
          say('已收起输入法', 1400)
        }
        return
      }
      back()
    },
  }
}
