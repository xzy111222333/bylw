<script setup>
import { computed } from 'vue'
import InfoTip from './InfoTip.vue'

const form = defineModel({ required: true })
const props = defineProps({ taxonomy: { type: Object, required: true }, module: { type: String, required: true } })
const categories = computed(() => props.taxonomy.categories.filter(c => c.module === props.module))
const domains = computed(() => [...new Set(categories.value.map(c => c.group))])
const nodes = computed(() => categories.value.filter(c => c.group === form.value.group))
const node = computed(() => nodes.value.find(c => c.id === form.value.knowledge_id))
const dimensions = computed(() => props.taxonomy.issue_dimensions)
</script>

<template>
  <div class="fields">
    <label>事项性质
      <select v-model="form.issue_status" class="select select-sm" @change="form.manifestation_id = null; form.evidence_precision = null">
        <option v-for="entry in dimensions.issue_status" :key="entry.id" :value="entry.id">{{ entry.name }}</option>
      </select>
    </label>
    <label>领域
      <select v-model="form.group" class="select select-sm" @change="form.knowledge_id = null; form.optional_detail = ''">
        <option value="">未确定</option>
        <option v-for="group in domains" :key="group">{{ group }}</option>
      </select>
    </label>
    <label>知识点
      <select v-model="form.knowledge_id" class="select select-sm" :disabled="!form.group" @change="form.optional_detail = ''">
        <option :value="null">{{ form.group ? '仅到领域' : '未确定' }}</option>
        <option v-for="entry in nodes" :key="entry.id" :value="entry.id">{{ entry.name }}</option>
      </select>
    </label>
    <label>细节
      <select v-model="form.optional_detail" class="select select-sm" :disabled="!node?.optional_details.length">
        <option value="">未指定</option>
        <option v-for="entry in node?.optional_details" :key="entry">{{ entry }}</option>
      </select>
    </label>
    <label>可观察表现
      <select v-model="form.manifestation_id" class="select select-sm" :disabled="form.issue_status !== 'IS01' || ['EP02', 'EP03'].includes(form.evidence_precision)">
        <option :value="null">不明或不适用</option>
        <option v-for="entry in dimensions.observable_manifestation" :key="entry.id" :value="entry.id">{{ entry.name }}</option>
      </select>
    </label>
    <label>证据精度
      <select v-model="form.evidence_precision" class="select select-sm" :disabled="form.issue_status !== 'IS01'" @change="['EP02', 'EP03'].includes(form.evidence_precision) && (form.manifestation_id = null)">
        <option :value="null">{{ form.issue_status === 'IS01' ? '请选择' : '不适用' }}</option>
        <option v-for="entry in dimensions.evidence_precision" :key="entry.id" :value="entry.id">{{ entry.name }}</option>
      </select>
    </label>
    <label class="wide">范围
      <input v-model.trim="form.scope" class="input input-sm" placeholder="如：偶数页" />
    </label>
    <div class="wide">
      判断依据 <InfoTip label="判断依据">表现不明时说明原因，不从结果推测操作方法。</InfoTip>
      <input v-model.trim="form.reason" aria-label="判断依据" class="input input-sm" :placeholder="form.manifestation_id ? '填写判断依据' : '说明表现不明或不适用的原因'" required />
    </div>
  </div>
</template>

<style scoped>
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(135px, 100%), 1fr)); gap: 8px; color: var(--ink-2); font-size: 12px; }
.fields > * { min-width: 0; }
.wide { grid-column: 1 / -1; }
.fields select, .fields input { width: 100%; margin-top: 4px; }
</style>
