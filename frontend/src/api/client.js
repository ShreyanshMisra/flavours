/**
 * API Client for Flavour Pairing API
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

/**
 * Fetch JSON from the API without waiting for the backend to be ready.
 */
async function rawRequest(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;

  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
    ...options,
  });

  if (!response.ok) {
    const error = new Error(`API Error: ${response.status}`);
    error.status = response.status;
    try {
      error.data = await response.json();
    } catch {
      error.data = null;
    }
    throw error;
  }

  return response.json();
}

/**
 * Backend readiness
 *
 * The backend runs on Render's free tier and sleeps after inactivity, so
 * the first request can take 30-60s. waitForBackend() polls /health until
 * it responds. The promise is shared, so the warmup overlay and every data
 * request wait on the same poll, and once the backend is up it resolves
 * immediately.
 */
let backendReadyPromise = null;

export function waitForBackend({ pollInterval = 2500, timeoutMs = 120000 } = {}) {
  if (!backendReadyPromise) {
    backendReadyPromise = (async () => {
      const start = Date.now();
      for (;;) {
        try {
          await rawRequest('/health');
          return true;
        } catch {
          if (Date.now() - start >= timeoutMs) {
            throw new Error('Backend did not wake up in time');
          }
        }
        await new Promise((resolve) => setTimeout(resolve, pollInterval));
      }
    })();
    // Allow another attempt after a failed wait
    backendReadyPromise.catch(() => {
      backendReadyPromise = null;
    });
  }
  return backendReadyPromise;
}

export function resetBackendWait() {
  backendReadyPromise = null;
}

/**
 * Make an API request once the backend is awake.
 *
 * Requests made during a cold start wait for the backend instead of failing
 * and leaving the page empty. If the backend fell asleep again since (the
 * request fails at the network level, with no HTTP status), wait for it to
 * wake and retry once.
 */
async function apiRequest(endpoint, options = {}) {
  await waitForBackend();
  try {
    return await rawRequest(endpoint, options);
  } catch (err) {
    if (err.status !== undefined) throw err; // a real HTTP error, e.g. 404
    resetBackendWait();
    await waitForBackend();
    return rawRequest(endpoint, options);
  }
}

/**
 * API methods
 */
export const api = {
  // Ingredients
  getIngredients: (params = {}) => {
    const searchParams = new URLSearchParams();
    if (params.search) searchParams.set('search', params.search);
    if (params.category) searchParams.set('category', params.category);
    if (params.skip) searchParams.set('skip', params.skip);
    if (params.limit) searchParams.set('limit', params.limit);

    const query = searchParams.toString();
    return apiRequest(`/ingredients${query ? `?${query}` : ''}`);
  },

  getIngredient: (id) => {
    return apiRequest(`/ingredients/${id}`);
  },

  getIngredientCompounds: (id) => {
    return apiRequest(`/ingredients/${id}/compounds`);
  },

  getIngredientPairings: (id, params = {}) => {
    const searchParams = new URLSearchParams();
    if (params.minScore) searchParams.set('min_score', params.minScore);
    if (params.limit) searchParams.set('limit', params.limit);

    const query = searchParams.toString();
    return apiRequest(`/ingredients/${id}/pairings${query ? `?${query}` : ''}`);
  },

  compareIngredients: (id1, id2) => {
    return apiRequest(`/ingredients/${id1}/compare/${id2}`);
  },

  // Compounds
  getCompound: (id) => {
    return apiRequest(`/compounds/${id}`);
  },

  getCompoundIngredients: (id, params = {}) => {
    const searchParams = new URLSearchParams();
    if (params.limit) searchParams.set('limit', params.limit);

    const query = searchParams.toString();
    return apiRequest(`/compounds/${id}/ingredients${query ? `?${query}` : ''}`);
  },

  // Explore
  getCategories: () => {
    return apiRequest('/explore/categories');
  },

  getSurprisePairings: ({ limit, seed } = {}) => {
    const searchParams = new URLSearchParams();
    if (limit) searchParams.set('limit', limit);
    if (seed !== undefined && seed !== null) searchParams.set('seed', seed);

    const query = searchParams.toString();
    return apiRequest(`/explore/surprise${query ? `?${query}` : ''}`);
  },

  getBridges: (ids, { limit } = {}) => {
    const searchParams = new URLSearchParams({ ids: ids.join(',') });
    if (limit) searchParams.set('limit', limit);
    return apiRequest(`/explore/bridge?${searchParams.toString()}`);
  },

  getPath: (source, target) => {
    const searchParams = new URLSearchParams({ source, target });
    return apiRequest(`/explore/path?${searchParams.toString()}`);
  },

  getGraphData: (center, params = {}) => {
    const searchParams = new URLSearchParams();
    searchParams.set('center', center);
    if (params.minScore) searchParams.set('min_score', params.minScore);
    if (params.limit) searchParams.set('limit', params.limit);

    return apiRequest(`/explore/graph?${searchParams.toString()}`);
  },

  getStats: () => {
    return apiRequest('/explore/stats');
  },

  getRandomIngredient: ({ category, minPairings, includeGeneric = true } = {}) => {
    const searchParams = new URLSearchParams();
    if (category) searchParams.set('category', category);
    if (minPairings) searchParams.set('min_pairings', minPairings);
    if (!includeGeneric) searchParams.set('include_generic', 'false');

    const query = searchParams.toString();
    return apiRequest(`/explore/random${query ? `?${query}` : ''}`);
  },

  // Health
  // Never gated on readiness: this is what readiness is checked with
  getHealth: () => {
    return rawRequest('/health');
  },
};

export default api;
