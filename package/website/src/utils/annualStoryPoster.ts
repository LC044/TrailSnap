import type { AnnualStoryAsset, AnnualStoryData, AnnualStoryTimeline } from '../types/annualStory';


export type PosterStyleId = 'classic' | 'midnight' | 'gazette' | 'road' | 'frame' | 'wallpaper'
  | 'rail' | 'prints' | 'together' | 'persona' | 'palette' | 'person' | 'cities' | 'years' | 'duet';

export interface PosterOptions {
  timeline?: AnnualStoryTimeline | null;
  ticket?: AnnualStoryData['cities']['tickets'][number];
  prints?: { name: string; cover: AnnualStoryAsset }[];
  portraits?: AnnualStoryAsset[];
  companion?: AnnualStoryData['person'];
  shared?: AnnualStoryAsset;
  pair?: AnnualStoryAsset[];
  showName?: boolean;
  showDetails?: boolean;
  message?: string;
}

export interface PosterStyleMeta {
  name: string;
  title: (year: number) => string;
  blurb: string;
  w: number;
  h: number;
  ratio: string;
}

export const POSTER_STYLES: Record<PosterStyleId, PosterStyleMeta> = {
  classic: {
    name: '经典海报',
    title: (year) => `把 ${year}，<br>装进一张海报`,
    blurb: '把这一年的拍照习惯，收进一张海报。',
    w: 1080, h: 1440, ratio: '3 / 4',
  },
  persona: {
    name: '年度票根', title: () => '把这一年，<br>留在票根上',
    blurb: '用相册里的日期和关键词，做一张年度纪念票。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  palette: {
    name: '年度色卡', title: () => '把这一年，<br>印成一张色卡',
    blurb: '把这一年最常出现的颜色，留成一张色卡。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  rail: {
    name: '纪念车票', title: () => '留住这一趟旅程',
    blurb: '车次、日期和站名默认隐藏。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  prints: {
    name: '城市明信片', title: () => '照片里的城市',
    blurb: '把走过的城市，收进一张明信片。', w: 1080, h: 2160, ratio: '1 / 2',
  },
  together: {
    name: '合照卡片', title: () => '镜头里的我们',
    blurb: '给这张合照写一句话。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  person: {
    name: '个人写真', title: () => '这一年的我',
    blurb: '把不同日子的自己放在一起。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  cities: {
    name: '城市足迹', title: () => '把城市，<br>连成一片星空',
    blurb: '把今年留下照片的城市，连成属于你的星空。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  years: {
    name: '时光轴', title: () => '留住这些年的日子',
    blurb: '每一年一条色带，看这些年的拍照轨迹。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  duet: {
    name: '跨年拼图', title: () => '让两张照片，<br>隔着年月见一面',
    blurb: '把两年的照片放在一起，看看有什么变化。', w: 1080, h: 1350, ratio: '4 / 5',
  },
  midnight: {
    name: '午夜银幕',
    title: () => '把最亮的那一格，<br>放大看看',
    blurb: '用年度照片做主角，留住今年最亮的那一刻。',
    w: 1080, h: 1440, ratio: '3 / 4',
  },
  gazette: {
    name: '数据小报',
    title: (year) => `把 ${year}，<br>做成一份数据小报`,
    blurb: '像一份小报纸，把这一年的照片和故事排在一起。',
    w: 1080, h: 1440, ratio: '3 / 4',
  },
  road: {
    name: '公路胶片',
    title: () => '把旅途，<br>剪成一卷胶片',
    blurb: '把旅途和照片剪成一卷胶片，发给同行的人。',
    w: 1080, h: 1440, ratio: '3 / 4',
  },
  frame: {
    name: '单帧卡片',
    title: () => '一张照片，<br>一句话',
    blurb: '只留一张照片和一句话，像一张画廊卡片。',
    w: 1080, h: 1350, ratio: '4 / 5',
  },
  wallpaper: {
    name: '年度色壁纸',
    title: () => '把今年的颜色，<br>铺满手机屏幕',
    blurb: '把今年的代表色，铺满手机屏幕。',
    w: 1080, h: 1920, ratio: '9 / 16',
  },
};

export type PosterImageLoader = (src: string) => Promise<HTMLImageElement | null>;

const fmt = (n: number) => Number(n).toLocaleString('en-US');
const pad2 = (n: number) => String(n).padStart(2, '0');

function roundedRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

// Fit the same curved rows to the player and the exported print.
export function postcardLayout<T>(cards: T[], w: number, h: number) {
  if (!w || !h || !cards.length) return [];
  let columns = 1, width = 0;
  for (let n = 1; n <= cards.length; n++) {
    const rows = Math.ceil(cards.length / n);
    const size = Math.min(w / (1.2 * n), h / (1.5 * rows + .44));
    if (size > width) {
      columns = n;
      width = size;
    }
  }
  const rows = Math.ceil(cards.length / columns);
  const pitch = Math.min(w / columns, width * 1.28);
  return cards.map((city, i) => {
    const row = Math.floor(i / columns);
    const count = Math.min(columns, cards.length - row * columns);
    const col = i % columns - (count - 1) / 2;
    const edge = 2 * col / Math.max(1, columns - 1);
    return {
      city, width, angle: edge * 6 + Math.sin(i * 7) * 1.2,
      x: w / 2 + col * pitch,
      y: h / 2 + width * (1.5 * (row - (rows - 1) / 2) + .32 * edge ** 2 - (columns > 1 ? .16 : 0)),
    };
  });
}

export function annualExtraStat(data: AnnualStoryData): [string, string] {
  if (data.totals?.tickets) return [fmt(data.totals.tickets), '条铁路行程 · RAIL'];
  if (data.totals?.videos) return [fmt(data.totals.videos), '段视频 · VIDEOS'];
  if (data.totals?.cities && data.calendar?.activeDays) return [fmt(data.calendar.activeDays), '天有照片 · DAYS'];
  return [String(data.months?.filter(month => month.count > 0).length || 1), '个月有照片 · MONTHS'];
}

export async function renderAnnualStoryPoster(
  canvas: HTMLCanvasElement,
  styleId: PosterStyleId,
  D: AnnualStoryData,
  loadImg: PosterImageLoader,
  scale = 1,
  options: PosterOptions = {},
): Promise<void> {
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('无法创建画布');
  const style = POSTER_STYLES[styleId] ? styleId : 'classic';
  const meta = POSTER_STYLES[style];
  const W = meta.w;
  const H = meta.h;
  canvas.width = Math.round(W * scale);
  canvas.height = Math.round(H * scale);
  const year = D.meta.year;
  const nextYear = year + 1;
  const feat = D.photos.feature;
  const title = options.showDetails && feat?.title ? feat.title : '我的年度照片';
  const visibleCities = (D.cities?.list || []).filter(c => c.id !== 'unknown').map((c, i) =>
    options.showDetails ? c : { ...c, name: '城市 ' + (i + 1) });
  const distanceLabel = D.totals?.distanceSource === 'tickets' ? '车票里程' : '城市连线约';
  const routeSummary = D.totals?.distanceKm ? `${distanceLabel} ${fmt(D.totals.distanceKm)} 公里` : '';
  const cityValue = D.totals?.cities || D.calendar?.activeDays;
  const cityLabel = D.totals?.cities ? '座城市 · CITIES' : '天有照片 · DAYS';
  const kmValue = D.totals?.distanceKm ? fmt(D.totals.distanceKm) : (D.rhythm?.peakMonthName || '');
  const kmLabel = D.totals?.distanceKm ? distanceLabel + ' · 公里' : '照片最多的月份';

  const extraStat = annualExtraStat(D);
  const locationSummary = D.totals?.cities ? D.totals.cities + ' CITIES' : D.calendar?.activeDays + ' DAYS';
  const trailHeading = visibleCities.length ? 'THE TRAIL / 城市足迹' : 'THE YEAR / 年度记录';
  const gallery = D.photos.gallery || [];
  const collage = D.overview.collage || [];

  let roadImgs: (HTMLImageElement | null)[] | null = null;
  if (style === 'midnight' || style === 'frame') {
    roadImgs = [await loadImg(feat.src)];
  } else if (style === 'road') {
    roadImgs = await Promise.all([
      loadImg(feat.src),
      loadImg(D.hero.cover.src),
      loadImg((collage[1] || collage[0] || gallery[0] || {}).src || ''),
      loadImg((gallery[2] || gallery[0] || D.hero.coverSub).src),
    ]);
  }

  if (roadImgs?.some(img => !img?.naturalWidth)) throw new Error('海报照片未加载');
  const S = canvas.width / W;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.setTransform(S, 0, 0, S, 0, 0);

  const PAPER = '#F2EADB';
  const INK = '#151311';
  const INK2 = '#51493D';
  const ORANGE = '#F25A2B';
  const CREAM = '#F3EAD9';
  const SERIF = '"Noto Serif SC","Songti SC",STSong,serif';
  const SANS = '"Noto Sans SC","PingFang SC","Microsoft YaHei",sans-serif';
  const PLAY = '"Playfair Display",Georgia,serif';
  const MONO = '"DM Mono","SFMono-Regular",Consolas,monospace';

  const label = (
    t: string, x: number, y: number, font: string, color: string, align: CanvasTextAlign = 'left',
  ) => {
    ctx.save();
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.textBaseline = 'alphabetic';
    ctx.fillText(t, x, y);
    ctx.restore();
  };
  const heavy = (
    t: string, x: number, y: number, font: string, color: string, sw: number, align: CanvasTextAlign = 'left',
  ) => {
    ctx.save();
    ctx.font = font;
    ctx.textAlign = align;
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = color;
    ctx.strokeStyle = color;
    ctx.lineJoin = 'round';
    if (sw > 0) {
      ctx.lineWidth = sw;
      ctx.strokeText(t, x, y);
    }
    ctx.fillText(t, x, y);
    ctx.restore();
  };
  const fitFont = (t: string, maxW: number, weight: string, family: string, start: number, min = 10) => {
    let s = start;
    while (s > min) {
      ctx.font = `${weight} ${s}px ${family}`;
      if (ctx.measureText(t).width <= maxW) break;
      s -= 1;
    }
    return `${weight} ${s}px ${family}`;
  };
  const clip = (t: string, maxW: number) => {
    if (ctx.measureText(t).width <= maxW) return t;
    let s = t;
    while (s.length > 1 && ctx.measureText(`${s}…`).width > maxW) s = s.slice(0, -1);
    return `${s}…`;
  };
  const fitJoin = (items: string[], maxW: number, font: string, sep = ' · ') => {
    ctx.save();
    ctx.font = font;
    let out = '';
    for (const item of items) {
      const next = out ? `${out}${sep}${item}` : item;
      if (ctx.measureText(next).width > maxW) break;
      out = next;
    }
    if (!out && items.length) out = clip(items[0], maxW);
    ctx.restore();
    return out;
  };
  const withUnit = (it: { val: string; unit: string }) => `${it.val}${it.unit === '张' ? ' ' : ''}${it.unit}`;
  const grain = (seed: number, rgb: string, k = 1) => {
    let sd = (Number(`${year}1231`) + seed) >>> 0;
    const rnd = () => {
      sd = (sd * 1664525 + 1013904223) >>> 0;
      return sd / 4294967296;
    };
    for (let i = 0; i < 1100; i++) {
      ctx.fillStyle = `rgba(${rgb},${((0.015 + rnd() * 0.03) * k).toFixed(3)})`;
      const s = rnd() < 0.86 ? 1.4 : 2.2;
      ctx.fillRect(rnd() * W, rnd() * H, s, s);
    }
  };
  const cover = (img: HTMLImageElement | null, x: number, y: number, w: number, h: number, r: number, fy?: number) => {
    ctx.save();
    if (r) {
      roundedRect(ctx, x, y, w, h, r);
      ctx.clip();
    } else {
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
    }
    if (img && img.naturalWidth) {
      const ir = img.naturalWidth / img.naturalHeight;
      const tr = w / h;
      let sw: number, sh: number, sx: number, sy: number;
      if (ir > tr) {
        sh = img.naturalHeight;
        sw = sh * tr;
        sx = (img.naturalWidth - sw) / 2;
        sy = 0;
      } else {
        sw = img.naturalWidth;
        sh = sw / tr;
        sx = 0;
        sy = (img.naturalHeight - sh) * (fy == null ? 0.5 : fy);
      }
      ctx.drawImage(img, sx, sy, sw, sh, x, y, w, h);
    } else {
      ctx.fillStyle = 'rgba(120,110,95,.28)';
      ctx.fillRect(x, y, w, h);
    }
    ctx.restore();
  };
  const paletteStrip = (x: number, y: number, w: number, h: number, gap = 4) => {
    const cols = D.palette.colors;
    const usable = w - gap * (cols.length - 1);
    let px = x;
    cols.forEach((c, i) => {
      const cw = i === cols.length - 1 ? Math.max(3, x + w - px) : Math.max(3, Math.round((usable * c.pct) / 100));
      ctx.fillStyle = c.hex;
      ctx.fillRect(px, y, cw, h);
      px += cw + gap;
    });
  };
  const monthBars = (
    x: number, yBase: number, w: number, hMax: number,
    o: { gap?: number; labelY: number; labelFont?: string; valueFont?: string; zero?: string; peak?: string; bar?: string; peakLabel?: string; labelColor?: string },
  ) => {
    const ms = D.months;
    const max = Math.max(1, ...ms.map((m) => m.count));
    const gap = o.gap == null ? 12 : o.gap;
    const bw = (w - gap * (ms.length - 1)) / ms.length;
    ms.forEach((m, i) => {
      const bx = x + i * (bw + gap);
      const peak = m.count > 0 && m.count === max;
      if (m.count === 0) {
        ctx.fillStyle = o.zero || 'rgba(21,19,16,.14)';
        ctx.fillRect(bx, yBase - 2, bw, 2);
      } else {
        const bh = Math.max(4, Math.round((hMax * m.count) / max));
        ctx.fillStyle = peak ? (o.peak || ORANGE) : (o.bar || 'rgba(21,19,16,.8)');
        ctx.fillRect(bx, yBase - bh, bw, bh);
        if (peak) {
          label(fmt(m.count), bx + bw / 2, yBase - bh - 10, o.valueFont || `500 17px ${MONO}`, ORANGE, 'center');
        }
      }
      label(
        String(m.m), bx + bw / 2, o.labelY, o.labelFont || `400 14px ${MONO}`,
        peak ? (o.peakLabel || ORANGE) : (o.labelColor || 'rgba(21,19,16,.58)'), 'center',
      );
    });
  };
  const radar = (
    cx: number, cy: number, R: number,
    o: {
      rings?: number; spokes?: boolean; grid: string; gridW?: number; fill?: string; stroke?: string; strokeW?: number;
      dots?: string; dotR?: number; labels?: boolean; labelGap?: number; labelFont?: string; labelColor?: string;
      valFont?: string; valColor?: string;
    },
  ) => {
    const rad = D.persona.radar || [];
    const n = rad.length;
    if (!n) return;
    const ang = (i: number) => -Math.PI / 2 + (i * 2 * Math.PI) / n;
    const rings = o.rings || 3;
    ctx.save();
    for (let ring = 1; ring <= rings; ring++) {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const rr = (R * ring) / rings;
        const px = cx + Math.cos(ang(i)) * rr;
        const py = cy + Math.sin(ang(i)) * rr;
        if (i) ctx.lineTo(px, py);
        else ctx.moveTo(px, py);
      }
      ctx.closePath();
      ctx.strokeStyle = o.grid;
      ctx.lineWidth = o.gridW || 1.2;
      ctx.stroke();
    }
    if (o.spokes) {
      for (let i = 0; i < n; i++) {
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(cx + Math.cos(ang(i)) * R, cy + Math.sin(ang(i)) * R);
        ctx.strokeStyle = o.grid;
        ctx.lineWidth = o.gridW || 1.2;
        ctx.stroke();
      }
    }
    ctx.beginPath();
    rad.forEach((d, i) => {
      const rr = (R * Math.max(0, Math.min(100, d.value))) / 100;
      const px = cx + Math.cos(ang(i)) * rr;
      const py = cy + Math.sin(ang(i)) * rr;
      if (i) ctx.lineTo(px, py);
      else ctx.moveTo(px, py);
    });
    ctx.closePath();
    if (o.fill) {
      ctx.fillStyle = o.fill;
      ctx.fill();
    }
    if (o.stroke) {
      ctx.strokeStyle = o.stroke;
      ctx.lineWidth = o.strokeW || 2;
      ctx.stroke();
    }
    if (o.dots) {
      rad.forEach((d, i) => {
        const rr = (R * Math.max(0, Math.min(100, d.value))) / 100;
        ctx.beginPath();
        ctx.arc(cx + Math.cos(ang(i)) * rr, cy + Math.sin(ang(i)) * rr, o.dotR || 4, 0, Math.PI * 2);
        ctx.fillStyle = o.dots as string;
        ctx.fill();
      });
    }
    if (o.labels) {
      rad.forEach((d, i) => {
        const lx = cx + Math.cos(ang(i)) * (R + (o.labelGap || 26));
        const ly = cy + Math.sin(ang(i)) * (R + (o.labelGap || 26));
        const cv = Math.cos(ang(i));
        const al: CanvasTextAlign = Math.abs(cv) < 0.25 ? 'center' : cv > 0 ? 'left' : 'right';
        label(d.label, lx, ly - 5, o.labelFont || `500 14px ${SANS}`, o.labelColor || INK, al);
        label(d.value + "%", lx, ly + 13, o.valFont || `400 13px ${MONO}`, o.valColor || INK2, al);
      });
    }
    ctx.restore();
  };

  if (style === 'prints') {
    const cards = options.prints || [];
    if (!cards.length) throw new Error('缺少照片');
    const images = await Promise.all(cards.map(c => loadImg(c.cover.src)));
    cover(images[0], 0, 0, W, H, 0);
    const shade = ctx.createLinearGradient(0, 0, 0, H);
    shade.addColorStop(0, '#24344ba6');
    shade.addColorStop(.67, '#f6b67550');
    shade.addColorStop(1, '#100904fa');
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, W, H);
    postcardLayout(cards, W, 1760).forEach(({ city, width, x, y, angle }, i) => {
      const image = images[i];
      if (!image) throw new Error('照片加载失败');
      ctx.save();
      ctx.translate(x, y + 54);
      ctx.rotate(angle * Math.PI / 180);
      ctx.scale(width / 200, width / 200);
      ctx.translate(-100, -150);
      ctx.fillStyle = '#fff';
      ctx.beginPath();
      ctx.rect(0, 0, 200, 300);
      for (let j = 0; j <= 20; j++) {
        const radius = j === 0 || j === 20 ? 7 : 2.4;
        ctx.moveTo(j * 10 + radius, 204);
        ctx.arc(j * 10, 204, radius, 0, Math.PI * 2);
      }
      ctx.clip('evenodd');
      ctx.fillRect(0, 0, 200, 300);
      cover(image, 12, 12, 176, 176, 2, .5);
      const name = options.showDetails ? city.name : 'No. ' + String(i + 1).padStart(2, '0');
      label(name, 12, 249, fitFont(name, 175, '600', SERIF, 24), INK);
      label(options.showDetails ? city.cover.dateShort : String(year), 12, 282, '20px Georgia', INK2);
      ctx.restore();
    });
    label(year + ' 年　把走过的城市，收进相册', 86, 1960, '52px KaiTi,' + SERIF, '#fff');
    label(nextYear + ' 年　再去看看更远的地方', 86, 2054, '52px KaiTi,' + SERIF, '#fff');
    return;
  }

  if (['rail', 'together', 'persona', 'palette', 'person', 'cities', 'years', 'duet'].includes(style)) {
    const dark = style === 'years' || style === 'cities';
    const foreground = dark ? CREAM : INK;
    const accent = dark ? '#FF8654' : ORANGE;
    const rule = dark ? '#60737B' : '#A69983';
    const rect = (x: number, y: number, w: number, h: number, color: string) => {
      ctx.fillStyle = color;
      ctx.fillRect(x, y, w, h);
    };
    const circle = (x: number, y: number, radius: number, color: string) => {
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, 2 * Math.PI);
      ctx.fillStyle = color;
      ctx.fill();
    };
    const heading = (str: string, y: number) => heavy(str, 78, y, fitFont(str, 924, '900', SERIF, 91), foreground, 1.5);
    const body = (str: string, y: number) => label(str, 80, y, fitFont(str, 920, '500', SANS, 32), foreground);
    rect(0, 0, W, H, dark ? '#0C1A23' : PAPER);
    grain(19, dark ? '248,230,208' : '32,22,15', 2);
    circle(89, 88, 10, accent);
    label('TRAILSNAP   /   行影集', 117, 96, `500 23px ${MONO}`, foreground);
    label(meta.name, 1000, 96, `700 25px ${SERIF}`, foreground, 'right');
    rect(80, 130, 920, 2, rule);
    rect(80, 1220, 920, 2, rule);
    label('A YEAR IN FRAMES', 80, 1280, `500 23px ${MONO}`, foreground);
    label(String(year), 1000, 1280, `900 36px ${PLAY}`, foreground, 'right');

    if (style === 'persona') {
      heading(D.persona.flatName, 270);
      label(D.persona.en, 80, 334, `italic 700 40px ${PLAY}`, ORANGE);
      body(D.persona.desc || D.persona.tags.join('   '), 410);
      radar(540, 697, 180, {
        rings: 5, grid: '#CCBFAF', gridW: 2, spokes: true, fill: '#F2845E', stroke: INK,
        strokeW: 3, dots: INK, dotR: 6, labels: true, labelGap: 40,
        labelFont: `700 24px ${SANS}`, valFont: `500 18px ${MONO}`,
      });
      for (let x = 45; x < W - 45; x += 24) rect(x, 979, 12, 2, rule);
      [0, W].forEach(x => circle(x, 980, 28, INK));
      for (let j = 0; j < 73; j++) rect(80 + j * 6, 1040, 1 + (j * 17 + year) % 5, 78, INK);
      label(D.persona.serial, 80, 1164, `500 22px ${MONO}`, INK);
      circle(890, 1100, 90, ORANGE);
      circle(890, 1100, 85, PAPER);
      heavy('已冲洗', 890, 1109, `900 38px ${SERIF}`, ORANGE, 1, 'center');
      label(String(year), 890, 1147, `500 21px ${MONO}`, ORANGE, 'center');
    } else if (style === 'palette') {
      heading('这一年，是什么颜色？', 273);
      const colors = D.palette.colors;
      const width = 920 / colors.length;
      colors.forEach((c, i) => {
        const x = 80 + i * width;
        rect(x, 365, width - 5, 660, c.hex);
        label(pad2(i + 1), x + 16, 415, `500 23px ${MONO}`, c.fg);
        Array.from(c.name).forEach((ch, j) => heavy(ch, x + width - 46, 483 + 45 * j, `900 36px ${SERIF}`, c.fg, 1, 'center'));
        heavy(c.pct + '%', x + 12, 981, fitFont(c.pct + '%', width - 26, '900', PLAY, 54), c.fg, 0.6);
        label(c.hex, x + 6, 1076, `500 24px ${MONO}`, INK);
      });
      paletteStrip(80, 1146, 920, 24);
    } else if (style === 'duet') {
      const frames = options.pair;
      if (!frames || frames.length !== 2) throw new Error('需要两张照片');
      const images = await Promise.all(frames.map(frame => loadImg(frame.src)));
      if (!images[0] || !images[1]) throw new Error('双联照加载失败');
      const revisit = options.timeline?.revisit;
      const isRevisit = revisit && frames.every((frame, i) => frame.src === revisit.frames[i]?.src);
      heading(isRevisit ? `相隔 ${fmt(revisit.days)} 天`
        : frames[0].dateShort === frames[1].dateShort ? '同一天，不同年' : '那一年，这一年', 263);
      frames.forEach((frame, i) => {
        const image = images[i]!;
        const ratio = image.naturalWidth / image.naturalHeight;
        const width = Math.max(408, Math.min(656, 360 * ratio));
        const half = width / 2;
        const x = i ? 972 - half : 108 + half;
        ctx.save();
        ctx.translate(x, i ? 958 : 533);
        ctx.rotate(i ? 0.048 : -0.048);
        ctx.shadowColor = '#35210842';
        ctx.shadowBlur = 34 * S;
        ctx.shadowOffsetY = 15 * S;
        rect(-half - 16, -222, width + 32, 444, '#FFFCF5');
        ctx.shadowColor = 'transparent';
        cover(image, -half, -206, width, 360, 0, 0.44);
        heavy(frame.dateDot.slice(0, 4), -half + 6, 201, `900 40px ${PLAY}`, INK, 0.8);
        label(options.showDetails ? frame.dateShort : 'FRAME  /  0' + (i + 1), half - 6, 197, `500 24px ${MONO}`, INK2, 'right');
        ctx.restore();
      });
      circle(863, 556, 60, ORANGE);
      label('✦', 863, 579, '68px serif', PAPER, 'center');
    } else if (style === 'rail') {
      const trip = options.ticket;
      if (!trip) throw new Error('缺少车票');
      heading('这一年，在路上', 300);
      const paper = await loadImg('/bluebg.png');
      if (paper) cover(paper, 72, 396, 936, 590, 16);
      else rect(72, 396, 936, 590, '#C4DDDA');
      label('行影集 · 年度纪念车票', 116, 498, '600 32px ' + SERIF, INK);
      const stops = options.showDetails ? trip.from + '   →   ' + trip.to : year + ' 年度列车';
      heavy(stops, 100, 685, fitFont(stops, 860, '900', SERIF, 74), INK, 1);
      const details = options.showDetails ? [trip.date, trip.code].filter(Boolean) : [];
      label([...details, fmt(trip.km) + ' 公里'].join('   /   '), 116, 792, '500 35px ' + SANS, INK);
      for (let j = 0; j < 70; j++) rect(100 + j * 6, 845, 1 + j * 17 % 5, 62, INK);
      body('车票记录 ' + D.totals.tickets + ' 条行程，共 ' + fmt(D.totals.distanceKm) + ' 公里', 1100);
    } else if (style === 'person') {
      const cards = (options.portraits || []).map(f => ({ cover: f, name: f.dateShort }));
      if (!cards.length) throw new Error('缺少照片');
      const images = await Promise.all(cards.map(c => loadImg(c.cover.src)));
      heading('这一年的我', 282);
      const columns = cards.length <= 3 ? cards.length : 2;
      const rows = Math.ceil(cards.length / columns);
      const w = 936 / columns, h = 880 / rows;
      cards.forEach((card, i) => {
        const img = images[i];
        if (!img) throw new Error('照片加载失败');
        const x = 72 + i % columns * w, y = 320 + Math.floor(i / columns) * h;
        rect(x + 6, y + 6, w - 12, h - 12, '#FFFAF1');
        cover(img, x + 16, y + 16, w - 32, h - 84, 0, 0.4);
        label(options.showDetails ? card.name : 'FRAME   /   0' + (i + 1), x + 24, y + h - 32, '500 24px ' + SANS, INK);
      });
    } else if (style === 'together') {
      const img = options.shared && await loadImg(options.shared.src);
      if (!img || !options.companion) throw new Error('合照加载失败');
      rect(70, 174, 940, 680, '#FFFAF1');
      cover(img, 84, 188, 912, 652, 0, 0.4);
      heading(options.showName && options.companion.name ? (D.person ? '和' : '') + options.companion.name + '的合影' : '镜头里的我们', 994);
      body(fmt(options.companion.photoCount) + ' 张合照 · ' + options.companion.days + ' 天', 1080);
      body(options.message || '', 1150);
    } else if (style === 'years' && options.timeline) {
      const history = options.timeline;
      heading(`${fmt(history.totalActiveDays)} 天，都留在了照片里`, 270);
      const step = Math.min(119, 785 / history.years.length);
      history.years.forEach((y, i) => {
        const top = 734 + (i - (history.yearCount - 1) / 2) * step;
        label(String(y.year), 80, top + 11, `900 35px ${PLAY}`, CREAM);
        rect(236, top - 10, 570, 20, '#21323A');
        const days = new Date(y.year, 1, 29).getMonth() === 1 ? 366 : 365;
        rect(236, top - 10, Math.ceil(570 * y.activeDays / days), 20, ['#FF8654','#F2C36B','#ACCCB1','#8EBBD7','#E4D2BD'][i % 5]);
        label(y.activeDays + ' 天', 1000, top + 10, `500 30px ${MONO}`, CREAM, 'right');
      });
      body(`${history.years[0].year} — ${history.latestYear}　·　${fmt(history.totalPhotos)} 张照片`, 1170);
    } else if (style === 'cities') {
      heading(`留下照片的 ${D.totals.cities} 座城`, 277);
      const cities = D.cities.list.filter(c => c.id !== 'unknown');
      for (let x = 90; x < 1000; x += 36) for (let y = 360; y < 991; y += 36) circle(x, y, 1.6, '#50626C');
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3;
      ctx.beginPath();
      D.cities.route.forEach(id => {
        const city = cities.find(c => c.id === id);
        if (city) ctx.lineTo(city.x, city.y + 350);
      });
      ctx.stroke();
      cities.forEach((c, i) => {
        circle(c.x, c.y + 350, i ? 9 : 18, '#66392E');
        circle(c.x, c.y + 350, i ? 5 : 10, i ? CREAM : accent);
      });
      if (options.showDetails) body(cities.slice(0, 4).map(c => c.name + ' ' + fmt(c.photos) + ' 张').join('   '), 1080);
      label('城市连线   /   ' + D.totals.cities + ' 座城市', 80, 1166, `500 23px ${MONO}`, CREAM);
    }
    return;
  }

  if (style === 'classic') {
    ctx.fillStyle = PAPER;
    ctx.fillRect(0, 0, W, H);
    grain(0, '21,19,16', 1);
    ctx.beginPath();
    ctx.arc(868, 242, 216, 0, Math.PI * 2);
    ctx.fillStyle = ORANGE;
    ctx.fill();
    ctx.save();
    ctx.setLineDash([5, 12]);
    ctx.strokeStyle = 'rgba(21,19,16,.28)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(868, 242, 246, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
    ctx.strokeStyle = 'rgba(21,19,16,.16)';
    ctx.lineWidth = 2;
    ctx.strokeRect(38, 38, W - 76, H - 76);
    ctx.beginPath();
    ctx.arc(72, 84, 7, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();
    label(`TRAILSNAP / ${year} 年度相册报告`, 92, 92, `500 23px ${MONO}`, INK);
    label(`${D.hero.volume} / NO. 001`, 1000, 92, `400 20px ${MONO}`, 'rgba(21,19,16,.62)', 'right');
    heavy(String(year), 72, 390, `900 250px ${PLAY}`, INK, 5);
    heavy('这一年，', 82, 506, `900 76px ${SERIF}`, INK, 1.6);
    let tx = 84;
    ctx.save();
    ctx.font = `900 76px ${SERIF}`;
    ctx.textBaseline = 'alphabetic';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 1.6;
    [['都在', INK], ['这里', ORANGE]].forEach((pair) => {
      ctx.fillStyle = pair[1];
      ctx.strokeStyle = pair[1];
      ctx.strokeText(pair[0], tx, 592);
      ctx.fillText(pair[0], tx, 592);
      tx += ctx.measureText(pair[0]).width;
    });
    ctx.restore();
    ctx.strokeStyle = 'rgba(21,19,16,.25)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(84, 634);
    ctx.lineTo(996, 634);
    ctx.stroke();
    ctx.strokeStyle = 'rgba(21,19,16,.16)';
    ctx.lineWidth = 1.5;
    [364, 666].forEach((dx) => {
      ctx.beginPath();
      ctx.moveTo(dx, 668);
      ctx.lineTo(dx, 766);
      ctx.stroke();
    });
    [
      { v: fmt(D.totals.photos), l: '张照片 · PHOTOS', x: 84 },
      { v: String(cityValue), l: cityLabel, x: 390 },
      { v: kmValue, l: kmLabel, x: 692 },
    ].forEach((s) => {
      heavy(s.v, s.x, 724, fitFont(s.v, 270, '900', PLAY, 58), INK, 2.2);
      label(s.l, s.x, 758, `500 18px ${SANS}`, INK2);
    });
    ctx.fillStyle = 'rgba(21,19,16,.05)';
    roundedRect(ctx, 84, 790, 912, 86, 6);
    ctx.fill();
    const rh = D.rhythm.insights || [];
    const facts = [
      [`${D.rhythm.peakMonthName} · ${fmt(D.rhythm.peakCount)} 张`, `拍得最多的月份 · 占全年 ${D.rhythm.peakShare}%`],
      [rh[0] ? `${rh[0].b} · ${withUnit(rh[0])}` : '—', '照片最多的时段'],
      [`周末 · ${rh[2] ? withUnit(rh[2]) : '—'}`, '照片拍在周六与周日'],
    ];
    [104, 404, 704].forEach((fx, i) => {
      heavy(facts[i][0], fx, 828, `900 29px ${SERIF}`, i === 0 ? ORANGE : INK, 0.8);
      label(facts[i][1], fx, 856, `500 15px ${SANS}`, INK2);
    });
    ctx.strokeStyle = 'rgba(21,19,16,.14)';
    ctx.lineWidth = 1.2;
    [388, 688].forEach((dx) => {
      ctx.beginPath();
      ctx.moveTo(dx, 810);
      ctx.lineTo(dx, 856);
      ctx.stroke();
    });
    paletteStrip(84, 908, 912, 34, 5);
    if (D.palette.colors.length) label(`你的 ${year} 色板 / COLOR PALETTE`, 84, 976, `500 17px ${SANS}`, INK2);
    label(D.palette.colors.map((c) => c.en).join(' · '), 996, 976, `400 13px ${MONO}`, 'rgba(21,19,16,.56)', 'right');
    ctx.strokeStyle = 'rgba(21,19,16,.18)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(84, 1002);
    ctx.lineTo(996, 1002);
    ctx.stroke();
    label(`MY ${year} ALBUM NOTES / 我的年度相册印记`, 84, 1038, `500 18px ${MONO}`, INK2);
    const nameFontC = fitFont(D.persona.flatName, 520, '900', SERIF, 60);
    heavy(D.persona.flatName, 82, 1100, nameFontC, INK, 2);
    ctx.save();
    ctx.font = nameFontC;
    ctx.fillStyle = ORANGE;
    ctx.fillRect(86, 1113, Math.min(500, ctx.measureText(D.persona.flatName).width + 8), 7);
    ctx.restore();
    label(D.persona.en, 84, 1160, `italic 400 29px ${PLAY}`, ORANGE);
    const tagsC = (D.persona.tags || []).slice(0, 4).join('  ');
    label(tagsC, 84, 1200, fitFont(tagsC, 600, '400', SANS, 21), INK2);
    radar(900, 1112, 58, {
      rings: 3, spokes: true, grid: 'rgba(21,19,16,.15)', fill: 'rgba(242,90,43,.88)', stroke: ORANGE,
      strokeW: 2, dots: PAPER, dotR: 3.5,
    });
    label('PERSONA RADAR / 5 DIM', 900, 1212, `400 12px ${MONO}`, 'rgba(21,19,16,.55)', 'center');
    ctx.strokeStyle = 'rgba(21,19,16,.25)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(84, 1240);
    ctx.lineTo(996, 1240);
    ctx.stroke();
    const quoteC = `“${D.persona.quote}”`;
    heavy(quoteC, 540, 1290, fitFont(quoteC, 900, '700', SERIF, 30), INK, 0.8, 'center');
    heavy(`${nextYear}，接着拍`, 84, 1362, `900 31px ${SERIF}`, INK, 1.2);
    label('TRAILSNAP · MEMORY LAB', 996, 1360, `400 16px ${MONO}`, 'rgba(21,19,16,.62)', 'right');
  } else if (style === 'midnight') {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#141D24');
    g.addColorStop(0.55, '#101820');
    g.addColorStop(1, '#0A1015');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    grain(1, '255,255,255', 0.75);
    ctx.fillStyle = 'rgba(243,234,217,.10)';
    for (let py = 30; py < H - 20; py += 52) {
      roundedRect(ctx, 16, py, 14, 26, 3);
      ctx.fill();
      roundedRect(ctx, 1050, py, 14, 26, 3);
      ctx.fill();
    }
    ctx.beginPath();
    ctx.arc(68, 68, 6, 0, Math.PI * 2);
    ctx.fillStyle = ORANGE;
    ctx.fill();
    label('TRAILSNAP PICTURES · 年度影像特辑', 86, 75, `500 18px ${MONO}`, ORANGE);
    label(`MMXXVI / ${D.hero.volume}`, 1016, 75, `400 17px ${MONO}`, 'rgba(243,234,217,.55)', 'right');
    ctx.fillStyle = 'rgba(243,234,217,.16)';
    ctx.fillRect(64, 92, 952, 1.5);
    const px = 64, py = 110, pw = 952, ph = 628;
    cover(roadImgs?.[0] || null, px, py, pw, ph, 6, 0.5);
    ctx.save();
    roundedRect(ctx, px, py, pw, ph, 6);
    ctx.clip();
    const ov = ctx.createLinearGradient(0, py + ph - 300, 0, py + ph);
    ov.addColorStop(0, 'rgba(7,10,13,0)');
    ov.addColorStop(1, 'rgba(7,10,13,.88)');
    ctx.fillStyle = ov;
    ctx.fillRect(px, py + ph - 300, pw, 300);
    ctx.restore();
    ctx.strokeStyle = 'rgba(243,234,217,.16)';
    ctx.lineWidth = 1.5;
    roundedRect(ctx, px, py, pw, ph, 6);
    ctx.stroke();
    const exifText = (feat.exif || []).join('  ·  ');
    if (exifText) {
      ctx.font = `500 15px ${MONO}`;
      const ew = Math.min(620, ctx.measureText(exifText).width + 36);
      ctx.fillStyle = 'rgba(7,10,13,.52)';
      roundedRect(ctx, 986 - ew, 130, ew, 34, 17);
      ctx.fill();
      label(exifText, 986 - ew / 2, 153, `500 15px ${MONO}`, CREAM, 'center');
    }
    const featCity = options.showDetails ? feat.captionRight : '';
    label(`FRAME 01  ·  ${options.showDetails ? feat.dateFull : year}${featCity ? `  ·  ${featCity}` : ''}`, 96, 650, `500 16px ${MONO}`, ORANGE);
    heavy(title, 94, 710, fitFont(title, 820, '900', SERIF, 52), CREAM, 1.4);
    heavy(String(year), 62, 946, `900 176px ${PLAY}`, CREAM, 3);
    label(`12 MONTHS  ·  ${fmt(D.totals.photos)} FRAMES`, 66, 986, `500 16px ${MONO}`, 'rgba(243,234,217,.55)');
    label(`MY ${year} ALBUM NOTES / 年度相册印记`, 600, 846, `500 15px ${MONO}`, ORANGE);
    heavy(D.persona.flatName, 598, 902, fitFont(D.persona.flatName, 420, '900', SERIF, 52), CREAM, 1.4);
    label(D.persona.en, 600, 942, `italic 400 27px ${PLAY}`, ORANGE);
    const tagsM = (D.persona.tags || []).slice(0, 2).join('  ');
    label(tagsM, 600, 976, fitFont(tagsM, 420, '400', SANS, 17), 'rgba(243,234,217,.68)');
    ctx.fillStyle = 'rgba(243,234,217,.16)';
    ctx.fillRect(64, 1006, 952, 1.5);
    const mstat = [
      [fmt(D.totals.photos), '张照片 · PHOTOS'],
      [String(cityValue), cityLabel],
      [kmValue, kmLabel],
      D.totals.distanceKm ? [D.rhythm.peakMonthName, `${fmt(D.rhythm.peakCount)} 张 · 拍得最多`] : extraStat,
    ];
    mstat.forEach((s, i) => {
      const sx = 64 + i * 244;
      heavy(s[0], sx, 1068, fitFont(s[0], 216, '900', PLAY, 46), CREAM, 1.8);
      label(s[1], sx, 1098, `400 15px ${SANS}`, 'rgba(243,234,217,.56)');
    });
    ctx.fillStyle = 'rgba(243,234,217,.16)';
    ctx.fillRect(64, 1124, 952, 1.5);
    if (D.palette.colors.length) label('THE PALETTE / 年度色板', 64, 1158, `500 15px ${MONO}`, ORANGE);
    paletteStrip(64, 1170, 472, 32, 4);
    ctx.strokeStyle = 'rgba(243,234,217,.24)';
    ctx.lineWidth = 1.5;
    if (D.palette.colors.length) ctx.strokeRect(64.75, 1170.75, 470.5, 30.5);
    const palNames = D.palette.colors.map((c) => `${c.name} ${c.pct}%`).join(' · ');
    label(palNames, 64, 1228, fitFont(palNames, 472, '400', SANS, 15), 'rgba(243,234,217,.66)');
    label(trailHeading, 588, 1158, `500 15px ${MONO}`, ORANGE);
    const clM = visibleCities;
    const top4 = fitJoin(clM.slice(0, 4).map((c) => `${c.name} ${fmt(c.photos)}`), 428, `500 19px ${SANS}`);
    const restC = fitJoin(clM.slice(4).map((c) => `${c.name} ${fmt(c.photos)}`), 428, `400 16px ${SANS}`);
    label(top4 || D.rhythm.peakMonthName + ' · ' + fmt(D.rhythm.peakCount) + ' 张照片', 588, 1192, `500 19px ${SANS}`, CREAM);
    label(restC || (D.totals.distanceKm ? extraStat.join(' ') : ''), 588, 1222, `400 16px ${SANS}`, 'rgba(243,234,217,.60)');
    ctx.fillStyle = 'rgba(243,234,217,.16)';
    ctx.fillRect(64, 1256, 952, 1.5);
    const quoteM = `“${D.persona.quote}”`;
    heavy(quoteM, 64, 1308, fitFont(quoteM, 920, '700', SERIF, 34), CREAM, 1);
    heavy(`${nextYear}，接着拍`, 64, 1378, `900 29px ${SERIF}`, 'rgba(243,234,217,.92)', 1);
    const footR = ['TRAILSNAP · MEMORY LAB', routeSummary].filter(Boolean).join('  ·  ');
    label(footR, 1016, 1376, `400 14px ${MONO}`, 'rgba(243,234,217,.50)', 'right');
  } else if (style === 'gazette') {
    ctx.fillStyle = '#F3ECDD';
    ctx.fillRect(0, 0, W, H);
    grain(2, '21,19,16', 1);
    const L = 60, R = 1020, CW = 960;
    ctx.fillStyle = INK;
    ctx.fillRect(L, 40, CW, 4);
    label('TRAILSNAP GAZETTE — 年度数据小报', L, 74, `500 18px ${MONO}`, INK);
    label(`${D.hero.volume} · NO. 001 · ${year}`, R, 74, `400 15px ${MONO}`, INK2, 'right');
    ctx.fillStyle = 'rgba(21,19,16,.4)';
    ctx.fillRect(L, 90, CW, 1.2);
    const h1 = `${fmt(D.totals.photos)} 张照片，`;
    const h2 = `${D.calendar.activeDays} 天留下了照片`;
    heavy(h1, L, 166, fitFont(h1, 620, '900', SERIF, 54), INK, 1.6);
    heavy(h2, L, 232, fitFont(h2, 640, '900', SERIF, 54), INK, 1.6);
    heavy(String(year), R, 228, `900 118px ${PLAY}`, ORANGE, 2.5, 'right');
    label('ANNUAL ALBUM REPORT', R, 252, `400 13px ${MONO}`, INK2, 'right');
    ctx.fillStyle = INK;
    ctx.fillRect(L, 282, CW, 2.5);
    const gstats = [
      [fmt(D.totals.photos), '张照片 PHOTOS'],
      [String(cityValue), cityLabel],
      [kmValue, kmLabel],
      extraStat,
    ];
    gstats.forEach((s, i) => {
      const sx = L + i * 240 + 6;
      heavy(s[0], sx, 354, fitFont(s[0], 212, '900', PLAY, 62), INK, 2);
      label(s[1], sx, 382, `500 15px ${SANS}`, INK2);
    });
    ctx.fillStyle = 'rgba(21,19,16,.22)';
    [292, 532, 772].forEach((dx) => ctx.fillRect(dx, 300, 1, 92));
    ctx.fillStyle = 'rgba(21,19,16,.45)';
    ctx.fillRect(L, 406, CW, 1.2);
    label('01 / 月度照片 MONTHLY FRAMES', L, 446, `500 17px ${MONO}`, INK);
    const peakM = D.months[D.rhythm.peakIdx] || D.months.reduce((a, b) => (b.count > a.count ? b : a));
    label(`拍得最多 ${pad2(peakM.m)} 月 · ${fmt(peakM.count)} 张（${D.rhythm.peakShare}%）`, R, 446, `500 14px ${SANS}`, ORANGE, 'right');
    ctx.save();
    ctx.setLineDash([4, 8]);
    ctx.strokeStyle = 'rgba(21,19,16,.18)';
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(L, 566);
    ctx.lineTo(R, 566);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = 'rgba(21,19,16,.5)';
    ctx.fillRect(64, 634, 952, 1.5);
    monthBars(64, 634, 952, 118, {
      gap: 14, labelY: 660, labelFont: `400 14px ${MONO}`, valueFont: `700 17px ${MONO}`,
      zero: 'rgba(21,19,16,.16)',
    });
    ctx.fillStyle = 'rgba(21,19,16,.28)';
    ctx.fillRect(L, 692, CW, 1);
    if (D.palette.colors.length) label('02 / 年度色板 PALETTE', L, 728, `500 17px ${MONO}`, INK);
    paletteStrip(L, 744, 440, 34, 4);
    D.palette.colors.forEach((c, i) => {
      const col = i < 3 ? 0 : 1, row = i < 3 ? i : i - 3;
      const lx = L + col * 224, ly = 812 + row * 34;
      ctx.fillStyle = c.hex;
      roundedRect(ctx, lx, ly - 13, 15, 15, 3);
      ctx.fill();
      ctx.strokeStyle = 'rgba(21,19,16,.25)';
      ctx.lineWidth = 1;
      roundedRect(ctx, lx, ly - 13, 15, 15, 3);
      ctx.stroke();
      heavy(c.name, lx + 24, ly, `700 18px ${SANS}`, INK, 0.5);
      label(`${c.pct}%`, lx + 160, ly, `500 16px ${MONO}`, INK2);
    });
    label('04 / 节奏 RHYTHM', L, 952, `500 17px ${MONO}`, INK);
    const rh2 = D.rhythm.insights || [];
    const rhythmRows = [
      rh2[0] ? [rh2[0].b, withUnit(rh2[0]), '照片最多的时段'] : null,
      rh2[1] ? [options.showDetails ? rh2[1].b : '单日最多', withUnit(rh2[1]), '照片最多的一天'] : null,
      rh2[2] ? ['周末', withUnit(rh2[2]), '照片拍在周末'] : null,
    ].filter(Boolean) as string[][];
    rhythmRows.forEach((r, i) => {
      const ry = 990 + i * 34;
      ctx.beginPath();
      ctx.arc(L + 5, ry - 7, 4, 0, Math.PI * 2);
      ctx.fillStyle = ORANGE;
      ctx.fill();
      heavy(r[0], L + 20, ry, `700 21px ${MONO}`, ORANGE, 0.4);
      heavy(r[1], 186, ry, `900 24px ${PLAY}`, INK, 0.8);
      ctx.save();
      ctx.font = `900 24px ${PLAY}`;
      const vw = ctx.measureText(r[1]).width;
      ctx.restore();
      label(r[2], 186 + vw + 16, ry - 1, `400 16px ${SANS}`, INK2);
    });
    label(visibleCities.length ? '03 / 城市足迹 CITIES' : '03 / 每月照片 MONTHS', 560, 728, `500 17px ${MONO}`, INK);
    label('BY FRAMES', R, 728, `400 13px ${MONO}`, INK2, 'right');
    const cl2 = visibleCities.length ? visibleCities.slice(0, 7) : D.months
      .filter(m => m.count > 0).sort((a, b) => b.count - a.count).slice(0, 7)
      .map(m => ({ name: m.m + '月', photos: m.count }));
    const maxP = Math.max(1, ...cl2.map((c) => c.photos));
    cl2.forEach((c, i) => {
      const ry = 772 + i * 38, bx = 628, bwMax = 316;
      heavy(c.name, 560, ry, fitFont(c.name, 58, '700', SANS, 18, 11), INK, 0.5);
      ctx.fillStyle = 'rgba(21,19,16,.08)';
      roundedRect(ctx, bx, ry - 14, bwMax, 11, 3);
      ctx.fill();
      const bw = Math.max(8, Math.round((bwMax * c.photos) / maxP));
      ctx.fillStyle = i === 0 ? ORANGE : 'rgba(21,19,16,.78)';
      roundedRect(ctx, bx, ry - 14, bw, 11, 3);
      ctx.fill();
      label(fmt(c.photos), R, ry - 2, `500 16px ${MONO}`, INK, 'right');
    });
    label(D.cities.legendText || '', 560, 1044, fitFont(D.cities.legendText || '', 460, '400', SANS, 15), INK2);
    ctx.fillStyle = 'rgba(21,19,16,.28)';
    ctx.fillRect(L, 1088, CW, 1);
    label('05 / 相册印记 ALBUM NOTES', L, 1124, `500 17px ${MONO}`, ORANGE);
    heavy(D.persona.flatName, 60, 1188, fitFont(D.persona.flatName, 520, '900', SERIF, 56), INK, 1.8);
    ctx.fillStyle = ORANGE;
    ctx.fillRect(64, 1200, 340, 6);
    label(D.persona.en, 60, 1240, `italic 400 28px ${PLAY}`, ORANGE);
    const tagsG = (D.persona.tags || []).slice(0, 3).join('  ');
    label(tagsG, 60, 1276, fitFont(tagsG, 540, '400', SANS, 18), INK2);
    const quoteG = `“${D.persona.quote}”`;
    heavy(quoteG, 60, 1318, fitFont(quoteG, 540, '700', SERIF, 24), INK, 0.6);
    ctx.fillStyle = 'rgba(21,19,16,.22)';
    ctx.fillRect(640, 1112, 1, 226);
    radar(838, 1228, 68, {
      rings: 3, grid: 'rgba(21,19,16,.18)', fill: 'rgba(242,90,43,.88)', stroke: ORANGE,
      strokeW: 2, dots: '#F3ECDD', dotR: 4, labels: true, labelGap: 28,
      labelFont: `500 14px ${SANS}`, labelColor: INK, valFont: `500 12px ${MONO}`, valColor: INK2,
    });
    ctx.fillStyle = 'rgba(21,19,16,.45)';
    ctx.fillRect(L, 1362, CW, 1.2);
    heavy(`${nextYear}，接着拍`, L, 1394, `900 26px ${SERIF}`, INK, 1);
    label('TRAILSNAP · 把日子，留在照片里', R, 1392, `400 13px ${MONO}`, INK2, 'right');
  } else if (style === 'road') {
    const IMG_F = roadImgs?.[0] || null;
    const IMG_COVER = roadImgs?.[1] || null;
    const IMG_COLLAGE = roadImgs?.[2] || null;
    const IMG_GALLERY = roadImgs?.[3] || null;
    ctx.fillStyle = '#F0E4CF';
    ctx.fillRect(0, 0, W, H);
    grain(3, '21,19,16', 1);
    ctx.beginPath();
    ctx.arc(874, 262, 196, 0, Math.PI * 2);
    ctx.fillStyle = ORANGE;
    ctx.fill();
    ctx.save();
    ctx.setLineDash([5, 12]);
    ctx.strokeStyle = 'rgba(21,19,16,.26)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(874, 262, 226, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
    ctx.beginPath();
    ctx.arc(70, 70, 7, 0, Math.PI * 2);
    ctx.fillStyle = INK;
    ctx.fill();
    label('TRAILSNAP / 公路胶片特辑', 90, 78, `500 20px ${MONO}`, INK);
    label(`${year} · ROAD TRIP ISSUE`, 1016, 78, `500 17px ${MONO}`, INK2, 'right');
    ctx.strokeStyle = 'rgba(21,19,16,.2)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(64, 102);
    ctx.lineTo(1016, 102);
    ctx.stroke();
    heavy('在路上，', 64, 214, `900 72px ${SERIF}`, INK, 1.6);
    heavy('把一年拍成', 64, 296, `900 72px ${SERIF}`, INK, 1.6);
    let rx2 = 68;
    ctx.save();
    ctx.font = `900 72px ${SERIF}`;
    ctx.textBaseline = 'alphabetic';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 1.6;
    [['一卷', INK], ['胶片', ORANGE]].forEach((pair) => {
      ctx.fillStyle = pair[1];
      ctx.strokeStyle = pair[1];
      ctx.strokeText(pair[0], rx2, 378);
      ctx.fillText(pair[0], rx2, 378);
      rx2 += ctx.measureText(pair[0]).width;
    });
    ctx.restore();
    label(`PHOTO DIARY / ${year} 年度相册报告`, 66, 422, `500 16px ${MONO}`, INK2);
    const rsData = [
      [fmt(D.totals.photos), '张照片 · PHOTOS'],
      [String(cityValue), cityLabel],
      [kmValue, kmLabel],
      extraStat,
    ];
    ctx.fillStyle = 'rgba(21,19,16,.18)';
    ctx.fillRect(300, 464, 1.2, 166);
    rsData.forEach((s, i) => {
      const sx = i % 2 ? 330 : 64, top = i < 2 ? 452 : 546;
      heavy(s[0], sx, top + 52, fitFont(s[0], 230, '900', PLAY, 52), INK, 1.8);
      ctx.fillStyle = ORANGE;
      ctx.fillRect(sx, top + 66, 9, 9);
      label(s[1], sx + 18, top + 75, `500 15px ${SANS}`, INK2);
    });
    ctx.save();
    ctx.translate(788, 356);
    ctx.rotate((3.5 * Math.PI) / 180);
    ctx.shadowColor = 'rgba(21,19,16,.24)';
    ctx.shadowBlur = 26;
    ctx.shadowOffsetY = 12;
    ctx.fillStyle = '#FBF6E9';
    roundedRect(ctx, -190, -216, 380, 466, 4);
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
    cover(IMG_F, -160, -186, 320, 308, 1, 0.5);
    ctx.save();
    ctx.translate(-186, -220);
    ctx.rotate((-32 * Math.PI) / 180);
    ctx.fillStyle = 'rgba(242,90,43,.62)';
    ctx.fillRect(-44, -13, 88, 26);
    ctx.restore();
    ctx.save();
    ctx.translate(182, -214);
    ctx.rotate((30 * Math.PI) / 180);
    ctx.fillStyle = 'rgba(242,90,43,.62)';
    ctx.fillRect(-44, -13, 88, 26);
    ctx.restore();
    ctx.font = `700 26px ${SERIF}`;
    heavy(clip(title, 320), -160, 160, `700 26px ${SERIF}`, INK, 0.8);
    const polMeta = options.showDetails ? feat.dateLine : String(year);
    ctx.font = `500 14px ${MONO}`;
    label(clip(polMeta, 322), -160, 187, `500 14px ${MONO}`, INK2);
    ctx.font = `400 12.5px ${MONO}`;
    label(clip((feat.exif || []).join('  ·  '), 322), -160, 212, `400 12.5px ${MONO}`, INK2);
    ctx.restore();
    ctx.save();
    ctx.translate(540, 796);
    ctx.rotate((-1.2 * Math.PI) / 180);
    ctx.fillStyle = '#14110D';
    ctx.fillRect(-590, -148, 1180, 296);
    ctx.fillStyle = '#F0E4CF';
    for (let hx = -566; hx <= 552; hx += 46) {
      roundedRect(ctx, hx, -132, 20, 13, 3);
      ctx.fill();
      roundedRect(ctx, hx, 119, 20, 13, 3);
      ctx.fill();
    }
    const g2 = gallery[2] || gallery[0];
    const col1 = collage[1] || collage[0] || {};
    const frames = [
      { img: IMG_COVER, cap: `01 ${D.hero.cover.date || ''} · ${D.hero.cover.caption || ''}` },
      { img: IMG_COLLAGE, cap: `02 ${(col1.caption || '').replace(/\s*\/\s*/g, ' · ')}` },
      { img: IMG_GALLERY, cap: `03 ${g2?.date || D.hero.coverSub.date}` },
    ];
    [-402, -126, 150].forEach((fx, i) => {
      const f = frames[i];
      cover(f.img, fx, -102, 252, 174, 2, 0.5);
      ctx.strokeStyle = 'rgba(240,228,207,.25)';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(fx, -102, 252, 174);
      ctx.font = `500 15px ${MONO}`;
      label(clip(options.showDetails ? f.cap : f.cap.slice(0, 2), 252), fx, 104, `500 15px ${MONO}`, '#F2EADB');
    });
    ctx.restore();
    label(`MY ${year} ALBUM NOTES / 年度相册印记`, 64, 982, `500 16px ${MONO}`, ORANGE);
    heavy(D.persona.flatName, 62, 1044, fitFont(D.persona.flatName, 480, '900', SERIF, 54), INK, 1.8);
    ctx.fillStyle = ORANGE;
    ctx.fillRect(66, 1056, 320, 6);
    label(D.persona.en, 64, 1094, `italic 400 27px ${PLAY}`, ORANGE);
    const rtags = (D.persona.tags || []).slice(0, 3).join('  ');
    label(rtags, 64, 1128, fitFont(rtags, 470, '400', SANS, 18), INK2);
    label(trailHeading, 588, 982, `500 16px ${MONO}`, ORANGE);
    const rcl = visibleCities;
    const r1 = fitJoin(rcl.slice(0, 4).map((c) => `${c.name} ${fmt(c.photos)}`), 430, `500 18px ${SANS}`);
    const r2 = fitJoin(rcl.slice(4).map((c) => `${c.name} ${fmt(c.photos)}`), 430, `400 16px ${SANS}`);
    label(r1 || D.rhythm.peakMonthName + ' · ' + fmt(D.rhythm.peakCount) + ' 张照片', 588, 1018, `500 18px ${SANS}`, INK);
    label(r2 || '', 588, 1048, `400 16px ${SANS}`, INK2);
    const r3 = routeSummary;
    label(r3, 588, 1082, fitFont(r3, 430, '400', SANS, 16), INK2);
    ctx.fillStyle = 'rgba(21,19,16,.22)';
    ctx.fillRect(64, 1152, 952, 1.2);
    paletteStrip(64, 1172, 952, 36, 5);
    const rpals = D.palette.colors.map((c) => `${c.name} ${c.pct}%`).join(' · ');
    label(rpals, 64, 1234, fitFont(rpals, 760, '500', SANS, 15), INK2);
    if (D.palette.colors.length) label('COLOR PALETTE', 1016, 1234, `400 13px ${MONO}`, 'rgba(21,19,16,.55)', 'right');
    ctx.fillStyle = 'rgba(21,19,16,.25)';
    ctx.fillRect(64, 1272, 952, 1.5);
    const roadLine = `${year} 年度报告，${nextYear} 接着拍`;
    heavy(roadLine, 64, 1338, fitFont(roadLine, 850, '900', SERIF, 44), INK, 1.4);
    ctx.beginPath();
    ctx.arc(980, 1322, 27, 0, Math.PI * 2);
    ctx.fillStyle = ORANGE;
    ctx.fill();
    ctx.save();
    ctx.strokeStyle = '#FBF6E9';
    ctx.lineWidth = 3.2;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(969, 1322);
    ctx.lineTo(991, 1322);
    ctx.moveTo(982, 1313);
    ctx.lineTo(991, 1322);
    ctx.lineTo(982, 1331);
    ctx.stroke();
    ctx.restore();
    label('TRAILSNAP · MEMORY LAB', 64, 1388, `500 14px ${MONO}`, INK2);
    label(`${year} · ${fmt(D.totals.photos)} FRAMES / ${routeSummary || locationSummary}`, 1016, 1388, `400 13px ${MONO}`, INK2, 'right');
  } else if (style === 'frame') {
    // A single frame presented like a gallery label: matte, caption, provenance.
    const IMG_F = roadImgs?.[0] || null;
    ctx.fillStyle = PAPER;
    ctx.fillRect(0, 0, W, H);
    grain(7, '21,19,16', 0.8);
    ctx.strokeStyle = 'rgba(21,19,16,.5)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(40, 40, W - 80, H - 80);
    label('FRAME OF THE YEAR / 年度一帧', 72, 96, `500 16px ${MONO}`, ORANGE);
    label(String(year), W - 72, 96, `500 16px ${MONO}`, INK2, 'right');
    // white matte around the photograph
    ctx.fillStyle = '#FBF6E9';
    ctx.fillRect(60, 118, W - 120, 724);
    cover(IMG_F, 72, 130, W - 144, 700, 0, 0.42);
    ctx.strokeStyle = 'rgba(21,19,16,.28)';
    ctx.lineWidth = 1;
    ctx.strokeRect(72, 130, W - 144, 700);
    ctx.font = `400 15px ${MONO}`;
    label(clip(options.showDetails ? feat.dateLine : String(year), 620), 72, 872, `400 15px ${MONO}`, INK2);
    label(feat.code || '', W - 72, 872, `400 15px ${MONO}`, INK2, 'right');
    heavy(title, 72, 950, fitFont(title, W - 144, '900', SERIF, 54), INK, 1.6);
    ctx.font = `400 22px ${SANS}`;
    const descLine = clip(options.message || '', W - 144);
    label(descLine, 72, 998, `400 22px ${SANS}`, INK2);
    // EXIF provenance chips
    let cx = 72;
    const chips = (feat.exif || []).slice(0, 5);
    ctx.font = `500 16px ${MONO}`;
    chips.forEach((t) => {
      const tw = ctx.measureText(t).width + 28;
      if (cx + tw > W - 72) return;
      ctx.strokeStyle = 'rgba(21,19,16,.4)';
      ctx.lineWidth = 1.2;
      roundedRect(ctx, cx, 1030, tw, 40, 4);
      ctx.stroke();
      label(t, cx + 14, 1056, `500 16px ${MONO}`, INK);
      cx += tw + 12;
    });
    ctx.fillStyle = 'rgba(21,19,16,.25)';
    ctx.fillRect(72, 1112, W - 144, 1.2);
    label('YOUR ALBUM NOTES / 相册印记', 72, 1156, `500 15px ${MONO}`, ORANGE);
    heavy(D.persona.flatName, 72, 1210, fitFont(D.persona.flatName, 620, '900', SERIF, 40), INK, 1.2);
    paletteStrip(W - 72 - 300, 1176, 300, 34, 4);
    ctx.fillStyle = 'rgba(21,19,16,.25)';
    ctx.fillRect(72, 1252, W - 144, 1.2);
    label('TRAILSNAP · MEMORY LAB', 72, 1296, `500 14px ${MONO}`, INK2);
    label(`${year} · ${fmt(D.totals.photos)} FRAMES / ${locationSummary}`, W - 72, 1296, `400 13px ${MONO}`, INK2, 'right');
  } else if (style === 'wallpaper') {
    // Phone wallpaper: the year's palette as a full-bleed vertical gradient.
    const cols = D.palette.colors;
    const g = ctx.createLinearGradient(0, 0, 0, H);
    let acc = 0;
    cols.forEach((c, i) => {
      const start = acc / 100;
      acc += c.pct;
      const end = Math.min(1, acc / 100);
      g.addColorStop(Math.max(0, start - (i ? 0.04 : 0)), c.hex);
      g.addColorStop(end, c.hex);
    });
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    grain(11, '255,255,255', 0.5);
    // legibility scrim behind the type
    const scrim = ctx.createLinearGradient(0, H * 0.55, 0, H);
    scrim.addColorStop(0, 'rgba(10,9,8,0)');
    scrim.addColorStop(1, 'rgba(10,9,8,.55)');
    ctx.fillStyle = scrim;
    ctx.fillRect(0, 0, W, H);
    const CREAMT = '#F6EEDF';
    label('TRAILSNAP / ANNUAL COLOR', 64, 116, `500 18px ${MONO}`, 'rgba(246,238,223,.85)');
    label(`${locationSummary} · ${fmt(D.totals.photos)} FRAMES`, W - 64, 116, `400 16px ${MONO}`, 'rgba(246,238,223,.7)', 'right');
    heavy(String(year), 60, 1560, `900 200px ${SERIF}`, CREAMT, 2);
    ctx.fillStyle = ORANGE;
    ctx.fillRect(66, 1596, 220, 8);
    heavy(D.persona.flatName, 64, 1682, fitFont(D.persona.flatName, W - 128, '900', SERIF, 56), CREAMT, 1.4);
    const names = cols.map((c) => `${c.name} ${c.pct}%`).join('  ·  ');
    label(names, 64, 1730, fitFont(names, W - 128, '400', SANS, 20), 'rgba(246,238,223,.8)');
    ctx.fillStyle = 'rgba(246,238,223,.35)';
    ctx.fillRect(64, 1800, W - 128, 1.2);
    label('TRAILSNAP', 64, 1856, `500 15px ${MONO}`, 'rgba(246,238,223,.75)');
    label(`${year} → ${nextYear}`, W - 64, 1856, `400 15px ${MONO}`, 'rgba(246,238,223,.75)', 'right');
  }
}
