<script setup lang="ts">
const devices = [
  { n: '手机', a: 0, icon: 'M8 3h8a1.5 1.5 0 0 1 1.5 1.5v15A1.5 1.5 0 0 1 16 21H8a1.5 1.5 0 0 1-1.5-1.5v-15A1.5 1.5 0 0 1 8 3Zm3 15h2' },
  { n: '相机', a: 90, icon: 'M4 8h3l1.5-2h7L17 8h3v11H4Zm8 9a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z' },
  { n: '电脑', a: 180, icon: 'M4 5h16v10H4Zm-2 13h20' },
  { n: '平板', a: 270, icon: 'M6 3h12v18H6Zm5 15h2' },
]
</script>

<template>
  <div class="orbit" data-r aria-hidden="true">
    <span class="orb r1"></span><span class="orb r2"></span><span class="orb r3"></span>
    <div class="spin">
      <div v-for="(d, i) in devices" :key="d.n" class="spoke" :style="{ '--a': d.a + 'deg', '--i': i }">
        <i class="packet"></i><i class="packet late"></i>
        <span class="dev"><svg viewBox="0 0 24 24"><path :d="d.icon" /></svg><small>{{ d.n }}</small></span>
      </div>
    </div>
    <div class="core">
      <svg viewBox="0 0 24 24"><path d="M3 11 12 4l9 7M5.5 9.5V20h13V9.5M10 20v-5.5h4V20" /></svg>
      <b>你的 NAS</b>
      <small>照片 · 索引 · AI</small>
    </div>
    <div class="cloud">
      <svg viewBox="0 0 24 24"><path d="M7 18h10a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.2 9.1 4.5 4.5 0 0 0 7 18Z" /><path class="x" d="M4 4l16 16" /></svg>
      <small>第三方云相册</small>
    </div>
  </div>
</template>

<style scoped>
.orbit { --s: min(520px, 86vw); position: relative; width: var(--s); height: var(--s); margin: 0 auto; }
.orb { position: absolute; left: 50%; top: 50%; border-radius: 50%; border: 1px solid var(--line); transform: translate(-50%, -50%); }
.r1 { width: 36%; height: 36%; border-color: rgba(var(--amber-rgb), 0.25); box-shadow: 0 0 80px rgba(var(--amber-rgb), 0.12) inset; }
.r2 { width: 68%; height: 68%; border-style: dashed; }
.r3 { width: 100%; height: 100%; border-color: rgba(255, 255, 255, 0.04); }
.spin { position: absolute; inset: 0; animation: spin 60s linear infinite; }
.spoke { position: absolute; left: 50%; top: 50%; width: 34%; height: 0; transform-origin: 0 0; transform: rotate(var(--a)); }
.spoke::before { content: ''; position: absolute; left: 0; right: 0; top: 0; height: 1px; background: linear-gradient(90deg, rgba(var(--amber-rgb), 0.5), rgba(255, 255, 255, 0.08)); }
.packet { position: absolute; top: -2.5px; left: 0; width: 5px; height: 5px; border-radius: 50%; background: var(--amber); box-shadow: 0 0 10px var(--amber); animation: flow 2.8s var(--ease-io) infinite; animation-delay: calc(var(--i) * 0.6s); }
.packet.late { animation-delay: calc(var(--i) * 0.6s + 1.4s); }
@keyframes flow { from { left: 100%; opacity: 0; } 15% { opacity: 1; } 85% { opacity: 1; } to { left: 18%; opacity: 0; } }
.dev { position: absolute; right: 0; top: 0; display: grid; justify-items: center; gap: 4px; transform: translate(50%, -50%) rotate(calc(var(--a) * -1)); }
.dev svg { width: 54px; height: 54px; padding: 14px; border-radius: 50%; background: #14141a; border: 1px solid var(--line-2); fill: none; stroke: var(--text); stroke-width: 1.5; stroke-linejoin: round; stroke-linecap: round; animation: spin 60s linear infinite reverse; }
.dev small { font-size: 12px; color: var(--dim); animation: spin 60s linear infinite reverse; }
.core { position: absolute; left: 50%; top: 50%; display: grid; justify-items: center; gap: 2px; width: 28%; aspect-ratio: 1; align-content: center; transform: translate(-50%, -50%); border-radius: 50%;
  background: radial-gradient(circle at 50% 35%, #2a1a10, #120c08 70%); border: 1px solid rgba(var(--amber-rgb), 0.5); box-shadow: 0 0 60px rgba(var(--amber-rgb), 0.25), 0 0 0 10px rgba(var(--amber-rgb), 0.04); }
.core svg { width: 30px; height: 30px; fill: none; stroke: var(--amber); stroke-width: 1.6; stroke-linejoin: round; stroke-linecap: round; }
.core b { font-size: 15px; margin-top: 4px; }
.core small { font-size: 11px; color: var(--mute); }
.cloud { position: absolute; right: 2%; top: 4%; display: grid; justify-items: center; gap: 4px; opacity: 0.7; }
.cloud svg { width: 46px; height: 46px; fill: none; stroke: var(--mute); stroke-width: 1.4; }
.cloud .x { stroke: var(--coral); stroke-width: 1.8; }
.cloud small { font-size: 11px; color: var(--mute); text-decoration: line-through; }
@keyframes spin { to { transform: rotate(360deg); } }
.spoke .dev { animation: none; }
</style>
