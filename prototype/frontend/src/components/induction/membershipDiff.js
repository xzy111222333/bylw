// Category IDs and names are local to a run. An unchanged group has a single
// intersection covering both sets, regardless of renumbering or member order.
export function membershipDiff(before, after) {
  const index = version => {
    const cards = new Map(version.categories.map(c => [c.id, c]))
    return new Map(version.memberships.map(m => [m.unit_id, {
      card: cards.get(m.category_id), status: m.status,
    }]))
  }
  const left = index(before)
  const right = index(after)
  const overlaps = new Map()
  for (const [id, { card }] of left) {
    const other = right.get(id)?.card
    if (!card || !other) continue
    if (!overlaps.has(card)) overlaps.set(card, new Map())
    const counts = overlaps.get(card)
    counts.set(other, (counts.get(other) || 0) + 1)
  }
  const rows = []
  for (const id of new Set([...left.keys(), ...right.keys()])) {
    const a = left.get(id)
    const b = right.get(id)
    const overlap = overlaps.get(a?.card)?.get(b?.card)
    const changed = a?.card && b?.card
      ? overlap !== a.card.members.length || overlap !== b.card.members.length
      : a?.status !== b?.status || Boolean(a?.card) !== Boolean(b?.card)
    rows.push({ id, before: a, after: b, changed })
  }
  return rows
}
