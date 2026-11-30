/**
 * Build graph data that shows WHY two ingredients pair: both ingredients
 * as hubs, linked through the shared compounds that explain the pairing.
 *
 *   Ingredient A ──▶ Compound ◀── Ingredient B
 *
 * `sharedCompounds` should already be sorted most distinctive first (the
 * compare endpoint does this), so the first `limit` are the meaningful ones.
 */

export const COMPOUND_NODE_PREFIX = 'compound:';

export function isCompoundNode(node) {
  return node?.type === 'compound';
}

export function compoundIdOf(node) {
  return node.id.slice(COMPOUND_NODE_PREFIX.length);
}

// FlavorDB names some molecules only by database id; they explain nothing
const isNamed = (c) => !/^(CID |CHEBI:)/.test(c.name);

function compoundNodes(sharedCompounds, limit) {
  return sharedCompounds.filter(isNamed).slice(0, limit).map((c) => ({
    id: `${COMPOUND_NODE_PREFIX}${c.id}`,
    name: c.name.length > 28 ? `${c.name.slice(0, 26)}…` : c.name,
    type: 'compound',
  }));
}

/** Two-hub graph for the Compare page. */
export function buildBridgeGraph(ingredient1, ingredient2, sharedCompounds, limit = 12) {
  const compounds = compoundNodes(sharedCompounds, limit);
  return {
    nodes: [
      { ...ingredient1, type: 'ingredient', role: 'center' },
      { ...ingredient2, type: 'ingredient', role: 'hub' },
      ...compounds,
    ],
    links: compounds.flatMap((c) => [
      { source: ingredient1.id, target: c.id, type: 'contains' },
      { source: ingredient2.id, target: c.id, type: 'contains' },
    ]),
  };
}

/**
 * Overlay the shared compounds between the centre and one neighbour onto
 * an existing pairing graph (Explore's "show shared compounds" toggle).
 */
export function addCompoundBridges(graphData, centerId, neighborId, sharedCompounds, limit = 8) {
  const compounds = compoundNodes(sharedCompounds, limit);
  return {
    nodes: [
      ...graphData.nodes.map((n) => (n.id === centerId ? { ...n, role: 'center' }
        : n.id === neighborId ? { ...n, role: 'hub' } : n)),
      ...compounds,
    ],
    links: [
      ...graphData.links,
      ...compounds.flatMap((c) => [
        { source: centerId, target: c.id, type: 'contains' },
        { source: neighborId, target: c.id, type: 'contains' },
      ]),
    ],
  };
}
