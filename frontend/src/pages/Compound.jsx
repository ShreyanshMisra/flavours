/**
 * Compound Page
 *
 * One flavour compound: its aroma, taste profile, how distinctive it is, and
 * every ingredient that contains it. This is the second hop of the graph:
 * click Linalool on Basil and land on everything else that shares it.
 */

import { useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';
import { IngredientCard } from '../components/IngredientCard';
import { useCompound } from '../hooks/useApi';
import { CATEGORIES, getCategoryColor, getCategoryLabel } from '../utils/categories';
import { compoundRarity, ingredientCountLabel } from '../utils/compounds';
import '../components/CompoundBadge.css'; // rarity badge styles
import './Compound.css';

export function Compound() {
  const { id } = useParams();
  const { compound, ingredients, loading, error } = useCompound(id);

  // Category breakdown, in the canonical category order
  const byCategory = useMemo(() => {
    const counts = {};
    for (const ing of ingredients) counts[ing.category] = (counts[ing.category] || 0) + 1;
    return Object.keys(CATEGORIES).filter((c) => counts[c]).map((c) => [c, counts[c]]);
  }, [ingredients]);

  if (loading) {
    return <div className="compound-page"><div className="loading">Loading compound...</div></div>;
  }

  if (error || !compound) {
    return (
      <div className="compound-page">
        <div className="error">
          <h2>Compound Not Found</h2>
          <p>{error || "The requested compound doesn't exist."}</p>
          <Link to="/" className="back-link">Go back home</Link>
        </div>
      </div>
    );
  }

  const rarity = compoundRarity(compound.ingredient_count);

  return (
    <div className="compound-page">
      <header className="compound-hero">
        <p className="compound-kicker">Flavour compound · PubChem CID {compound.id}</p>
        <h1>{compound.name}</h1>
        {compound.common_name && compound.common_name !== compound.name && (
          <p className="compound-alt">{compound.common_name}</p>
        )}

        <div className="compound-facts">
          {rarity && <span className={`compound-rarity ${rarity.level}`}>{rarity.label}</span>}
          <span>{ingredientCountLabel(compound.ingredient_count)}</span>
          <a
            href={`https://pubchem.ncbi.nlm.nih.gov/compound/${compound.id}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            PubChem ↗
          </a>
        </div>

        {compound.odor_notes?.length > 0 && (
          <div className="compound-section">
            <h2>Aroma</h2>
            <div className="note-tags">
              {compound.odor_notes.map((note) => <span key={note} className="note-tag">{note}</span>)}
            </div>
          </div>
        )}

        {compound.taste_profiles?.length > 0 && (
          <div className="compound-section">
            <h2>Taste profile</h2>
            <div className="note-tags">
              {compound.taste_profiles.map((t) => <span key={t} className="note-tag taste">{t}</span>)}
            </div>
          </div>
        )}
      </header>

      <section className="compound-ingredients">
        <div className="section-header">
          <h2>Ingredients containing {compound.name}</h2>
          <span className="section-count">{ingredients.length}</span>
        </div>

        {byCategory.length > 1 && (
          <div className="category-breakdown" aria-label="Ingredients by category">
            {byCategory.map(([cat, count]) => (
              <span key={cat} className="breakdown-item" style={{ '--category-color': getCategoryColor(cat) }}>
                {getCategoryLabel(cat)} <strong>{count}</strong>
              </span>
            ))}
          </div>
        )}

        <div className="compound-ingredient-grid">
          {ingredients.map((ing) => <IngredientCard key={ing.id} ingredient={ing} />)}
        </div>
      </section>
    </div>
  );
}

export default Compound;
