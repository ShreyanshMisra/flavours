/**
 * Pairing score helpers.
 *
 * Scores are IDF-weighted cosine similarity of compound profiles (see
 * etl/scoring.py), so they spread over roughly 0.1–0.95; the stored top-50
 * pairings have a median near 0.32. The bands match the labels the ETL
 * writes into explanations.
 */

export const SCORE_BANDS = [
  { min: 0.5, label: 'Excellent', tier: 'excellent' },
  { min: 0.35, label: 'Strong', tier: 'excellent' },
  { min: 0.2, label: 'Good', tier: 'good' },
  { min: 0, label: 'Moderate', tier: 'moderate' },
];

export function scoreBand(score) {
  return SCORE_BANDS.find((band) => score >= band.min) ?? SCORE_BANDS.at(-1);
}

export function scorePercent(score) {
  return `${Math.round(score * 100)}%`;
}

export const SCORE_COLORS = {
  excellent: '#2b8a3e',
  good: '#e67700',
  moderate: '#868e96',
};
