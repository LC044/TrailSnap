/** Types for the in-app annual album report (`/api/annual-report/story`). */

export interface AnnualStoryMeta {
  year: number;
  generatedAt: string;
  source: string;
  totalPhotosAll: number;
}

export interface AnnualStoryTotals {
  photos: number;
  videos: number;
  cities: number;
  distanceKm: number;
  tickets: number;
  unlocated: number;
  located: number;
  totalPhotosAll: number;
  screenshots: number;
  distanceSource: 'tickets' | 'route' | 'none' | string;
}

export interface AnnualStoryWallItem {
  src: string;
  width: number;
  height: number;
  alt: string;
  date: string;
  dateShort: string;
  dateDot: string;
  no: string;
  sub: string;
  label: string;
  ratio: 'wide' | 'square' | 'portrait' | 'tall' | string;
}

export interface AnnualStoryWall {
  kicker: string;
  total: string;
  count: number;
  sub: string;
  items: AnnualStoryWallItem[];
}

export interface AnnualStoryAsset {
  src: string;
  width: number;
  height: number;
  alt: string;
  date: string;
  dateShort: string;
  dateDot: string;
  dateFull: string;
}

export interface AnnualStoryCover extends AnnualStoryAsset {
  caption: string;
}

export interface AnnualStoryHero {
  volume: string;
  sideNote: string;
  lede: string;
  stageNote: string;
  cover: AnnualStoryCover;
  coverSub: AnnualStoryCover;
}

export interface AnnualStoryStat {
  idx: string;
  label: string;
  value: number;
  display: string;
  unit: string;
  desc: string;
}

export interface AnnualStoryTickerItem {
  value: string;
  label: string;
}

export interface AnnualStoryOverview {
  kicker: string;
  subline: string;
  stamp: string;
  collage: AnnualStoryCover[];
  stats: AnnualStoryStat[];
  ticker: AnnualStoryTickerItem[];
  shutterCount: number;
  shutterUnit: string;
}

export interface AnnualStoryMonth {
  cover?: AnnualStoryAsset | null;
  m: number;
  count: number;
  note: string;
}

export interface AnnualStoryInsight {
  top: string;
  b: string;
  val: string;
  unit: string;
  title: string;
  desc: string;
}

export interface AnnualStoryRhythm {
  peakIdx: number;
  peakMonthName: string;
  peakCount: number;
  peakShare: number;
  aside: string;
  peakLabel: string;
  peakNote: string;
  max: number;
  insights: AnnualStoryInsight[];
}

export interface AnnualStoryColor {
  examples?: AnnualStoryAsset[];
  key: string;
  name: string;
  en: string;
  hex: string;
  fg: string;
  pct: number;
  text: string;
  where: string;
}

export interface AnnualStoryPalette {
  metaRight: string;
  headlineHtml: string;
  aside: string;
  tempChip: { label: string; value: string; note: string };
  colors: AnnualStoryColor[];
}

export interface AnnualStoryCity {
  alternates?: AnnualStoryAsset[];
  lat?: number;
  lng?: number;
  id: string;
  name: string;
  en: string;
  x: number;
  y: number;
  pos: string;
  lx: number;
  ly: number;
  major: boolean;
  photos: number;
  days: number;
  share: number;
  coord: string;
  tags: string[];
  note: string;
  firstDate: string;
  passing: boolean;
  cover?: AnnualStoryAsset | null;
}

export interface AnnualStoryTicket {
  code: string;
  from: string;
  to: string;
  km: number;
  date: string;
}

export interface AnnualStoryCities {
  metaRight: string;
  headlineHtml: string;
  intro: string;
  mapLabel: string;
  mapCoord: string;
  legendText: string;
  list: AnnualStoryCity[];
  defaultId: string;
  route: string[];
  extremes: { label: string; city: string; val: string }[];
  far: { label: string; value: string; sub: string };
  tickets: AnnualStoryTicket[];
}

export interface AnnualStoryFeature {
  id: string;
  src: string;
  width: number;
  height: number;
  alt: string;
  dateDot: string;
  dateFull: string;
  code: string;
  title: string;
  titleHtml: string;
  desc: string;
  captionLeft: string;
  captionRight: string;
  dateLine: string;
  exif: string[];
  foot: string[];
  note: string;
}

export interface AnnualStoryGalleryItem extends AnnualStoryAsset {
  title: string;
  desc: string;
  tag: string;
}

export interface AnnualStoryLightboxItem {
  src: string;
  alt: string;
  title: string;
  desc: string;
  meta: string;
}

export interface AnnualStoryPhotosChapter {
  metaRight: string;
  selectedCount: number;
  feature: AnnualStoryFeature;
  gallery: AnnualStoryGalleryItem[];
  lightbox: AnnualStoryLightboxItem[];
  candidates: AnnualStoryFeature[];
}

export interface AnnualStoryPersona {
  subject?: string;
  nameHtml: string;
  flatName: string;
  en: string;
  desc: string;
  tags: string[];
  serial: string;
  radar: { label: string; value: number }[];
  facts: { value: string; label: string }[];
  keywords: string[];
  quote: string;
  disclaimer: string;
}

export interface AnnualStoryOutro {
  bookends?: AnnualStoryAsset[];
  footNote: string;
  strip: { zh: string; en: string }[];
  shareText: string;
}

export interface AnnualStoryPerson {
  name: string;
  photoCount: number;
  days: number;
  cityCount: number;
  cities: string[];
  topCity: string;
  share: number;
  cover: AnnualStoryAsset;
  gallery: AnnualStoryAsset[];
  lede: string;
  lines: string[];
  quote: string;
}

export interface AnnualStoryData {
  meta: AnnualStoryMeta;
  totals: AnnualStoryTotals;
  wall: AnnualStoryWall;
  hero: AnnualStoryHero;
  overview: AnnualStoryOverview;
  months: AnnualStoryMonth[];
  calendar: { activeDays: number; days: string[]; bestDay: string; bestDayCount: number; frames?: AnnualStoryAsset[] };
  rhythm: AnnualStoryRhythm;
  palette: AnnualStoryPalette;
  cities: AnnualStoryCities;
  photos: AnnualStoryPhotosChapter;
  persona: AnnualStoryPersona;
  person?: AnnualStoryPerson | null;
  companions?: AnnualStoryPerson[];
  outro: AnnualStoryOutro;
}

export interface AnnualStoryWallPayload {
  year: number;
  wall: AnnualStoryWall;
}

export interface AnnualStoryYears {
  years: number[];
  latestYear: number | null;
}

export interface AnnualStoryYearBrief {
  year: number;
  photos: number;
  screenshots: number;
  videos: number;
  activeDays: number;
  cities: number;
  located: number;
  peakMonth: number;
  distanceKm: number;
  keywords: string[];
}

export interface AnnualStoryCompare {
  pairs?: AnnualStoryAsset[][];
  year: number;
  previousYear: number | null;
  current: AnnualStoryYearBrief;
  previous: AnnualStoryYearBrief | null;
  newCities: string[];
  goneCities: string[];
}

export interface AnnualStoryTimelineYear {
  year: number;
  photos: number;
  activeDays: number;
  cities: number;
  distanceKm: number;
  keywords: string[];
  topPhotos: AnnualStoryAsset[];
}

export interface AnnualStoryTimeline {
  revisit?: { days: number; withinMeters: number; city: string; frames: AnnualStoryAsset[] } | null;
  years: AnnualStoryTimelineYear[];
  yearCount: number;
  totalPhotos: number;
  totalActiveDays: number;
  spanDays: number;
  latestYear: number | null;
}