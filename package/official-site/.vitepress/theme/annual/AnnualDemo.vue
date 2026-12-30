<script setup lang="ts">
import { useRouter } from 'vitepress'
import ReportPlayer from '../../../../website/src/views/annual-report/index.vue'
import { report, ticketImages } from './report'

const router = useRouter()
</script>

<template>
  <ReportPlayer class="annual-demo" :source="report" @home="router.go('/')">
    <template #intro="{ overview }">
      <a class="home-link" href="/">← 行影集</a>
      <div v-if="overview" class="title-card">
        <p>TRAILSNAP　/　年度相册报告</p>
        <strong>2026</strong>
      </div>
      <small class="notice">行影集 · 演示相册　｜　日期、行程及统计为示例数据</small>
    </template>
    <template #ticket="{ ticket, badge }">
      <article class="souvenir">
        <img :key="ticket.code" :src="ticketImages.get(ticket.code)?.src" :alt="ticketImages.get(ticket.code)?.alt">
        <p>TRAILSNAP　 /　 2026.{{ ticket.date }} <span>{{ badge }}</span></p>
        <strong>{{ ticket.from }} <i>⟶</i> {{ ticket.to }}</strong>
        <p>{{ ticket.code }} <span>{{ ticket.km }} KM</span></p>
      </article>
    </template>
    <template #imprint>
      <img class="imprint" src="/home/p/11.webp" alt="山间的金色暮光">
    </template>
    <template #outro>
      <a class="download" href="/download">下载行影集 ↗</a>
    </template>
  </ReportPlayer>
</template>

<style scoped>
.annual-demo { color-scheme: light; }
.annual-demo :deep(.hero-lede) { text-wrap: balance; }
.annual-demo :deep(.cal-bg img) { filter: brightness(.82) saturate(1.2); }
.annual-demo :deep(.cal-shade) { background: linear-gradient(115deg, #0b1218ed, #0b121881); }
.annual-demo :deep(.years-wall) { grid-template-columns: 1fr; max-width: min(100%, 112dvh); }
.annual-demo :deep(.year-photos) { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
.annual-demo :deep(.year-photo) { max-width: none; aspect-ratio: 1.42; }

/* Fit the 24 prints to the space above the caption and player controls. */
.annual-demo :deep(.report-player .prints) { padding-top: max(2dvh, env(safe-area-inset-top)); }
.annual-demo :deep(.prints .sheet-body) { width: 96%; gap: clamp(6px, 1.2dvh, 14px); }
.annual-demo :deep(.prints .wall-note) { font-size: clamp(14px, 2.5dvh, 26px); line-height: 1.4; }
.annual-demo :deep(.print-wall) {
  container: postcards / size; display: grid; grid-template-columns: repeat(24, 1fr);
  grid-auto-rows: 1fr; gap: clamp(4px, .7vmin, 10px); margin-bottom: clamp(3px, .65vw, 12px);
}
.annual-demo :deep(.wall-print) {
  grid-column: span 6; position: relative; aspect-ratio: auto; min-height: 0;
  width: 100%; height: 100%; transform: rotate(-2.5deg);
}
.annual-demo :deep(.wall-print:nth-child(even)) { transform: rotate(2deg); }
.annual-demo :deep(.wall-print:nth-child(3n)) { transform: rotate(-.8deg); }
.annual-demo :deep(.wall-print:nth-child(5n)) { transform: rotate(3.2deg); }
.annual-demo :deep(.wall-print img) { height: 59%; aspect-ratio: auto; }
.annual-demo :deep(.wall-print span) { font-size: clamp(10px, min(13cqw, 2.1dvh), 26px); }
.annual-demo :deep(.wall-print small) { font-size: clamp(9px, min(11cqw, 1.7dvh), 21px); }
@container postcards (min-aspect-ratio: 3/4) {
  .annual-demo :deep(.wall-print) { grid-column: span 4; }
}
@container postcards (min-aspect-ratio: 3/2) {
  .annual-demo :deep(.wall-print) { grid-column: span 3; }
}
@container postcards (min-aspect-ratio: 3/1) {
  .annual-demo :deep(.wall-print) { grid-column: span 2; }
}
.annual-demo :deep(.wall-enter) { top: auto; bottom: max(7dvh, 42px); }
.annual-demo :deep(.wall-intro:has(.title-card) .wall-enter) { bottom: auto; top: 62%; }
.annual-demo :deep(.wall-card) { padding: 0; }
.annual-demo :deep(.reel-focus img) { max-height: 55cqh; }
.annual-demo :deep(.wall-intro:has(.title-card) .reel-grid) { gap: clamp(3px, .4vw, 8px); }
.home-link, .notice, .title-card { position: absolute; z-index: 1; color: #fffaf0; text-align: center; }
.home-link { top: max(16px, env(safe-area-inset-top)); left: 18px; padding: 7px 16px; background: #100e0c9e; border: 1px solid #fff4; border-radius: 36px; font-size: 14px; z-index: 3; }
.notice { bottom: max(12px, env(safe-area-inset-bottom)); inset-inline: 0; margin: auto; width: fit-content; font-size: 11px; text-shadow: 0 1px 4px #000; pointer-events: none; }
.title-card {
  inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding-bottom: 14dvh; pointer-events: none;
  background: radial-gradient(ellipse at center, #100906d9, #0e090559 65%), linear-gradient(transparent 70%, #0e080488);
}
.title-card p { font: 600 clamp(12px, 1.4vw, 22px) var(--font-mono); letter-spacing: .22em; margin-left: .22em; }
.title-card strong { font: 500 min(29vw, 26dvh) / 1 var(--font-display); letter-spacing: -.065em; padding-right: .065em; }
.souvenir {
  width: min(96cqw, 137cqh, 660px); transform: rotate(-2deg); padding: 2% 2% 3%;
  background: var(--paper-3); color: var(--ink); box-shadow: 0 18px 34px #422c1429;
  container-type: inline-size;
}
.souvenir img { width: 100%; height: 35cqw; object-fit: cover; object-position: center 54%; }
.souvenir p { display: flex; justify-content: space-between; align-items: center; margin: 3cqw 2cqw 0; font: 600 2.8cqw var(--font-mono); }
.souvenir p:last-child { padding-top: 2cqw; border-top: 1px dashed var(--line-strong); }
.souvenir p:first-of-type span { color: #a63c24; border: 3px double; padding: 1cqw 2cqw; transform: rotate(-6deg); }
.souvenir strong { display: flex; justify-content: space-between; align-items: center; padding: 2cqw; font: bold 8.4cqw/1.1 var(--font-serif); }
.souvenir i { font: 5cqw var(--font-sans); }
.imprint { width: 100%; height: clamp(54px, 10dvh, 104px); object-fit: cover; margin-bottom: 12px; }
.annual-demo .download { border-radius: 99px; background: var(--orange); color: var(--ink); font-size: 14px; font-weight: 700; padding: 0 20px; display: inline-flex; align-items: center; }
.annual-demo .download:hover { background: var(--gold); }
@media (max-height: 500px) {
  .imprint { height: 32px; margin-bottom: 5px; }
  .annual-demo :deep(.wall-enter) { padding-block: 5px; bottom: 30px; }
}
@media (max-width: 680px) {
  .annual-demo .download { font-size: 12px; padding-inline: 12px; }
  .annual-demo :deep(.year-row) { flex-direction: column; align-items: start; padding-block: 1.5dvh; }
  .annual-demo :deep(.year-tag span) { display: inline; }
  .annual-demo :deep(.year-photo) { aspect-ratio: .85; }
  .annual-demo :deep(.year-photos) { width: 100%; }
}
@media (max-width: 680px) and (orientation: portrait) {
  .souvenir img { height: min(72cqw, 32dvh); }
}
@media (max-height: 500px) and (orientation: landscape) {
  .annual-demo :deep(.year-photo) { aspect-ratio: 2; }
  .annual-demo :deep(.report-player .overview-collage) { display: block; grid-column: 1; grid-row: 3; height: 35dvh; width: 42dvh; margin: auto; }
  .annual-demo :deep(.overview-stats) { grid-row: 2 / 4; grid-column: 2; }
  .annual-demo :deep(.overview-lead) { text-align: center; }
  .annual-demo :deep(.overview-sub), .annual-demo :deep(.collage-badge) { display: none; }
  .annual-demo :deep(.overview-h2) { font-size: 28px; }
  .annual-demo :deep(.collage-card figcaption) { font-size: 8px; padding: 3px 0; }
  .annual-demo :deep(.collage-card) { padding: 3px; }
  .annual-demo :deep(.rhythm-head), .annual-demo :deep(.palette-head) { grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 6px; }
  .annual-demo :deep(.rhythm-head h2), .annual-demo :deep(.palette-head h2) { font-size: 24px; }
  .annual-demo :deep(.chart-readout img) { height: 64px; width: 90px; }
  .annual-demo :deep(.chart-shell) { padding-block: 4px; }
  .annual-demo :deep(.chart) { height: 25dvh; padding-top: 2px; }
  .annual-demo :deep(.rhythm-insights) { grid-template-columns: repeat(3, 1fr); margin-top: 4px; }
  .annual-demo :deep(.insight) { padding: 4px 12px; }
  .annual-demo :deep(.insight h3), .annual-demo :deep(.insight p) { display: none; }
  .annual-demo :deep(.insight-val) { font-size: 20px; }
  .annual-demo :deep(.swatch) { height: 27dvh; }
  .annual-demo :deep(.swatch-pct) { font-size: 28px; }
  .annual-demo :deep(.swatch-hex) { margin-top: 2px; }
}
</style>
