import type { AnnualStoryCity } from '@/types/annualStory';
import china from './china-dots.json';

// Project the reference dots and photo locations into the same pixel viewport.
export function cityMap(cities: AnnualStoryCity[], width: number, height: number, active: string) {
  const list = cities.filter(c => c.id !== 'unknown');
  const geo = list.length && list.every(c => c.lat != null && c.lng != null);
  const lats = list.map(c => c.lat ?? 0);
  const lngs = list.map(c => c.lng ?? 0);
  const lat = (Math.max(...lats) + Math.min(...lats)) / 2;
  const lng = (Math.max(...lngs) + Math.min(...lngs)) / 2;
  const aspect = Math.cos(lat * Math.PI / 180);
  const scale = Math.min((width - 76) / Math.max(4, (Math.max(...lngs) - Math.min(...lngs)) * aspect),
    (height - 54) / Math.max(3, Math.max(...lats) - Math.min(...lats)));
  const x = (v: number) => width / 2 + (v - lng) * aspect * scale;
  const y = (v: number) => height / 2 - (v - lat) * scale;
  let land = '';
  if (geo) {
    for (let i = 0; i < china.dots.length; i += 2) {
      const a = x(china.dots[i]), b = y(china.dots[i + 1]);
      if (a > 0 && a < width && b > 0 && b < height) land += 'M' + a.toFixed(1) + ' ' + b.toFixed(1) + 'h.1';
    }
  }
  const nodes = list.map(c => ({
    ...c, x: geo ? x(c.lng!) : width * c.x / 1000, y: geo ? y(c.lat!) : height * c.y / 620,
    label: '',
  }));
  const boxes: number[][] = [];
  const size = width < 500 ? 10 : 13;
  const ordered = nodes.slice().sort((a,b) => Number(b.id === active) - Number(a.id === active));
  for (const n of ordered) {
    const w = size * n.name.length + 8;
    for (const [pos, dx, dy] of [['top',0,-19],['bottom',0,19],['right',w/2+11,0],['left',-w/2-11,0]] as const) {
      const a = n.x + dx, b = n.y + dy;
      if (a < w/2 || a > width-w/2 || b < 9 || b > height-9) continue;
      if (boxes.some(([l,t,r,d]) => l < a+w/2 && r > a-w/2 && t < b+10 && d > b-10)) continue;
      if (n.id !== active && nodes.some(p => Math.abs(p.x-a) < w/2+4 && Math.abs(p.y-b) < 12)) continue;
      n.label = pos;
      boxes.push([a-w/2,b-10,a+w/2,b+10]);
      break;
    }
  }
  return { nodes, land, radius: Math.min(3, Math.max(1, scale * .065)) };
}
