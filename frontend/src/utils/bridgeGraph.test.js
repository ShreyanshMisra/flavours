import { describe, expect, it } from 'vitest';
import { addCompoundBridges, buildBridgeGraph, compoundIdOf, isCompoundNode } from './bridgeGraph';

const A = { id: 'basil', name: 'Basil', category: 'herb' };
const B = { id: 'lime', name: 'Lime', category: 'fruit' };
const compounds = [
  { id: '1', name: 'Linalool' },
  { id: '2', name: 'CID 644104' },
  { id: '3', name: 'Carvone' },
  { id: '4', name: 'CHEBI:49249' },
];

describe('bridge graphs', () => {
  it('links both ingredients to each named shared compound', () => {
    const graph = buildBridgeGraph(A, B, compounds);
    const compoundNodes = graph.nodes.filter(isCompoundNode);
    expect(compoundNodes.map((n) => n.name)).toEqual(['Linalool', 'Carvone']);
    expect(graph.nodes[0]).toMatchObject({ id: 'basil', role: 'center' });
    expect(graph.nodes[1]).toMatchObject({ id: 'lime', role: 'hub' });
    expect(graph.links).toHaveLength(4);
    expect(graph.links.every((l) => l.type === 'contains')).toBe(true);
    expect(compoundIdOf(compoundNodes[0])).toBe('1');
  });

  it('respects the limit', () => {
    expect(buildBridgeGraph(A, B, compounds, 1).nodes.filter(isCompoundNode)).toHaveLength(1);
  });

  it('overlays compounds on an existing pairing graph', () => {
    const base = { nodes: [A, B], links: [{ source: 'basil', target: 'lime', score: 0.3 }] };
    const graph = addCompoundBridges(base, 'basil', 'lime', compounds);
    expect(graph.nodes.filter(isCompoundNode)).toHaveLength(2);
    expect(graph.links).toHaveLength(5);
    expect(base.nodes[0].role).toBeUndefined(); // input not mutated
  });
});
