/**
 * Ingredient categories: display labels and colors.
 *
 * Ids match etl/normalize.py CATEGORIES, which collapses FlavorDB's 34 raw
 * category strings into these parents. Colors are spaced around the hue
 * wheel so every category is distinguishable, in both themes.
 */

export const CATEGORIES = {
  fruit: { label: 'Fruit', color: '#e64980' },
  vegetable: { label: 'Vegetables', color: '#40c057' },
  herb: { label: 'Herbs', color: '#0ca678' },
  spice: { label: 'Spices', color: '#f76707' },
  seafood: { label: 'Fish & Seafood', color: '#1c7ed6' },
  meat: { label: 'Meat', color: '#c92a2a' },
  dairy: { label: 'Dairy', color: '#fcc419' },
  grain: { label: 'Grains & Cereals', color: '#d4a373' },
  'nut-seed': { label: 'Nuts, Seeds & Legumes', color: '#8d5524' },
  fungus: { label: 'Mushrooms & Fungi', color: '#be4bdb' },
  beverage: { label: 'Beverages', color: '#15aabf' },
  alcohol: { label: 'Alcoholic Drinks', color: '#7048e8' },
  botanical: { label: 'Botanicals & Oils', color: '#94d82d' },
  pantry: { label: 'Pantry & Condiments', color: '#5c677d' },
  prepared: { label: 'Prepared Foods', color: '#f783ac' },
};

const OTHER = { label: 'Other', color: '#adb5bd' };

export function getCategory(id) {
  return CATEGORIES[id?.toLowerCase()] ?? { ...OTHER, label: id || OTHER.label };
}

export function getCategoryColor(id) {
  return getCategory(id).color;
}

export function getCategoryLabel(id) {
  return getCategory(id).label;
}
