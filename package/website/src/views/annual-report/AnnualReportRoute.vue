<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import * as api from '@/api/annualReport'
import { toServerUrl } from '@/config/server'
import TrainTicket from '@/components/TrainTicket.vue'
import ReportPlayer from './index.vue'

const route = useRoute()
const router = useRouter()
const source = { api, toServerUrl, TrainTicket }

function switchYear(year: string) {
  void router.replace({ query: { ...route.query, year } })
}
</script>

<template>
  <ReportPlayer :source="source" :requested-year="Number(route.query.year) || undefined"
    @switch-year="switchYear" @home="router.push('/')" />
</template>
