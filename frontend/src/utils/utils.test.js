import { describe, expect, it } from 'vitest';
import { CATEGORIES, getCategoryColor, getCategoryLabel } from './categories';
import { scoreBand, scorePercent } from './score';
import { compoundRarity, ingredientCountLabel } from './compounds';

describe('categories', () => {
  it('gives every category a distinct color', () => {
    const colors = Object.values(CATEGORIES).map((c) => c.color);
    expect(new Set(colors).size).toBe(colors.length);
  });

  it('covers the 15 categories the ETL produces', () => {
    // Must match etl/normalize.py CATEGORIES (minus "other")
    expect(Object.keys(CATEGORIES).sort()).toEqual([
      'alcohol', 'beverage', 'botanical', 'dairy', 'fruit', 'fungus', 'grain',
      'herb', 'meat', 'nut-seed', 'pantry', 'prepared', 'seafood', 'spice', 'vegetable',
    ]);
  });

  it('falls back for unknown categories', () => {
    expect(getCategoryLabel('mystery')).toBe('mystery');
    expect(getCategoryColor('mystery')).toBe('#adb5bd');
    expect(getCategoryLabel('seafood')).toBe('Fish & Seafood');
  });
});

describe('score', () => {
  it('bands scores like the ETL explanations', () => {
    expect(scoreBand(0.6).label).toBe('Excellent');
    expect(scoreBand(0.4).label).toBe('Strong');
    expect(scoreBand(0.25).label).toBe('Good');
    expect(scoreBand(0.12).label).toBe('Moderate');
  });

  it('formats percentages', () => {
    expect(scorePercent(0.4592)).toBe('46%');
  });
});

describe('compounds', () => {
  it('labels rarity', () => {
    expect(compoundRarity(1).label).toBe('Rare');
    expect(compoundRarity(30).label).toBe('Distinctive');
    expect(compoundRarity(624).label).toBe('Ubiquitous');
    expect(compoundRarity(null)).toBeNull();
  });

  it('describes ingredient counts', () => {
    expect(ingredientCountLabel(1)).toBe('Only in this ingredient');
    expect(ingredientCountLabel(12)).toBe('Found in 12 ingredients');
  });
});
