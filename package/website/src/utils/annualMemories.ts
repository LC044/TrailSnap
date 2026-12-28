import type { AnnualStoryData } from '@/types/annualStory';

export function longestPhotoStreak(days: string[]) {
  const sorted = Array.from(new Set(days)).sort();
  let longest = 0;
  let end = 0;
  let run = 0;
  let previous = NaN;
  sorted.forEach((key, index) => {
    const today = Date.parse(key + 'T00:00:00Z');
    run = today - previous === 86400000 ? run + 1 : 1;
    if (run > longest) {
      end = index;
      longest = run;
    }
    previous = today;
  });
  const display = (key?: string) => key?.slice(5).replace('-', '.') || '';
  return { days: longest, start: display(sorted[end + 1 - longest]), end: display(sorted[end]) };
}

export function personaLine(story: AnnualStoryData) {
  const hourText = story.rhythm.insights[0]?.b || '';
  const lead = `这一年，有 ${story.calendar.activeDays} 天留下了照片。`;
  if (!/^([01]\d|2[0-3]):00$/.test(hourText)) return lead;
  const hour = Number(hourText.slice(0, 2));
  const period = hour < 6 ? '凌晨' : hour < 12 ? '上午' : hour < 14 ? '中午' : hour < 18 ? '下午' : '晚上';
  return lead + `${period} ${hour % 12 || 12} 点，是相册里最热闹的时刻。`;
}

export function photoCaption(title: string, desc: string) {
  if (!desc || desc === '没有文字描述') return '';
  return desc.startsWith(title) ? desc.slice(title.length).replace(/^[，。！、：\s]+/, '') : desc;
}
