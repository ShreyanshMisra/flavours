/**
 * Compare Page
 *
 * Side-by-side comparison of two ingredients.
 */

import { useState, useEffect, useMemo } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { SearchBar } from '../components/SearchBar';
import { IngredientCard } from '../components/IngredientCard';
import { CompoundBadge } from '../components/CompoundBadge';
import { GraphExplorer } from '../components/GraphExplorer';
import { buildBridgeGraph, compoundIdOf, isCompoundNode } from '../utils/bridgeGraph';
import { scoreBand, scorePercent, SCORE_COLORS } from '../utils/score';
import { useComparison } from '../hooks/useApi';
import api from '../api/client';
import './Compare.css';

export function Compare() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [ingredient1, setIngredient1] = useState(null);
  const [ingredient2, setIngredient2] = useState(null);
  const [showAllShared, setShowAllShared] = useState(false);
  const [view, setView] = useState('list');
  const navigate = useNavigate();

  const SHARED_PREVIEW = 24;
  const BRIDGE_COMPOUNDS = 12;

  const { comparison, loading, error } = useComparison(
    ingredient1?.id,
    ingredient2?.id
  );

  const bridgeGraph = useMemo(() => (
    comparison && comparison.shared_compounds.length > 0
      ? buildBridgeGraph(
        comparison.ingredient_1, comparison.ingredient_2,
        comparison.shared_compounds, BRIDGE_COMPOUNDS,
      )
      : null
  ), [comparison]);

  // Load ingredients from URL params on mount. Until that finishes, the
  // URL is not touched, so a deep link isn't erased while it loads.
  const [paramsLoaded, setParamsLoaded] = useState(false);

  useEffect(() => {
    const load = (id) => (id ? api.getIngredient(id).catch(() => null) : Promise.resolve(null));
    Promise.all([load(searchParams.get('ing1')), load(searchParams.get('ing2'))])
      .then(([ing1, ing2]) => {
        if (ing1) setIngredient1(ing1);
        if (ing2) setIngredient2(ing2);
      })
      .finally(() => setParamsLoaded(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep the URL in sync with the selection (after the initial load)
  useEffect(() => {
    if (!paramsLoaded) return;
    const params = new URLSearchParams();
    if (ingredient1) params.set('ing1', ingredient1.id);
    if (ingredient2) params.set('ing2', ingredient2.id);
    setSearchParams(params, { replace: true });
  }, [paramsLoaded, ingredient1, ingredient2, setSearchParams]);

  // A new pair starts with the short list of shared compounds
  useEffect(() => {
    setShowAllShared(false);
  }, [ingredient1?.id, ingredient2?.id]);

  const handleSelect1 = (ingredient) => {
    setIngredient1(ingredient);
  };

  const handleSelect2 = (ingredient) => {
    setIngredient2(ingredient);
  };

  const handleSwap = () => {
    const temp = ingredient1;
    setIngredient1(ingredient2);
    setIngredient2(temp);
  };

  const handleClear = () => {
    setIngredient1(null);
    setIngredient2(null);
  };

  return (
    <div className="compare-page">
      <header className="compare-header">
        <h1>Compare Ingredients</h1>
        <p>See what flavour compounds two ingredients share</p>
      </header>

      {/* Selection Area */}
      <div className="compare-selection">
        <div className="selection-slot">
          <h3>Ingredient 1</h3>
          {ingredient1 ? (
            <div className="selected-ingredient">
              <IngredientCard ingredient={ingredient1} showLink={false} />
              <button
                className="clear-button"
                onClick={() => setIngredient1(null)}
              >
                ×
              </button>
            </div>
          ) : (
            <SearchBar
              onSelect={handleSelect1}
              placeholder="Search first ingredient..."
            />
          )}
        </div>

        <div className="selection-controls">
          <button
            className="swap-button"
            onClick={handleSwap}
            disabled={!ingredient1 && !ingredient2}
          >
            ⇄
          </button>
        </div>

        <div className="selection-slot">
          <h3>Ingredient 2</h3>
          {ingredient2 ? (
            <div className="selected-ingredient">
              <IngredientCard ingredient={ingredient2} showLink={false} />
              <button
                className="clear-button"
                onClick={() => setIngredient2(null)}
              >
                ×
              </button>
            </div>
          ) : (
            <SearchBar
              onSelect={handleSelect2}
              placeholder="Search second ingredient..."
            />
          )}
        </div>
      </div>

      {/* Results */}
      {loading && (
        <div className="compare-loading">
          Analyzing shared compounds...
        </div>
      )}

      {error && (
        <div className="compare-error">
          Error comparing ingredients: {error}
        </div>
      )}

      {comparison && (
        <div className="compare-results">
          {/* Score Banner */}
          {comparison.pairing_score !== null ? (
            <div
              className="pairing-banner"
              style={{ '--score-color': SCORE_COLORS[scoreBand(comparison.pairing_score).tier] }}
            >
              <div className="banner-score">
                {scorePercent(comparison.pairing_score)}
              </div>
              <div className="banner-text">
                <strong>Pairing Score</strong>
                <span>{comparison.explanation}</span>
              </div>
            </div>
          ) : (
            <div className="pairing-banner none">
              <div className="banner-text">
                <strong>No pairing score</strong>
                <span>
                  These two don't share enough distinctive compounds to be scored
                  as a pairing.
                </span>
              </div>
            </div>
          )}

          {/* Shared Compounds */}
          <section className="shared-compounds">
            <div className="shared-header">
              <h2>
                Shared Compounds
                <span className="count">({comparison.shared_count})</span>
              </h2>
              {comparison.shared_compounds.length > 0 && (
                <div className="view-toggle" role="group" aria-label="Shared compounds view">
                  <button className={view === 'list' ? 'active' : ''} onClick={() => setView('list')}>
                    List
                  </button>
                  <button className={view === 'graph' ? 'active' : ''} onClick={() => setView('graph')}>
                    Graph
                  </button>
                </div>
              )}
            </div>
            {comparison.shared_compounds.length > 0 && (
              <p className="shared-caption">
                Most distinctive first. Compounds found in only a few ingredients
                say the most about why two foods taste alike; ubiquitous ones
                (found in hundreds) say very little.
              </p>
            )}

            {comparison.shared_compounds.length > 0 && view === 'graph' && bridgeGraph && (
              <div className="bridge-graph">
                <GraphExplorer
                  data={bridgeGraph}
                  height={480}
                  layout="bridge"
                  onNodeClick={(node) => navigate(
                    isCompoundNode(node) ? `/compound/${compoundIdOf(node)}` : `/ingredient/${node.id}`,
                  )}
                />
                <p className="bridge-graph-caption">
                  {comparison.ingredient_1.name} and {comparison.ingredient_2.name} linked
                  through their {Math.min(BRIDGE_COMPOUNDS, comparison.shared_count)} most
                  distinctive shared compounds. Click a compound to see what else contains it.
                </p>
              </div>
            )}

            {comparison.shared_compounds.length > 0 && view === 'list' ? (
              <>
                <div className="shared-compound-grid">
                  {(showAllShared
                    ? comparison.shared_compounds
                    : comparison.shared_compounds.slice(0, SHARED_PREVIEW)
                  ).map((compound) => (
                    <CompoundBadge key={compound.id} compound={compound} showRarity />
                  ))}
                </div>
                {comparison.shared_compounds.length > SHARED_PREVIEW && (
                  <button
                    className="show-all-shared"
                    onClick={() => setShowAllShared((v) => !v)}
                  >
                    {showAllShared
                      ? 'Show fewer'
                      : `Show all ${comparison.shared_compounds.length} shared compounds`}
                  </button>
                )}
              </>
            ) : comparison.shared_compounds.length === 0 && (
              <p className="no-shared">
                These ingredients don't share any flavour compounds in our database.
              </p>
            )}
          </section>

          <button className="clear-all" onClick={handleClear}>
            Compare different ingredients
          </button>
        </div>
      )}

      {/* Empty State */}
      {!ingredient1 && !ingredient2 && (
        <div className="compare-empty">
          <p>Select two ingredients above to compare their flavour profiles</p>
        </div>
      )}
    </div>
  );
}

export default Compare;
