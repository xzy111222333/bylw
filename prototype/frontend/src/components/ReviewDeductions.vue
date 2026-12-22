<script setup>
import { ref } from 'vue'
import InfoTip from './InfoTip.vue'

const props = defineProps({ groups: Array, items: Array, saving: Boolean })
const emit = defineEmits(['save'])
const draft = ref(null)
function start() {
  draft.value = props.groups.map(group => ({ ...group, item_ids: [...group.item_ids] }))
}
function add() {
  draft.value.push({ amount: null, evidence: '', item_ids: [] })
}
function submit() {
  emit('save', draft.value.map(({ id, amount, evidence, item_ids }) => ({
    id, amount: amount === '' ? null : amount, evidence, item_ids,
  })))
}
</script>

<template>
  <section class="deductions">
    <div class="bar">
      <strong>扣分组（{{ groups.length }}）</strong>
      <InfoTip label="扣分组规则">按当前来源关联事项。多项共享同一笔扣分，不均摊。明确不扣填 0，未提留空。</InfoTip>
      <button v-if="!draft" type="button" class="btn btn-sm" @click="start">管理扣分组</button>
    </div>
    <template v-if="!draft">
      <div v-for="group in groups" :key="group.id" class="summary">
        <b>{{ group.kind === 'shared' ? '共享' : '单项' }} · {{ group.amount == null ? '未提' : `扣 ${group.amount} 分` }}</b>
        {{ group.item_ids.join('、') }} {{ group.evidence }}
      </div>
    </template>
    <form v-else @submit.prevent="submit">
      <fieldset v-for="(group, idx) in draft" :key="group.id || idx">
        <legend>第 {{ idx + 1 }} 组 · {{ group.item_ids.length > 1 ? '共享' : '单项' }}</legend>
        <label v-for="it in items" :key="it.id" class="choice">
          <input v-model="group.item_ids" type="checkbox" :value="it.id" :disabled="draft.some(other => other !== group && other.item_ids.includes(it.id))" />
          {{ it.id }} · {{ it.evidence }}
        </label>
        <div class="bar">
          <label>扣分 <input v-model.number="group.amount" class="input input-sm amount" type="number" min="0" step="any" placeholder="未提" /></label>
          <label>证据 <input v-model.trim="group.evidence" class="input input-sm" placeholder="连续原文（可选）" /></label>
          <button type="button" class="btn btn-danger-soft btn-sm" @click="draft.splice(idx, 1)">移除组</button>
        </div>
      </fieldset>
      <div class="bar">
        <button type="button" class="btn btn-sm" @click="add">新增扣分组</button>
        <button class="btn btn-primary btn-sm" :disabled="saving || draft.some(group => !group.item_ids.length)">保存扣分组</button>
        <button type="button" class="btn btn-sm" @click="draft = null">取消</button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.deductions, form { display: grid; gap: 8px; font-size: 12px; min-width: 0; overflow-wrap: anywhere; }
.bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
fieldset { border: 1px solid var(--border); border-radius: 8px; min-width: 0; margin: 0; padding: 10px; }
.choice { display: flex; align-items: baseline; gap: 5px; margin-bottom: 6px; cursor: pointer; }
.amount { width: 88px; }
.bar input { max-width: 100%; }
.summary { color: var(--ink-2); }
</style>
