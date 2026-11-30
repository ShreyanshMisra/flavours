/**
 * Browse Page
 *
 * Every ingredient, filterable by category. Linked from the category
 * breadcrumb on ingredient pages (/browse?category=herb).
 */

import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { IngredientCard } from '../components/IngredientCard';
import { getCategoryColor } from '../utils/categories';
import { useCategories } from '../hooks/useApi';
import api from '../api/client';
import './Browse.css';

const PAGE_SIZE = 200; // API maximum per request

export function Browse() {
  const [searchParams, setSearchParams] = useSearchParams();
  const category = searchParams.get('category') || null;
  const { data: categories } = useCategories();

  const [ingredients, setIngredients] = useState([]);
  const [loading, setLoading] = useState(true);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState(null);

  const loadPage = async (skip, replace) => {
    setLoading(true);
    setError(null);
    try {
      const page = await api.getIngredients({ category, skip, limit: PAGE_SIZE });
      setIngredients((prev) => (replace ? page : [...prev, ...page]));
      setHasMore(page.length === PAGE_SIZE);
    } catch (err) {
      setError(err.message || 'Could not load ingredients');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPage(0, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category]);

  const selectCategory = (id) => {
    setSearchParams(id ? { category: id } : {});
  };

  const activeCategory = categories?.find((c) => c.id === category);
  const unknownCategory = category && categories && !activeCategory;

  return (
    <div className="browse-page">
      <header className="browse-header">
        <h1>{activeCategory ? activeCategory.name : 'Browse Ingredients'}</h1>
        <p>
          {activeCategory
            ? `${activeCategory.count} ingredients in this category`
            : 'Every ingredient in the graph, by category'}
        </p>
      </header>

      {categories && (
        <nav className="category-filter" aria-label="Filter by category">
          <button
            className={`category-chip ${!category ? 'active' : ''}`}
            onClick={() => selectCategory(null)}
          >
            All
          </button>
          {categories.map((c) => (
            <button
              key={c.id}
              className={`category-chip ${c.id === category ? 'active' : ''}`}
              style={{ '--category-color': getCategoryColor(c.id) }}
              onClick={() => selectCategory(c.id)}
            >
              {c.name}
              <span className="chip-count">{c.count}</span>
            </button>
          ))}
        </nav>
      )}

      {unknownCategory && (
        <p className="browse-empty">
          No category called “{category}”. <Link to="/browse">See all ingredients</Link>
        </p>
      )}

      {error && (
        <div className="browse-error" role="alert">
          <p>{error}</p>
          <button onClick={() => loadPage(0, true)}>Retry</button>
        </div>
      )}

      {!unknownCategory && (
        <div className="browse-grid">
          {ingredients.map((ingredient) => (
            <IngredientCard key={ingredient.id} ingredient={ingredient} />
          ))}
        </div>
      )}

      {loading && <div className="browse-loading">Loading ingredients...</div>}

      {!loading && hasMore && (
        <button className="browse-more" onClick={() => loadPage(ingredients.length, false)}>
          Load more
        </button>
      )}
    </div>
  );
}

export default Browse;
