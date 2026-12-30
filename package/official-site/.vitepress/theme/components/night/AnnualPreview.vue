<template>
  <section id="annual" class="nh-wrap annual" aria-label="年度报告演示">
    <a href="/annual-report" class="preview">
      <img class="horizon" src="/home/d/zhoushan-sunrise.webp" alt="" loading="lazy">
      <div class="copy">
        <p class="nh-kicker"><b>2026</b> / A year in frames</p>
        <h2>这一年，都在相册里。</h2>
        <p class="intro">从黄山的鱼灯到舟山的日出，<wbr>翻一翻这份年度报告。</p>
        <span class="nh-btn primary">看 2026 年度报告 <span class="arr" aria-hidden="true">→</span></span>
      </div>
      <div class="prints" aria-hidden="true">
        <figure><img src="/home/d/suzhou-pingjianglu.webp" alt="" loading="lazy"><figcaption>10.01　苏州 · 平江路</figcaption></figure>
        <figure><img src="/home/d/huangshan-fish-lamp.webp" alt="" loading="lazy"><figcaption>10.02　黄山 · 鱼灯</figcaption></figure>
      </div>
    </a>
  </section>
</template>

<style scoped>
.annual { padding-top: clamp(36px, 7vh, 92px); }
.annual .preview {
  isolation: isolate; position: relative; overflow: hidden; border-radius: var(--radius);
  display: grid; grid-template-columns: 1.4fr 1fr; align-items: center;
  padding: clamp(30px, 5.5vw, 78px); box-shadow: inset 0 0 0 1px var(--line-2);
}
.horizon, .preview::before { position: absolute; inset: 0; width: 100%; height: 100%; z-index: -2; object-fit: cover; object-position: center 52%; }
.preview::before { content: ""; z-index: -1; background: linear-gradient(90deg, #100b09fa, #150c08a6 46%, #190b0130); }
.copy h2 { font: 700 clamp(30px, 3.55vw, 54px)/1.25 var(--display); margin: 20px 0 12px; }
.copy .intro { color: #f5e7da; font-size: clamp(14px, 1.2vw, 17px); margin-bottom: 30px; }
.prints { position: relative; width: 100%; aspect-ratio: 1.5; }
.prints figure {
  width: 52%; position: absolute; left: 2%; top: 6%; padding: 2% 2% 0; background: #fff8ec;
  transform: rotate(-10deg); box-shadow: 0 10px 36px #1509066b; transition: transform .6s var(--ease);
}
.prints img { aspect-ratio: 1 / 1.05; width: 100%; object-fit: cover; }
.prints figcaption { text-align: center; font: 600 clamp(9px, .9vw, 14px)/3 var(--display); color: #31251e; }
.prints figure + figure { top: -4%; left: 46%; transform: rotate(8deg); }
@media (hover: hover) and (prefers-reduced-motion: no-preference) {
  .preview:hover figure:first-child { transform: translateX(-5%) rotate(-13deg); }
  .preview:hover figure + figure { transform: translateY(-3%) rotate(4deg); }
}
@media (max-width: 720px) {
  .annual .preview { grid-template-columns: 1fr; padding: 34px 18px; text-align: center; }
  .preview::before { background: linear-gradient(0deg, #130e0bfb 15%, #190b0144); }
  .prints { grid-row: 1; width: min(85%, 310px); margin: 0 auto 28px; }
  .copy .nh-kicker { justify-content: center; }
  .copy h2 { font-size: clamp(22px, 6.7vw, 35px); margin-top: 12px; }
  .copy .intro { word-break: keep-all; margin-bottom: 18px; }
}
</style>
