/**
 * Smoke tests: each route renders against a mocked API.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { ThemeProvider } from './context/ThemeContext';
import { Home, Compare, Browse, NotFound, Compound, Discover } from './pages';

const BASIL = { id: 'basil', name: 'Basil', category: 'herb', subcategory: '', generic_profile: false };
const OREGANO = { id: 'oregano', name: 'Oregano', category: 'spice', subcategory: '', generic_profile: false };
const graph = (center) => ({
  nodes: [center, OREGANO].map((n) => ({ ...n, type: 'ingredient' })),
  links: [{ source: center.id, target: 'oregano', score: 0.46, type: 'pairs_with' }],
});

// d3-zoom needs SVG layout APIs jsdom lacks; the pages only need to hand
// the graph its data, so stand in a component that lists the node names.
vi.mock('./components/GraphExplorer', () => ({
  GraphExplorer: ({ data }) => (
    <div role="img" aria-label="Ingredient pairing graph">
      {data.nodes.map((n) => n.name).join(', ')}
    </div>
  ),
}));

vi.mock('./api/client', () => {
  const api = {
    getStats: vi.fn(async () => ({ ingredients: 935, compounds: 1788, contains_relationships: 60208, pairings: 19466 })),
    getRandomIngredient: vi.fn(async () => BASIL),
    getGraphData: vi.fn(async (id) => graph({ ...BASIL, id, name: id[0].toUpperCase() + id.slice(1) })),
    getIngredient: vi.fn(async (id) => ({ basil: BASIL, oregano: OREGANO }[id])),
    getIngredients: vi.fn(async () => [BASIL]),
    getCategories: vi.fn(async () => [{ id: 'herb', name: 'Herbs', count: 51 }]),
    getCompound: vi.fn(async () => ({
      id: '6549', name: 'Linalool', common_name: 'Linalool', odor_description: 'floral, citrus',
      odor_notes: ['floral', 'citrus'], taste_profiles: ['sweet'], ingredient_count: 2,
    })),
    getCompoundIngredients: vi.fn(async () => [BASIL, OREGANO]),
    getBridges: vi.fn(async () => [{
      ingredient: { id: 'orange', name: 'Orange', category: 'fruit', subcategory: '', generic_profile: false },
      bridge_score: 0.2153,
      links: [{ id: 'basil', name: 'Basil', score: 0.2423, shared: 120 },
        { id: 'strawberry', name: 'Strawberry', score: 0.1913, shared: 140 }],
      common_compounds: ['Nerolidol'],
    }]),
    getPath: vi.fn(async () => ({
      nodes: [BASIL, { id: 'orange', name: 'Orange', category: 'fruit' }, { id: 'strawberry', name: 'Strawberry', category: 'fruit' }],
      links: [{ score: 0.24, key_compounds: [] }, { score: 0.31, key_compounds: [] }],
    })),
    getSurprisePairings: vi.fn(async () => [{
      ingredient_1: { id: 'lime', name: 'Lime', category: 'fruit' },
      ingredient_2: { id: 'cardamom', name: 'Cardamom', category: 'spice' },
      score: 0.38, key_compounds: ['1,4-Cineole'], explanation: 'Strong pairing',
    }]),
    compareIngredients: vi.fn(async () => ({
      ingredient_1: BASIL, ingredient_2: OREGANO, shared_count: 1,
      pairing_score: 0.46, explanation: 'Strong pairing',
      shared_compounds: [{ id: '1', name: 'Linalool', odor_description: 'floral', odor_notes: ['floral'], ingredient_count: 12 }],
    })),
  };
  return { default: api, api, waitForBackend: vi.fn(async () => true), resetBackendWait: vi.fn() };
});

const { default: api } = await import('./api/client');

function renderAt(path, element, routePath = '*') {
  return render(
    <ThemeProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={routePath} element={element} />
        </Routes>
      </MemoryRouter>
    </ThemeProvider>,
  );
}

describe('pages', () => {
  beforeEach(() => vi.clearAllMocks());

  it('Home shows stats, search, quick picks and a graph', async () => {
    renderAt('/', <Home />);
    expect(await screen.findByText('935')).toBeInTheDocument();
    expect(screen.getByRole('textbox')).toBeInTheDocument();
    expect(await screen.findByRole('img', { name: /pairing graph/i })).toHaveTextContent('Basil, Oregano');
    expect(api.getRandomIngredient).toHaveBeenCalledWith({ minPairings: 15, includeGeneric: false });
  });

  it('Home quick picks re-centre the graph', async () => {
    renderAt('/', <Home />);
    fireEvent.click(await screen.findByRole('button', { name: 'Garlic' }));
    await waitFor(() => expect(api.getGraphData).toHaveBeenCalledWith('garlic', expect.anything()));
    expect(await screen.findByRole('link', { name: /Garlic details/ })).toHaveAttribute('href', '/ingredient/garlic');
  });

  it('Home keeps a quick pick even if the initial random graph arrives later', async () => {
    let releaseRandom;
    api.getRandomIngredient.mockImplementationOnce(() => new Promise((resolve) => { releaseRandom = () => resolve(BASIL); }));
    renderAt('/', <Home />);
    fireEvent.click(await screen.findByRole('button', { name: 'Garlic' }));
    expect(await screen.findByRole('link', { name: /Garlic details/ })).toBeInTheDocument();
    releaseRandom();
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByRole('link', { name: /Garlic details/ })).toBeInTheDocument();
  });

  it('Compare loads a deep link without erasing it', async () => {
    renderAt('/compare?ing1=basil&ing2=oregano', <Compare />);
    expect(await screen.findByText('46%')).toBeInTheDocument();
    expect(screen.getByText('Linalool')).toBeInTheDocument();
    expect(screen.getByText('Found in 12 ingredients')).toBeInTheDocument();
    expect(api.compareIngredients).toHaveBeenCalledWith('basil', 'oregano');
  });

  it('Browse lists category chips', async () => {
    renderAt('/browse?category=herb', <Browse />);
    expect(await screen.findByRole('heading', { name: 'Herbs' })).toBeInTheDocument();
    expect(api.getIngredients).toHaveBeenCalledWith({ category: 'herb', skip: 0, limit: 200 });
  });

  it('Compare graph view links both ingredients through compound nodes', async () => {
    renderAt('/compare?ing1=basil&ing2=oregano', <Compare />);
    fireEvent.click(await screen.findByRole('button', { name: 'Graph' }));
    expect(screen.getByRole('img', { name: /pairing graph/i })).toHaveTextContent('Basil, Oregano, Linalool');
  });

  it('compound badges link to the compound page', async () => {
    renderAt('/compare?ing1=basil&ing2=oregano', <Compare />);
    const badge = await screen.findByRole('link', { name: /Linalool: see every ingredient/ });
    expect(badge).toHaveAttribute('href', '/compound/1');
  });

  it('Compound page shows aroma, taste and every ingredient containing it', async () => {
    renderAt('/compound/6549', <Compound />, '/compound/:id');
    expect(await screen.findByRole('heading', { name: 'Linalool' })).toBeInTheDocument();
    expect(screen.getByText('floral')).toBeInTheDocument();
    expect(screen.getByText('sweet')).toBeInTheDocument();
    expect(screen.getByText('Ingredients containing Linalool')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Oregano/ })).toHaveAttribute('href', '/ingredient/oregano');
    expect(api.getCompoundIngredients).toHaveBeenCalledWith('6549', { limit: 1000 });
  });

  it('Discover shows bridges and the chemical path for two ingredients', async () => {
    renderAt('/discover?ids=basil,strawberry', <Discover />);
    // Orange is both a bridge and the middle of the path
    expect(await screen.findAllByRole('link', { name: 'Orange' })).toHaveLength(2);
    expect(screen.getByText('22%')).toBeInTheDocument();
    expect(screen.getByText('Nerolidol')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Chemical path' })).toHaveTextContent('Basil');
    expect(api.getBridges).toHaveBeenCalledWith(['basil', 'strawberry'], { limit: 8 });
    expect(api.getPath).toHaveBeenCalledWith('basil', 'strawberry');
  });

  it('Discover shuffles surprise pairings with a new seed', async () => {
    renderAt('/discover', <Discover />);
    expect(await screen.findByText('Cardamom')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Shuffle/ }));
    await waitFor(() => expect(api.getSurprisePairings).toHaveBeenLastCalledWith(
      expect.objectContaining({ seed: expect.any(Number) }),
    ));
  });

  it('unknown routes render the 404 page', () => {
    renderAt('/nope/nothing', <NotFound />);
    expect(screen.getByText('Page not found')).toBeInTheDocument();
    expect(screen.getByText('/nope/nothing')).toBeInTheDocument();
  });
});
