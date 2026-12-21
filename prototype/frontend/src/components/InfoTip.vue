<script setup>
import { useId } from 'vue'
import { Info } from 'lucide-vue-next'

defineProps({ label: { type: String, required: true } })
const id = useId()

function position(event) {
  const tip = event.currentTarget
  if (!tip.matches(':popover-open')) return
  const anchor = tip.previousElementSibling.getBoundingClientRect()
  const left = Math.min(anchor.left, document.documentElement.clientWidth - tip.offsetWidth - 12)
  const above = anchor.bottom + tip.offsetHeight + 12 > window.innerHeight
  tip.style.left = `${Math.max(12, left)}px`
  tip.style.top = `${above ? anchor.top - tip.offsetHeight - 6 : anchor.bottom + 6}px`
}
</script>

<template>
  <button type="button" class="info-trigger" :aria-label="label" :popovertarget="id" @click.stop>
    <Info :size="15" />
  </button>
  <span :id="id" popover class="info-bubble" @toggle="position" @click.stop><slot /></span>
</template>

<style scoped>
.info-trigger { display: inline-grid; place-items: center; vertical-align: middle; width: 24px; height: 24px; flex: none; padding: 0; border: none; background: transparent; color: var(--muted); cursor: pointer; border-radius: 50%; }
.info-trigger:hover, .info-trigger:focus-visible { color: var(--primary); background: var(--primary-soft); }
.info-bubble { position: fixed; inset: auto; margin: 0; max-width: min(280px, 100vw - 24px); padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; box-shadow: var(--shadow-md); color: var(--ink-2); font-size: 13px; font-weight: 400; line-height: 1.6; text-align: left; white-space: normal; }
</style>
