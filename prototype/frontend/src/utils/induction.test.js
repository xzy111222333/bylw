import assert from 'node:assert/strict'
import test from 'node:test'
import { parseReference, referenceTemplate, structureAgreement } from './induction.js'

const units = ['a','b','c','d'].map(id => ({ id, record_id:id, text:`标题${id}`, start:0, end:3 }))
const scope = [units, 'knowledge', 'Word']
function reference() {
  const data = referenceTemplate(...scope)
  data.independent_human = true
  data.assignments.forEach((row, i) => { row.category_id = i < 2 ? '甲' : '乙' })
  return data
}
function run(ids) {
  return { categories:[{id:1},{id:2}], memberships:ids.map((category_id,i) => ({
    category_id, status:'assigned', unit_id:units[i].id,
  })) }
}

test('independent reference requires exact scope, evidence and a single label per unit', () => {
  for (const change of [d => { d.independent_human = false }, d => { d.module = 'PPT' },
    d => { d.assignments[0].text = '改写' }, d => { d.assignments[1] = d.assignments[0] },
    d => { d.assignments[0].category_id = ' ' }, d => d.assignments.pop()]) {
    const data = reference()
    change(data)
    assert.throws(() => parseReference(data, ...scope))
  }
})

test('partition agreement ignores label names and never drops incomplete predictions', () => {
  const labels = parseReference(reference(), ...scope)
  assert.deepEqual(structureAgreement(run([2,2,1,1]), labels), {ari:1, precision:1, recall:1, f1:1})
  const crossed = structureAgreement(run([1,2,1,2]), labels)
  assert.ok(Math.abs(crossed.ari + 0.5) < 1e-10)
  assert.equal(crossed.f1, 0.5)
  assert.equal(structureAgreement(run([1,2,2]), labels), null)
  assert.equal(structureAgreement(run([1,2,2,3]), labels), null)
  const noisy = run([1,1,2,2])
  noisy.memberships[1].status = 'noise'
  assert.equal(structureAgreement(noisy, labels), null)
  assert.equal(structureAgreement(run([1,1,2,2]), null), null)
})
