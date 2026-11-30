/**
 * Custom hooks for API data fetching
 *
 * Every hook ignores responses that arrive after its inputs changed (or the
 * component unmounted), so switching quickly between ingredients never
 * shows the previous one's data.
 */

import { useState, useEffect } from 'react';
import api from '../api/client';

/**
 * Run `load` whenever `key` changes; track loading/error/data.
 * `load` may return null to mean "nothing to load".
 */
function useLoader(key, load, initialData = null) {
  const [state, setState] = useState({ data: initialData, loading: true, error: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const promise = load();
    if (!promise) {
      setState({ data: initialData, loading: false, error: null });
      return undefined;
    }

    setState((prev) => ({ ...prev, loading: true, error: null }));
    promise
      .then((data) => {
        if (!cancelled) setState({ data, loading: false, error: null });
      })
      .catch((err) => {
        if (!cancelled) setState((prev) => ({ ...prev, loading: false, error: err.message || 'An error occurred' }));
      });

    return () => { cancelled = true; };
    // `load` is recreated every render; `key` captures what it depends on
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);

  return { ...state, refetch: () => setAttempt((n) => n + 1) };
}

/**
 * Ingredient details, its compounds and its pairings
 */
export function useIngredient(id) {
  const { data, loading, error } = useLoader(id, () => (
    id
      ? Promise.all([
        api.getIngredient(id),
        api.getIngredientCompounds(id),
        api.getIngredientPairings(id, { limit: 20 }),
      ])
      : null
  ));

  const [ingredient, compounds, pairings] = data ?? [null, [], []];
  return { ingredient, compounds, pairings, loading, error };
}

/**
 * Comparison of two ingredients
 */
export function useComparison(id1, id2) {
  const { data, loading, error } = useLoader(
    `${id1}|${id2}`,
    () => (id1 && id2 ? api.compareIngredients(id1, id2) : null),
  );
  return { comparison: data, loading: Boolean(id1 && id2) && loading, error };
}

const EMPTY_GRAPH = { nodes: [], links: [] };

/**
 * Graph data centred on an ingredient
 */
export function useGraphData(centerId, { minScore, limit } = {}) {
  const { data, loading, error, refetch } = useLoader(
    `${centerId}|${minScore}|${limit}`,
    () => (centerId ? api.getGraphData(centerId, { minScore, limit }) : null),
    EMPTY_GRAPH,
  );
  return { graphData: data ?? EMPTY_GRAPH, loading: Boolean(centerId) && loading, error, refetch };
}

/**
 * Ingredient categories with counts
 */
export function useCategories() {
  return useLoader('categories', () => api.getCategories());
}

/**
 * Database stats
 */
export function useStats() {
  return useLoader('stats', () => api.getStats());
}

/**
 * Ingredient search with debouncing
 */
export function useSearch(initialQuery = '') {
  const [query, setQuery] = useState(initialQuery);
  const [debouncedQuery, setDebouncedQuery] = useState(initialQuery);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => clearTimeout(timer);
  }, [query]);

  const { data, loading } = useLoader(debouncedQuery, () => (
    debouncedQuery
      ? api.getIngredients({ search: debouncedQuery, limit: 10 }).catch(() => [])
      : null
  ), []);

  return { query, setQuery, results: data ?? [], loading };
}

/**
 * A flavour compound and every ingredient that contains it
 */
export function useCompound(id) {
  const { data, loading, error } = useLoader(id, () => (
    id
      ? Promise.all([api.getCompound(id), api.getCompoundIngredients(id, { limit: 1000 })])
      : null
  ));
  const [compound, ingredients] = data ?? [null, []];
  return { compound, ingredients, loading, error };
}

/**
 * Flavour bridge for 2-3 ingredients, plus the chemical path when exactly 2
 */
export function useFlavourBridge(ids) {
  const key = ids.join(',');
  const { data, loading, error } = useLoader(key, () => {
    if (ids.length < 2) return null;
    return Promise.all([
      api.getBridges(ids, { limit: 8 }),
      ids.length === 2 ? api.getPath(ids[0], ids[1]) : Promise.resolve(null),
    ]);
  });
  const [bridges, path] = data ?? [[], null];
  return { bridges, path, loading: ids.length >= 2 && loading, error };
}

/**
 * Surprise pairings; a new seed reshuffles them
 */
export function useSurprisePairings(seed, limit = 6) {
  const { data, loading, error } = useLoader(`${seed}|${limit}`, () => (
    api.getSurprisePairings({ seed, limit })
  ));
  return { pairings: data ?? [], loading, error };
}
