/**
 * Compound display helpers.
 *
 * FlavorDB records which compounds an ingredient contains, not how much, so
 * the UI shows how distinctive each compound is: how many of the dataset's
 * ingredients contain it.
 */

/** Rarity band for a compound found in `count` ingredients. */
export function compoundRarity(count) {
  if (count == null) return null;
  if (count <= 5) return { label: 'Rare', level: 'rare' };
  if (count <= 50) return { label: 'Distinctive', level: 'distinctive' };
  if (count <= 300) return { label: 'Common', level: 'common' };
  return { label: 'Ubiquitous', level: 'ubiquitous' };
}

export function ingredientCountLabel(count) {
  if (count == null) return '';
  return count === 1 ? 'Only in this ingredient' : `Found in ${count} ingredients`;
}
