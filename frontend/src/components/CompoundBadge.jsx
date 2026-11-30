/**
 * CompoundBadge Component
 *
 * Display badge for a flavour compound, with how distinctive it is in place
 * of a concentration (see utils/compounds.js).
 */

import { Link } from 'react-router-dom';
import { compoundRarity, ingredientCountLabel } from '../utils/compounds';
import './CompoundBadge.css';

export function CompoundBadge({ compound, showRarity = false, linked = true }) {
  const rarity = showRarity ? compoundRarity(compound.ingredient_count) : null;
  const odor = compound.odor_description;

  const content = (
    <>
      <div className="compound-header">
        <span className="compound-name">{compound.name}</span>
        {rarity && (
          <span
            className={`compound-rarity ${rarity.level}`}
            title={ingredientCountLabel(compound.ingredient_count)}
          >
            {rarity.label}
          </span>
        )}
      </div>
      {compound.common_name && compound.common_name !== compound.name && (
        <span className="compound-common-name">{compound.common_name}</span>
      )}
      {odor && <p className="compound-odor">{odor}</p>}
      {showRarity && compound.ingredient_count != null && (
        <p className="compound-frequency">{ingredientCountLabel(compound.ingredient_count)}</p>
      )}
    </>
  );

  // Every compound links to its own page: the second hop of the graph
  if (linked && compound.id) {
    return (
      <Link
        to={`/compound/${compound.id}`}
        className="compound-badge-full clickable"
        aria-label={`${compound.name}: see every ingredient that contains it`}
      >
        {content}
      </Link>
    );
  }
  return <div className="compound-badge-full">{content}</div>;
}

export default CompoundBadge;
