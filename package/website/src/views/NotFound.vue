<template>
  <main class="auth-page not-found">
    <section class="auth-panel missing-page">
      <div class="missing-image"><img :src="journalCover" alt="" /></div>
      <div class="auth-content">
        <h1 class="journal-page-title">页面未找到</h1>
        <p class="mt-2 text-sm ts-muted">链接可能已失效，或页面已经移动。</p>
        <RouterLink to="/" class="ts-button ts-button-primary missing-home">返回首页 <ArrowUpRight aria-hidden="true" /></RouterLink>
      </div>
    </section>
  </main>
</template>

<script setup lang="ts">
import { ArrowUpRight } from 'lucide-vue-next'
import journalCover from '@/assets/journal-cover.webp'
import './login/auth.css'
</script>

<style scoped>
.missing-page { overflow: hidden; }
.missing-image { aspect-ratio: 2; overflow: hidden; }
.missing-image img { width: 100%; height: 100%; object-fit: cover; }
.missing-home { margin-top: 15px; }
.missing-home svg { width: 16px; height: 16px; }
</style>
