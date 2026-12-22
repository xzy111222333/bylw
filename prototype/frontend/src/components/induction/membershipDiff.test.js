import test from 'node:test'
import assert from 'node:assert/strict'
import { membershipDiff } from './membershipDiff.js'

function edition(groups, noise = []) {
  const categories = Object.entries(groups).map(([id, members]) => ({ id, members }))
  const memberships = categories.flatMap(c => c.members.map(unit_id => ({ unit_id, category_id: c.id, status: 'assigned' })))
  return { categories, memberships: memberships.concat(noise.map(unit_id => ({ unit_id, status: 'noise' }))) }
}

test('renumbering and reordering are not membership changes', () => {
  const rows = membershipDiff(edition({ A: [1, 2], B: [3] }), edition({ A: [3], B: [2, 1] }))
  assert.deepEqual(rows.filter(r => r.changed), [])
})

test('split affects retained members too; noise, additions and omissions stay visible', () => {
  const rows = membershipDiff(edition({ A: [1, 2, 3], B: [4] }, [5, 6, 7]), edition({ A: [1, 2], C: [3], B: [4], D: [5] }, [6, 8]))
  assert.deepEqual(rows.filter(r => r.changed).map(r => r.id), [1, 2, 3, 5, 7, 8])
})
