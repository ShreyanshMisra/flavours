/**
 * 404 Page
 */

import { Link, useLocation } from 'react-router-dom';
import './NotFound.css';

export function NotFound() {
  const { pathname } = useLocation();

  return (
    <div className="not-found-page">
      <p className="not-found-code">404</p>
      <h1>Page not found</h1>
      <p className="not-found-path">
        Nothing lives at <code>{pathname}</code>.
      </p>
      <div className="not-found-links">
        <Link to="/">Back to the graph</Link>
        <Link to="/browse">Browse ingredients</Link>
      </div>
    </div>
  );
}

export default NotFound;
