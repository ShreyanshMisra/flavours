/**
 * Explore Page
 *
 * Full-screen graph exploration view.
 */

import { useState, useEffect, useMemo } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { SearchBar } from '../components/SearchBar';
import { GraphExplorer } from '../components/GraphExplorer';
import { IngredientCard } from '../components/IngredientCard';
import { useComparison, useGraphData } from '../hooks/useApi';
import { addCompoundBridges, compoundIdOf, isCompoundNode } from '../utils/bridgeGraph';
import api from '../api/client';
import { getCategoryLabel } from '../utils/categories';
import './Explore.css';

export function Explore() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  // The URL (?center=) is the single source of truth for the centre, so
  // deep links, back/forward and "Change" all stay in sync.
  const centerParam = searchParams.get('center');
  const [centerIngredient, setCenterIngredient] = useState(null);
  const [centerError, setCenterError] = useState(null);
  const [selectedNode, setSelectedNode] = useState(null);
  const [minScore, setMinScore] = useState(0.15);
  const [nodeLimit, setNodeLimit] = useState(20);
  const [showCrossLinks, setShowCrossLinks] = useState(true);

  const centerId = centerIngredient?.id;
  const { graphData, loading, error } = useGraphData(centerId, {
    minScore,
    limit: nodeLimit,
  });

  // "Show shared compounds": overlay the molecules linking the centre to the
  // selected neighbour, i.e. why the edge exists (A -> compound <- B)
  const [showBridges, setShowBridges] = useState(false);
  const bridgeTarget = showBridges && selectedNode && !isCompoundNode(selectedNode)
    ? selectedNode.id : null;
  const { comparison } = useComparison(bridgeTarget && centerId, bridgeTarget);
  const displayedGraph = useMemo(() => (
    bridgeTarget && comparison && comparison.ingredient_2.id === bridgeTarget
      ? addCompoundBridges(graphData, centerId, bridgeTarget, comparison.shared_compounds)
      : graphData
  ), [graphData, centerId, bridgeTarget, comparison]);

  // Resolve the centre ingredient whenever the URL changes
  useEffect(() => {
    setSelectedNode(null);
    setCenterError(null);
    if (!centerParam) {
      setCenterIngredient(null);
      return undefined;
    }
    if (centerIngredient?.id === centerParam) return undefined;

    let cancelled = false;
    api.getIngredient(centerParam)
      .then((ing) => { if (!cancelled) setCenterIngredient(ing); })
      .catch(() => {
        if (!cancelled) {
          setCenterIngredient(null);
          setCenterError(`No ingredient called "${centerParam}"`);
        }
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [centerParam]);

  const setCenter = (ingredient) => {
    if (ingredient) setCenterIngredient(ingredient);
    setSearchParams(ingredient ? { center: ingredient.id } : {});
  };

  const handleSelectCenter = (ingredient) => setCenter(ingredient);

  const handleNodeClick = (node) => {
    if (isCompoundNode(node)) {
      navigate(`/compound/${compoundIdOf(node)}`);
    } else if (node.id === centerId) {
      setSelectedNode(null);
    } else {
      setSelectedNode(node);
    }
  };

  const handleRecenter = () => {
    if (selectedNode) setSearchParams({ center: selectedNode.id });
  };

  const handleViewDetails = () => {
    if (selectedNode) {
      navigate(`/ingredient/${selectedNode.id}`);
    }
  };

  return (
    <div className="explore-page">
      {/* Sidebar */}
      <aside className="explore-sidebar">
        <div className="sidebar-section">
          <h3>Center Ingredient</h3>
          {centerIngredient ? (
            <div className="center-ingredient">
              <IngredientCard
                ingredient={centerIngredient}
                showLink={false}
              />
              <button
                className="change-center"
                onClick={() => setCenter(null)}
              >
                Change
              </button>
            </div>
          ) : (
            <SearchBar
              onSelect={handleSelectCenter}
              placeholder="Select center..."
            />
          )}
        </div>

        <div className="sidebar-section">
          <h3>Filters</h3>

          <label className="filter-label">
            Min Pairing Score: {Math.round(minScore * 100)}%
            <input
              type="range"
              min="0.1"
              max="0.6"
              step="0.05"
              value={minScore}
              onChange={(e) => setMinScore(parseFloat(e.target.value))}
            />
          </label>

          <label className="filter-label">
            Max Connections: {nodeLimit}
            <input
              type="range"
              min="5"
              max="50"
              step="5"
              value={nodeLimit}
              onChange={(e) => setNodeLimit(parseInt(e.target.value))}
            />
          </label>

          <label className="filter-toggle">
            <input
              type="checkbox"
              checked={showCrossLinks}
              onChange={(e) => setShowCrossLinks(e.target.checked)}
            />
            Show links between neighbors
          </label>
        </div>

        {selectedNode && (
          <div className="sidebar-section selected-section">
            <h3>Selected</h3>
            <div className="selected-info">
              <strong>{selectedNode.name}</strong>
              <span className="selected-category">{getCategoryLabel(selectedNode.category)}</span>
            </div>
            <div className="selected-actions">
              <button onClick={handleRecenter}>
                Make Center
              </button>
              <button onClick={handleViewDetails}>
                View Details
              </button>
            </div>
            <label className="filter-toggle bridge-toggle">
              <input
                type="checkbox"
                checked={showBridges}
                onChange={(e) => setShowBridges(e.target.checked)}
              />
              Show shared compounds
            </label>
            {bridgeTarget && comparison && (
              <p className="bridge-note">
                {Math.min(8, comparison.shared_count)} of {comparison.shared_count} shared
                compounds, most distinctive first. Click one to open it.
              </p>
            )}
          </div>
        )}

        <div className="sidebar-section">
          <h3>Legend</h3>
          <div className="legend">
            <div className="legend-item">
              <span className="legend-node center" />
              <span>Center ingredient</span>
            </div>
            <div className="legend-item">
              <span className="legend-node" />
              <span>Connected ingredient (colour = category)</span>
            </div>
            <div className="legend-item">
              <span className="legend-line thick" />
              <span>Strong pairing</span>
            </div>
            <div className="legend-item">
              <span className="legend-line thin" />
              <span>Weaker pairing</span>
            </div>
            <div className="legend-item">
              <span className="legend-node compound" />
              <span>Shared compound</span>
            </div>
          </div>
        </div>

        <div className="sidebar-section">
          <h3>Tips</h3>
          <ul className="tips-list">
            <li>Drag nodes to rearrange</li>
            <li>Scroll to zoom in/out</li>
            <li>Click a node to select it</li>
            <li>Thicker lines = stronger pairings</li>
          </ul>
        </div>
      </aside>

      {/* Main Graph Area */}
      <main className="explore-main">
        {centerError && (
          <div className="explore-error">{centerError}</div>
        )}

        {!centerIngredient && !centerError && (
          <div className="explore-empty">
            <h2>Select an ingredient to explore</h2>
            <p>Use the search in the sidebar to choose a starting point</p>
          </div>
        )}

        {loading && (
          <div className="explore-loading">
            Loading graph...
          </div>
        )}

        {error && (
          <div className="explore-error">
            Error loading graph: {error}
          </div>
        )}

        {centerIngredient && !loading && graphData.nodes.length > 0 && (
          <GraphExplorer
            data={displayedGraph}
            onNodeClick={handleNodeClick}
            showCrossLinks={showCrossLinks}
          />
        )}

        {centerIngredient && !loading && graphData.nodes.length <= 1 && (
          <div className="explore-no-connections">
            <h2>No connections found</h2>
            <p>
              Try lowering the minimum score or this ingredient may not have
              strong pairings in our database.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

export default Explore;
