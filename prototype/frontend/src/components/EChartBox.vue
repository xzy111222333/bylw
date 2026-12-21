<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '240px' },
})
const emit = defineEmits(['chart-click'])
const el = ref(null)
let chart = null
let ro = null

function render() {
  if (!el.value || !props.option) return
  if (!chart) {
    chart = echarts.init(el.value)
    chart.on('click', params => emit('chart-click', params))
  }
  chart.setOption(props.option, { notMerge: true })
}

onMounted(() => {
  render()
  if (typeof ResizeObserver !== 'undefined' && el.value) {
    ro = new ResizeObserver(() => {
      if (chart) chart.resize()
    })
    ro.observe(el.value)
  }
})

watch(() => props.option, () => render(), { deep: true })

onBeforeUnmount(() => {
  if (ro) ro.disconnect()
  if (chart) {
    chart.dispose()
    chart = null
  }
})
</script>

<template>
  <div ref="el" class="echart-box" :style="{ height, width: '100%' }"></div>
</template>

<style scoped>
.echart-box { min-width: 0; }
</style>
