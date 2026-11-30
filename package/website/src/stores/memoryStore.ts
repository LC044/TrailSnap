import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { memoryApi } from '@/api/memory'
import type { MemoryItem, MemoryStatus } from '@/types/memory'

export const useMemoryStore = defineStore('memory', () => {
  const activeStatus = ref<MemoryStatus>('confirmed')
  const items = ref<MemoryItem[]>([])
  const counts = ref({ candidate: 0, confirmed: 0, ignored: 0 })
  const loading = ref(false)
  const listError = ref(false)
  const loadingMore = ref(false)
  const loadMoreError = ref(false)
  const refreshing = ref(false)
  const discovering = ref(false)
  const total = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  let listRequest = 0

  const candidateCount = computed(() => counts.value.candidate)
  const hasMore = computed(() => page.value * pageSize.value < total.value)

  async function fetchCounts() {
    counts.value = await memoryApi.counts()
  }

  async function fetchList(status: MemoryStatus = activeStatus.value, targetPage = page.value, background = false) {
    const request = ++listRequest
    const keepVisible = background && !loading.value && status === activeStatus.value && targetPage === page.value
    activeStatus.value = status
    loading.value = !keepVisible
    refreshing.value = keepVisible
    listError.value = false
    loadingMore.value = false
    loadMoreError.value = false
    try {
      const loaded = new Map<string, MemoryItem>()
      for (let batch = 1; batch <= targetPage; batch++) {
        const data = await memoryApi.list(status, (batch - 1) * pageSize.value, pageSize.value)
        if (request !== listRequest) return
        for (const item of data.items) loaded.set(item.id, item)
        if (batch === targetPage || batch * pageSize.value >= data.total) {
          items.value = [...loaded.values()]
          total.value = data.total
          page.value = batch
          break
        }
      }
    } catch (error) {
      if (request !== listRequest) return
      listError.value = true
      throw error
    } finally {
      if (request === listRequest) {
        loading.value = false
        refreshing.value = false
      }
    }
  }

  async function loadMore() {
    if (loading.value || refreshing.value || loadingMore.value || listError.value || !hasMore.value) return
    const request = ++listRequest
    loadingMore.value = true
    loadMoreError.value = false
    try {
      const data = await memoryApi.list(activeStatus.value, page.value * pageSize.value, pageSize.value)
      if (request !== listRequest) return
      const known = new Set(items.value.map(item => item.id))
      items.value = [...items.value, ...data.items.filter(item => !known.has(item.id))]
      total.value = data.total
      page.value++
    } catch {
      if (request === listRequest) loadMoreError.value = true
    } finally {
      if (request === listRequest) loadingMore.value = false
    }
  }

  async function discover() {
    discovering.value = true
    try {
      const result = await memoryApi.discover()
      await Promise.allSettled([
        activeStatus.value === 'candidate' ? fetchList('candidate', page.value, true) : Promise.resolve(),
        fetchCounts(),
      ])
      return result.created
    } finally {
      discovering.value = false
    }
  }

  async function confirm(id: string) {
    await memoryApi.confirm(id)
    await refreshList()
  }

  async function ignore(id: string) {
    await memoryApi.ignore(id)
    await refreshList()
  }

  async function restore(id: string) {
    await memoryApi.restore(id)
    await refreshList()
  }

  async function refreshList() {
    await Promise.allSettled([fetchList(activeStatus.value, page.value, true), fetchCounts()])
  }

  return {
    activeStatus, items, counts, candidateCount, loading, listError, loadingMore, loadMoreError, hasMore, refreshing,
    discovering, page, fetchCounts, fetchList, loadMore, discover, confirm, ignore, restore,
  }
})
