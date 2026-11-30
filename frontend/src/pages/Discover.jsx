/**
 * Discover Page
 *
 * The multi-hop graph features:
 * - Flavour Bridge: ingredients that pair with every one of 2-3 inputs
 *   (input -> shared compound -> candidate, scored live).
 * - Chemical Path: the shortest chain of pairings between two ingredients.
 * - Surprise Pairings: strong pairings across unrelated categories.
 */

import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { SearchBar } from '../components/SearchBar';
import api from '../api/client';
import { useFlavourBridge, useSurprisePairings } from '../hooks/useApi';
import { getCategoryColor, getCategoryLabel } from '../utils/categories';
import { scoreBand, scorePercent } from '../utils/score';
import './Discover.css';

const MAX_INPUTS = 3;

// Verified against the graph: each has bridges and a short chemical path
const PRESETS = [
  { label: 'Basil + Strawberry', ids: ['basil', 'strawberry'] },
  { label: 'Coffee + Strawberry', ids: ['coffee', 'strawberry'] },
  { label: 'Coffee + Oyster', ids: ['coffee', 'oyster'] },
  { label: 'Coffee + Strawberry + Cheese', ids: ['coffee', 'strawberry', 'cheese'] },
];

function IngredientChip({ ingredient, onRemove }) {
  return (
    <span className="input-chip" style={{ '--category-color': getCategoryColor(ingredient.category) }}>
      <Link to={`/ingredient/${ingredient.id}`}>{ingredient.name}</Link>
      <button onClick={onRemove} aria-label={`Remove ${ingredient.name}`}>×</button>
    </span>
  );
}

function ChemicalPath({ path }) {
  if (!path) return null;
  if (path.nodes.length === 0) {
    return <p className="path-empty">No chain of pairings links these within 4 steps.</p>;
  }
  if (path.nodes.length === 2) {
    return (
      <p className="path-direct">
        They pair directly ({scorePercent(path.links[0].score)}).{' '}
        <Link to={`/compare?ing1=${path.nodes[0].id}&ing2=${path.nodes[1].id}`}>Compare them →</Link>
      </p>
    );
  }
  return (
    <ol className="chemical-path" aria-label="Chemical path">
      {path.nodes.map((node, i) => (
        <li key={node.id} className="path-step">
          <Link
            to={`/ingredient/${node.id}`}
            className="path-node"
            style={{ '--category-color': getCategoryColor(node.category) }}
          >
            {node.name}
          </Link>
          {i < path.links.length && (
            <Link
              to={`/compare?ing1=${node.id}&ing2=${path.nodes[i + 1].id}`}
              className="path-edge"
              title={path.links[i].key_compounds.slice(0, 3).join(', ')}
            >
              {scorePercent(path.links[i].score)}
            </Link>
          )}
        </li>
      ))}
    </ol>
  );
}

function BridgeCard({ bridge }) {
  const { ingredient } = bridge;
  return (
    <article className="bridge-card" style={{ '--category-color': getCategoryColor(ingredient.category) }}>
      <header>
        <Link to={`/ingredient/${ingredient.id}`} className="bridge-name">{ingredient.name}</Link>
        <span className="bridge-category">{getCategoryLabel(ingredient.category)}</span>
        <span className={`bridge-score ${scoreBand(bridge.bridge_score).tier}`}>
          {scorePercent(bridge.bridge_score)}
        </span>
      </header>
      <ul className="bridge-links">
        {bridge.links.map((link) => (
          <li key={link.id}>
            <Link to={`/compare?ing1=${link.id}&ing2=${ingredient.id}`}>
              <span className="bridge-link-name">with {link.name}</span>
              <span className="bridge-bar" style={{ '--score': Math.min(1, link.score / 0.6) }} />
              <span className="bridge-link-score">{scorePercent(link.score)}</span>
            </Link>
          </li>
        ))}
      </ul>
      {bridge.common_compounds.length > 0 && (
        <p className="bridge-compounds">
          All share <strong>{bridge.common_compounds.join(', ')}</strong>
        </p>
      )}
    </article>
  );
}

function SurpriseCard({ pairing }) {
  const a = pairing.ingredient_1;
  const b = pairing.ingredient_2;
  return (
    <Link to={`/compare?ing1=${a.id}&ing2=${b.id}`} className="surprise-card">
      <div className="surprise-pair">
        <span style={{ '--category-color': getCategoryColor(a.category) }}>
          {a.name}<small>{getCategoryLabel(a.category)}</small>
        </span>
        <span className="surprise-plus">+</span>
        <span style={{ '--category-color': getCategoryColor(b.category) }}>
          {b.name}<small>{getCategoryLabel(b.category)}</small>
        </span>
      </div>
      <div className="surprise-meta">
        <span className={`bridge-score ${scoreBand(pairing.score).tier}`}>{scorePercent(pairing.score)}</span>
        {pairing.key_compounds.length > 0 && (
          <span className="surprise-compounds">{pairing.key_compounds.slice(0, 2).join(', ')}</span>
        )}
      </div>
    </Link>
  );
}

export function Discover() {
  const [searchParams, setSearchParams] = useSearchParams();
  const ids = (searchParams.get('ids') || '').split(',').filter(Boolean).slice(0, MAX_INPUTS);
  const [names, setNames] = useState({});
  const { bridges, path, loading, error } = useFlavourBridge(ids);

  const [seed, setSeed] = useState(null);
  const surprise = useSurprisePairings(seed);

  // Names/categories for the chips when arriving from a shared link
  const idsKey = ids.join(',');
  useEffect(() => {
    let cancelled = false;
    for (const id of idsKey.split(',').filter(Boolean)) {
      if (names[id]) continue;
      api.getIngredient(id)
        .then((ing) => { if (!cancelled) setNames((prev) => ({ ...prev, [id]: ing })); })
        .catch(() => {});
    }
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idsKey]);
  const inputs = ids.map((id) => names[id] ?? { id, name: id, category: '' });

  const setIds = (next) => setSearchParams(next.length ? { ids: next.join(',') } : {});
  const addInput = (ingredient) => {
    if (ids.includes(ingredient.id) || ids.length >= MAX_INPUTS) return;
    setNames((prev) => ({ ...prev, [ingredient.id]: ingredient }));
    setIds([...ids, ingredient.id]);
  };

  return (
    <div className="discover-page">
      <header className="discover-header">
        <h1>Discover</h1>
        <p>Multi-hop questions a graph database answers well</p>
      </header>

      <section className="discover-section" aria-labelledby="bridge-title">
        <h2 id="bridge-title">Flavour Bridge</h2>
        <p className="section-lede">
          Pick two or three ingredients that don't obviously go together. The graph finds
          ingredients that pair with <em>all</em> of them, by walking from each input
          through its compounds to every other ingredient and scoring each candidate
          against each input.
        </p>

        <div className="bridge-inputs">
          {inputs.map((ing) => (
            <IngredientChip key={ing.id} ingredient={ing} onRemove={() => setIds(ids.filter((i) => i !== ing.id))} />
          ))}
          {ids.length < MAX_INPUTS && (
            <div className="bridge-search">
              <SearchBar
                onSelect={addInput}
                placeholder={ids.length ? 'Add another ingredient...' : 'Add an ingredient...'}
              />
            </div>
          )}
        </div>

        {ids.length < 2 && (
          <div className="presets">
            <span>Try</span>
            {PRESETS.map((preset) => (
              <button key={preset.label} className="quick-pick" onClick={() => setIds(preset.ids)}>
                {preset.label}
              </button>
            ))}
          </div>
        )}

        {loading && <p className="discover-status">Walking the graph...</p>}
        {error && <p className="discover-status error-text">{error}</p>}

        {!loading && !error && ids.length >= 2 && (
          <>
            {ids.length === 2 && path && (
              <div className="path-block">
                <h3>Chemical path</h3>
                <p className="block-caption">
                  The shortest chain of pairings from {inputs[0].name} to {inputs[1].name}; among
                  equally short chains, the one whose weakest link is strongest.
                </p>
                <ChemicalPath path={path} />
              </div>
            )}

            <h3>Bridges</h3>
            {bridges.length ? (
              <div className="bridge-grid">
                {bridges.map((bridge) => <BridgeCard key={bridge.ingredient.id} bridge={bridge} />)}
              </div>
            ) : (
              <p className="discover-status">
                No ingredient pairs well with all of these. Placeholder-profile ingredients
                (see their pages) have too little compound data to bridge anything.
              </p>
            )}
          </>
        )}
      </section>

      <section className="discover-section" aria-labelledby="surprise-title">
        <div className="section-title-row">
          <h2 id="surprise-title">Surprise Pairings</h2>
          <button
            className="shuffle-btn"
            onClick={() => setSeed(Math.floor(Math.random() * 1_000_000))}
          >
            ⟳ Shuffle
          </button>
        </div>
        <p className="section-lede">
          Strong pairings between ingredients from unrelated categories, sampled from the few
          hundred best. Each one opens the side-by-side comparison.
        </p>
        {surprise.error && <p className="discover-status error-text">{surprise.error}</p>}
        <div className={`surprise-grid ${surprise.loading ? 'is-loading' : ''}`}>
          {surprise.pairings.map((p) => (
            <SurpriseCard key={`${p.ingredient_1.id}-${p.ingredient_2.id}`} pairing={p} />
          ))}
        </div>
      </section>
    </div>
  );
}

export default Discover;
