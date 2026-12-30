import type { AnnualStoryCity } from '../../types/annualStory';
import { CHINA_NATIONAL_SHAPE, WORLD_COUNTRY_SHAPES } from '../../utils/lifeOdysseyWorldGeo';

// Coordinates stay in degrees. The SVG pattern supplies the same dot spacing at every zoom.
export const landPath = [...WORLD_COUNTRY_SHAPES, CHINA_NATIONAL_SHAPE]
  .flatMap(country => country.rings.map(ring => 'M' + ring.map(point => point.join(',')).join('L') + 'Z'))
  .join('');

// Project the reference dots and photo locations into the same pixel viewport.
export function cityMap(cities: AnnualStoryCity[], width: number, height: number, active: string) {
  const list = cities.filter(c => c.id !== 'unknown');
  const geo = list.length > 0 && list.every(c => Number.isFinite(c.lat) && Number.isFinite(c.lng));
  const lats = list.map(c => c.lat ?? 0);
  // Cut the globe at the largest empty interval, keeping Pacific journeys together.
  const ordered = list.map(c => c.lng ?? 0).sort((a, b) => a - b);
  let west = ordered[0] ?? 0;
  let gap = 0;
  ordered.forEach((value, i) => {
    const next = ordered[i + 1] ?? ordered[0] + 360;
    if (next - value > gap) {
      gap = next - value;
      west = ordered[i + 1] ?? ordered[0];
    }
  });
  const span = 360 - gap;
  const lat = geo ? (Math.max(...lats) + Math.min(...lats)) / 2 : 0;
  const lng = west + span / 2;
  const aspect = Math.max(0.01, Math.cos(lat * Math.PI / 180));
  const scale = geo ? Math.min(Math.max(1, width - 76) / Math.max(4, span * aspect),
    Math.max(1, height - 54) / Math.max(3, Math.max(...lats) - Math.min(...lats))) : 1;
  const x = (v: number) => width / 2 + (v + (v < west ? 360 : 0) - lng) * aspect * scale;
  const y = (v: number) => height / 2 - (v - lat) * scale;
  const transform = `translate(${width / 2 - lng * aspect * scale} ${y(0)}) scale(${aspect * scale} ${-scale})`;
  const nodes = list.map(c => ({
    ...c, x: geo ? x(c.lng!) : width * c.x / 1000, y: geo ? y(c.lat!) : height * c.y / 620,
    label: '',
  }));
  const boxes: number[][] = [];
  const size = width < 500 ? 10 : 13;
  const labelOrder = nodes.slice().sort((a,b) => Number(b.id === active) - Number(a.id === active));
  for (const n of labelOrder) {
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
  return { nodes, transform, geo };
}
