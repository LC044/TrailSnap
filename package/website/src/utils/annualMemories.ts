import type { AnnualStoryData } from '../types/annualStory';

export function reportSections(story: AnnualStoryData | null) {
  const days = story?.calendar.activeDays ?? 0;
  const months = story?.months.filter(month => month.count > 0).length ?? 0;
  return {
    rhythm: months >= 2,
    calendar: days >= 2,
    persona: days >= 5,
  };
}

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
  if (story.persona?.desc) return story.persona.desc;
  const hourText = story.rhythm.insights[0]?.b || '';
  const lead = `这一年，有 ${story.calendar.activeDays} 天留下了照片。`;
  if (!/^([01]\d|2[0-3]):00$/.test(hourText)) return lead;
  const hour = Number(hourText.slice(0, 2));
  if (hour === 0) return lead + '午夜 0 点到 1 点，照片最多。'
  const period = hour < 6 ? '凌晨' : hour < 12 ? '上午' : hour < 14 ? '中午' : hour < 18 ? '下午' : '晚上';
  return lead + `${period} ${hour % 12 || 12} 点到 ${(hour + 1) % 12 || 12} 点，照片最多。`;
}

export function photoCaption(title: string, desc: string) {
  if (!desc || desc === '没有文字描述') return '';
  return desc.startsWith(title) ? desc.slice(title.length).replace(/^[，。！、：\s]+/, '') : desc;
}


/** Rebuild both views from the original shortlist so swaps and restores are reversible. */
export function selectAnnualPhotos(
  original: AnnualStoryData['photos'],
  feature: AnnualStoryData['photos']['feature'],
  excluded: Set<string>,
) {
  const alternatives = original.gallery.map(item => item.src === feature.src ? {
    ...original.feature, date: original.feature.dateDot.slice(5), dateShort: original.feature.dateDot.slice(5),
    tag: original.feature.note,
  } : item)
  const seen = new Set(excluded)
  seen.add(feature.src)
  const gallery = alternatives.filter(item => {
    if (seen.has(item.src)) return false
    seen.add(item.src)
    return true
  })
  const lightbox = [feature, ...gallery].map(item => ({
    src: item.src, alt: item.alt, title: item.title, desc: item.desc,
    meta: 'dateLine' in item ? item.dateLine : item.dateDot,
  }))
  return { ...original, feature, gallery, lightbox, selectedCount: lightbox.length }
}
