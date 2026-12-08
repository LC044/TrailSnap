<template>
  <div ref="container" class="footprint-trend" role="img" :aria-label="description" />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { graphic, init, use, type EChartsType } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { injectTheme } from '@/composables/useTheme'
import type { FootprintData } from '@/types/footprint'

use([BarChart, GridComponent, TooltipComponent, CanvasRenderer])

const props = defineProps<{ items: FootprintData['timeline']; year: number | null }>()
const emit = defineEmits<{ select: [year: number | null] }>()
const { currentTheme } = injectTheme()
const container = ref<HTMLElement>()
const description = computed(() => props.items.map(item => `${item.year}年 ${item.city_count}城 ${item.photo_count}张照片`).join('，'))

let chart: EChartsType | undefined
let observer: ResizeObserver | undefined

function render() {
  if (!chart) return
  const primary = currentTheme.value.primary
  const items = props.items
  chart.setOption({
    animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    animationDuration: 420,
    animationEasing: 'cubicOut',
    grid: { top: 14, right: 4, bottom: 22, left: 4 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: 'rgba(8, 15, 28, 0.92)',
      borderColor: 'rgba(255, 255, 255, 0.14)',
      borderWidth: 1,
      padding: [8, 12],
      textStyle: { color: '#f1f5f9', fontSize: 11 },
      axisPointer: {
        type: 'shadow',
        shadowStyle: { color: 'rgba(255, 255, 255, 0.04)' },
      },
      formatter: (params: any) => {
        const first = Array.isArray(params) ? params[0] : params
        const idx = first?.dataIndex ?? 0
        const row = items[idx]
        if (!row) return ''
        return `
          <div style="font-weight:600;color:#ffe29e;margin-bottom:3px">${row.year} 年行影印记</div>
          <div style="display:flex;gap:12px;color:#cbd5e1">
            <span>点亮 <strong style="color:#fff">${row.city_count}</strong> 城</span>
            <span>珍藏 <strong style="color:#fff">${row.photo_count.toLocaleString('zh-CN')}</strong> 张</span>
          </div>
        `
      },
    },
    xAxis: {
      type: 'category',
      data: items.map(item => String(item.year)),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: '#94a3b8',
        fontSize: 9.5,
        margin: 8,
        interval: items.length > 10 ? 'auto' : 0,
      },
    },
    yAxis: {
      type: 'value',
      show: false,
    },
    series: [
      {
        type: 'bar',
        name: '照片',
        barMaxWidth: 16,
        barMinHeight: 4,
        showBackground: true,
        backgroundStyle: {
          color: 'rgba(255, 255, 255, 0.035)',
          borderRadius: [5, 5, 2, 2],
        },
        data: items.map(item => {
          const isSelected = props.year === item.year
          const dimmed = props.year !== null && !isSelected
          const fill = isSelected
            ? new graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: '#ffe4a3' },
              { offset: 1, color: '#f59e0b' },
            ])
            : new graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: primary },
              { offset: 1, color: 'rgba(56, 189, 248, 0.25)' },
            ])
          return {
            value: item.photo_count,
            itemStyle: {
              color: fill,
              opacity: dimmed ? 0.26 : 0.95,
              borderRadius: [5, 5, 2, 2],
            },
          }
        }),
      },
    ],
  })
}

onMounted(() => {
  if (!container.value) return
  chart = init(container.value)
  chart.on('click', params => {
    const clickedYear = Number(params.name)
    if (!Number.isFinite(clickedYear)) return
    emit('select', props.year === clickedYear ? null : clickedYear)
  })
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(container.value)
  render()
})

watch(() => [props.items, props.year, currentTheme.value.primary], render)
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>

<style scoped>
.footprint-trend {
  width: 100%;
  height: 122px;
  cursor: pointer;
}
</style>
