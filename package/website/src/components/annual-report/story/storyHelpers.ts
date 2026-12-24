import { ref, watch, type Ref } from 'vue'
import { toServerUrl } from '@/config/server'

export interface StoryChapterMeta {
  index: number
  id: string
  code: string
  shortTitle: string
  chapterLabel: string
  accentHex: string
}

export const STORY_CHAPTERS: StoryChapterMeta[] = [
  { index: 0, id: 'cover', code: '01', shortTitle: '年度封面', chapterLabel: '年度封面', accentHex: '#E09F5A' },
  { index: 1, id: 'overview', code: '02', shortTitle: '年度总览', chapterLabel: '年度总览', accentHex: '#D98A4E' },
  { index: 2, id: 'bookends', code: '03', shortTitle: '第一张与最近一张', chapterLabel: '一头一尾', accentHex: '#C98A63' },
  { index: 3, id: 'rhythm', code: '04', shortTitle: '全年拍照日历', chapterLabel: '拍照日历', accentHex: '#4E9A78' },
  { index: 4, id: 'circadian', code: '05', shortTitle: '最爱拍照的时间', chapterLabel: '拍照时间', accentHex: '#E29849' },
  { index: 5, id: 'night-dawn', code: '06', shortTitle: '最晚与最早', chapterLabel: '最晚与最早', accentHex: '#6F68B5' },
  { index: 6, id: 'seasons', code: '07', shortTitle: '四季回忆', chapterLabel: '春夏秋冬', accentHex: '#5CA082' },
  { index: 7, id: 'spectrum', code: '08', shortTitle: '年度色彩', chapterLabel: '年度色彩', accentHex: '#5B8EC9' },
  { index: 8, id: 'subjects', code: '09', shortTitle: '常拍的画面', chapterLabel: '常拍画面', accentHex: '#D87A68' },
  { index: 9, id: 'footprints', code: '10', shortTitle: '1–12月足迹回放', chapterLabel: '年度足迹', accentHex: '#D98E48' },
  { index: 10, id: 'farthest', code: '11', shortTitle: '去过最远的地方', chapterLabel: '最远的一站', accentHex: '#4E82C4' },
  { index: 11, id: 'journey', code: '12', shortTitle: '火车与飞机', chapterLabel: '这一年在路上', accentHex: '#3B82F6' },
  { index: 12, id: 'companions', code: '13', shortTitle: '常拍的家人朋友', chapterLabel: '身边的人', accentHex: '#E06D85' },
  { index: 13, id: 'highlights', code: '14', shortTitle: '拍得最多的一天', chapterLabel: '难忘的一天', accentHex: '#D98E48' },
  { index: 14, id: 'craft', code: '15', shortTitle: '年度精选照片', chapterLabel: '年度精选', accentHex: '#B98952' },
  { index: 15, id: 'finale', code: '16', shortTitle: '年度总结与海报', chapterLabel: '年度总结', accentHex: '#E09F5A' },
]

export function resolveStoryMedia(path?: string | null, fallback = '/avatar.png'): string {
  if (!path) return fallback
  if (path.startsWith('http://') || path.startsWith('https://') || path.startsWith('data:')) {
    return path
  }
  if (path === '/avatar.png' || path === '/logo.svg') return path
  return toServerUrl(path)
}

export function formatStorageBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 MB'
  const gb = bytes / (1024 ** 3)
  if (gb >= 1) return `${gb.toFixed(gb >= 10 ? 1 : 2)} GB`
  const mb = bytes / (1024 ** 2)
  return `${Math.max(1, Math.round(mb))} MB`
}

export function formatVideoMinutes(seconds: number): string {
  if (!seconds || seconds <= 0) return '0 分钟'
  if (seconds < 60) return `${Math.round(seconds)} 秒`
  const mins = seconds / 60
  if (mins < 60) return `${mins.toFixed(mins >= 10 ? 0 : 1)} 分钟`
  const hrs = Math.floor(mins / 60)
  const rem = Math.round(mins % 60)
  return rem > 0 ? `${hrs} 小时 ${rem} 分` : `${hrs} 小时`
}

export function maskPersonName(name: string, masked: boolean): string {
  if (!masked || !name) return name
  const chars = Array.from(name.trim())
  if (chars.length <= 1) return 'TA'
  if (chars.length === 2) return `${chars[0]}*`
  return `${chars[0]}${'*'.repeat(chars.length - 2)}${chars[chars.length - 1]}`
}

export function maskCityName(city?: string | null, masked = false): string {
  if (!city) return '某座城市'
  if (!masked) return city
  return '外地城市'
}

const STEMS = ['甲', '乙', '丙', '丁', '戊', '己', '庚', '辛', '壬', '癸']
const BRANCHES = ['子', '丑', '寅', '卯', '辰', '巳', '午', '未', '申', '酉', '戌', '亥']

export function getGanZhiYear(year: number): string {
  const offset = (year - 1984) % 60
  const idx = offset < 0 ? offset + 60 : offset
  return `${STEMS[idx % 10]}${BRANCHES[idx % 12]}`
}

export function formatChineseMonthDay(isoDate?: string | null): string {
  if (!isoDate) return ''
  const parts = isoDate.split(' ')[0].split('-')
  if (parts.length === 3) {
    return `${Number(parts[1])}月${Number(parts[2])}日`
  }
  return isoDate
}

export function isPrivateOrLocalHost(hostname: string): boolean {
  if (!hostname) return true
  const h = hostname.toLowerCase()
  if (h === 'localhost' || h === '127.0.0.1' || h === '::1' || h.endsWith('.local')) return true
  if (/^10\./.test(h) || /^192\.168\./.test(h) || /^172\.(1[6-9]|2\d|3[0-1])\./.test(h)) return true
  return false
}

export function useAnimatedNumber(target: Ref<number>, active: Ref<boolean>, duration = 1200) {
  const display = ref(0)
  let rafId: number | null = null

  function run() {
    if (rafId !== null) cancelAnimationFrame(rafId)
    const endVal = Number(target.value || 0)
    if (typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      display.value = endVal
      return
    }
    const startTime = performance.now()
    const step = (now: number) => {
      const progress = Math.min((now - startTime) / duration, 1)
      const eased = progress === 1 ? 1 : 1 - Math.pow(2, -10 * progress)
      display.value = Math.round(endVal * eased)
      if (progress < 1) {
        rafId = requestAnimationFrame(step)
      }
    }
    rafId = requestAnimationFrame(step)
  }

  watch([active, target], ([isAct]) => {
    if (isAct) run()
  }, { immediate: true })

  return display
}
