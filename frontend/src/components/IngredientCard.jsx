/**
 * IngredientCard Component
 *
 * Display card for an ingredient with category badge.
 */

import { Link } from 'react-router-dom';
import { getCategoryColor, getCategoryLabel } from '../utils/categories';
import './IngredientCard.css';

export function IngredientCard({ ingredient, onClick, showLink = true }) {
  const content = (
    <div
      className="ingredient-card"
      onClick={onClick}
      style={{ '--category-color': getCategoryColor(ingredient.category) }}
    >
      <div className="ingredient-card-header">
        <h3 className="ingredient-name">{ingredient.name}</h3>
        <span className="category-badge">{getCategoryLabel(ingredient.category)}</span>
      </div>
      {ingredient.subcategory && (
        <p className="ingredient-subcategory">{ingredient.subcategory}</p>
      )}
    </div>
  );

  if (showLink && !onClick) {
    return (
      <Link to={`/ingredient/${ingredient.id}`} className="ingredient-card-link">
        {content}
      </Link>
    );
  }

  return content;
}

export default IngredientCard;
