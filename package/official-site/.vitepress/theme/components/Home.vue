<script setup lang="ts">
import { computed } from 'vue'
import { useData } from 'vitepress'
import NightHome from './night/NightHome.vue'
import LegacyHome from './LegacyHome.vue'
const { lang } = useData()
const english = computed(() => lang.value.startsWith('en'))
</script>
<template><LegacyHome v-if="english" /><NightHome v-else /></template>
