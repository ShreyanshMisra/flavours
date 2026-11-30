/**
 * Home Page
 *
 * Landing page: search, quick picks, stats, and a live pairing graph.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { GraphExplorer } from '../components/GraphExplorer';
import { SearchBar } from '../components/SearchBar';
import { useStats } from '../hooks/useApi';
import api from '../api/client';
import './Home.css';

// Ingredients whose neighbourhoods read well to a first-time visitor
const QUICK_PICKS = [
  { id: 'basil', name: 'Basil' },
  { id: 'strawberry', name: 'Strawberry' },
  { id: 'garlic', name: 'Garlic' },
  { id: 'cinnamon', name: 'Cinnamon' },
  { id: 'lemon', name: 'Lemon' },
];

export function Home() {
  const navigate = useNavigate();
  const { data: stats } = useStats();
  const [graphData, setGraphData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // Only the latest request may update the graph: a slow random pick from
  // page load must not overwrite a quick pick the visitor clicked since
  const latestRequest = useRef(0);

  const center = graphData?.nodes?.[0];

  // Load the graph around `centerId`, or a random well-connected ingredient
  const loadGraph = useCallback(async (centerId) => {
    const request = ++latestRequest.current;
    const isLatest = () => request === latestRequest.current;
    setLoading(true);
    setError(null);
    try {
      let id = centerId;
      if (!id) {
        // Centre on an ingredient with real compound data and a real neighbourhood
        const random = await api.getRandomIngredient({ minPairings: 15, includeGeneric: false });
        id = random.id;
      }
      const data = await api.getGraphData(id, { minScore: 0.15, limit: 25 });
      if (isLatest()) setGraphData(data);
    } catch (err) {
      console.error('Failed to load graph:', err);
      if (isLatest()) setError('Could not load the knowledge graph. The server may still be waking up.');
    } finally {
      if (isLatest()) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGraph();
  }, [loadGraph]);

  return (
    <div className="home-page">
      <header className="home-header">
        <h1>Flavour Pairing Knowledge Graph</h1>
        <p>Discover ingredient pairings through shared flavour compounds</p>
      </header>

      <section className="home-search" aria-label="Find an ingredient">
        <SearchBar
          placeholder="Search 935 ingredients, e.g. basil, salmon, coffee..."
          onSelect={(ingredient) => loadGraph(ingredient.id)}
        />
        <div className="quick-picks">
          <span className="quick-picks-label">Try</span>
          {QUICK_PICKS.map((pick) => (
            <button
              key={pick.id}
              className={`quick-pick ${center?.id === pick.id ? 'active' : ''}`}
              onClick={() => loadGraph(pick.id)}
            >
              {pick.name}
            </button>
          ))}
        </div>
      </section>

      {stats && (
        <div className="stats-row">
          <div className="stat-item">
            <span className="stat-value">{stats.ingredients.toLocaleString()}</span>
            <span className="stat-label">Ingredients</span>
          </div>
          <div className="stat-divider" />
          <div className="stat-item">
            <span className="stat-value">{stats.compounds.toLocaleString()}</span>
            <span className="stat-label">Compounds</span>
          </div>
          <div className="stat-divider" />
          <div className="stat-item">
            <span className="stat-value">{stats.pairings.toLocaleString()}</span>
            <span className="stat-label">Pairings</span>
          </div>
        </div>
      )}

      <div className="graph-container">
        {loading && (
          <div className="graph-loading">
            <div className="spinner" aria-label="Loading graph" />
            <span>Loading knowledge graph...</span>
          </div>
        )}

        {!loading && error && (
          <div className="graph-error" role="alert">
            <p>{error}</p>
            <button onClick={() => loadGraph(center?.id)} className="refresh-btn">
              Retry
            </button>
          </div>
        )}

        {!loading && !error && graphData && (
          <>
            <GraphExplorer
              className="frameless"
              data={graphData}
              onNodeClick={(node) => navigate(`/ingredient/${node.id}`)}
            />
            <div className="graph-actions">
              {center && (
                <Link to={`/ingredient/${center.id}`} className="refresh-btn">
                  {center.name} details →
                </Link>
              )}
              <button onClick={() => loadGraph()} className="refresh-btn" aria-label="Load a random ingredient graph">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M23 4v6h-6M1 20v-6h6" />
                  <path d="M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15" />
                </svg>
                Random
              </button>
            </div>
            <p className="graph-hint">Click any node to explore. Drag to rearrange. Scroll to zoom.</p>
          </>
        )}
      </div>
    </div>
  );
}

export default Home;
