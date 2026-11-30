/**
 * GraphExplorer Component
 *
 * D3.js force-directed graph visualization for ingredient relationships.
 *
 * - Sizes itself: a ResizeObserver measures the wrapper, so it fills
 *   whatever box the page gives it (pass `height` for a fixed height,
 *   otherwise it fills its parent's height).
 * - Theme-aware without re-rendering: links, labels and the centre node are
 *   styled with CSS classes that use var(--color-...), so switching themes
 *   restyles the existing SVG instead of rebuilding it.
 * - Resizing re-centres the existing simulation instead of restarting it.
 *
 * Nodes may carry `role: 'center' | 'hub'` (default: the first node is the
 * centre) and `type: 'ingredient' | 'compound'`. Compound nodes, linked to
 * ingredients with `type: 'contains'` links, show the shared molecules that
 * explain a pairing: Ingredient A -> Compound <- Ingredient B.
 */

import { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import { getCategoryColor } from '../utils/categories';
import './GraphExplorer.css';

const MIN_HEIGHT = 240;

export function GraphExplorer({
  data, onNodeClick, height, className = '', showCrossLinks = true, layout = 'force',
}) {
  const wrapperRef = useRef(null);
  const svgRef = useRef(null);
  const simulationRef = useRef(null);
  const zoomRef = useRef(null);
  const onNodeClickRef = useRef(onNodeClick);
  const initialTransformRef = useRef(d3.zoomIdentity);
  const [size, setSize] = useState(null);
  const sizeRef = useRef(size);
  sizeRef.current = size;

  // Parents usually pass an inline function; keep the latest without
  // rebuilding the graph on every parent render.
  useEffect(() => {
    onNodeClickRef.current = onNodeClick;
  }, [onNodeClick]);

  // Measure the wrapper
  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return undefined;

    const measure = () => {
      const rect = el.getBoundingClientRect();
      const width = Math.round(rect.width);
      const h = Math.round(height ?? rect.height);
      if (width > 0) {
        setSize((prev) => (
          prev && prev.width === width && prev.height === Math.max(h, MIN_HEIGHT)
            ? prev
            : { width, height: Math.max(h, MIN_HEIGHT) }
        ));
      }
    };

    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [height]);

  // Build the graph when the data (not the size) changes
  const hasSize = size !== null;
  useEffect(() => {
    if (!hasSize || !data?.nodes?.length || !svgRef.current) return undefined;

    const { width, height: h } = sizeRef.current;
    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();

    const g = svg.append('g');
    const zoom = d3.zoom()
      .scaleExtent([0.3, 3])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });
    zoomRef.current = zoom;
    svg.call(zoom);

    // Hubs are the centre (first node unless roles are given) plus any
    // node marked role: 'hub'. Tag each link as a hub spoke or a
    // neighbour-to-neighbour (cross) link using the raw string endpoints,
    // before d3 replaces them with node references.
    const hasRoles = data.nodes.some((n) => n.role);
    const hubIds = new Set(
      hasRoles
        ? data.nodes.filter((n) => n.role === 'center' || n.role === 'hub').map((n) => n.id)
        : [data.nodes[0]?.id],
    );
    const isHub = (d) => hubIds.has(d.id);
    const isCompound = (d) => d.type === 'compound';
    const isCenterLink = (l) => hubIds.has(l.source) || hubIds.has(l.target);

    const nodes = data.nodes.map((d) => ({ ...d }));
    const allLinks = data.links.map((d) => ({ ...d, isCenter: isCenterLink(d) }));
    const links = showCrossLinks ? allLinks : allLinks.filter((d) => d.isCenter);
    const radius = (d) => (isHub(d) ? 25 : isCompound(d) ? 9 : 18);

    const simulation = d3.forceSimulation(nodes)
      .force('link', d3.forceLink(links)
        .id((d) => d.id)
        .distance((d) => (d.type === 'contains' ? 90 : 150 - (d.score || 0.5) * 50))
        .strength((d) => (d.type === 'contains' ? 0.6 : (d.score || 0.5) * 0.5)))
      .force('charge', d3.forceManyBody().strength(-300))
      .force('center', d3.forceCenter(width / 2, h / 2))
      .force('collision', d3.forceCollide().radius((d) => (isCompound(d) ? 26 : 40)))
      // Gentle gravity keeps large neighbourhoods inside the frame
      .force('x', d3.forceX(width / 2).strength(0.04))
      .force('y', d3.forceY(h / 2).strength(0.08));

    // "bridge" layout: centre pinned left, second hub right, shared
    // compounds in a column between them, so A -> compound <- B reads at a glance
    if (layout === 'bridge') {
      for (const n of nodes) {
        if (n.role === 'center') { n.fx = width * 0.2; n.fy = h / 2; }
        if (n.role === 'hub') { n.fx = width * 0.8; n.fy = h / 2; }
      }
      simulation
        .force('charge', d3.forceManyBody().strength(-60))
        .force('x', d3.forceX(width / 2).strength((d) => (isCompound(d) ? 0.9 : 0)))
        .force('y', d3.forceY(h / 2).strength(0.03))
        .force('link').distance(width * 0.3).strength(0.05);
    }
    simulationRef.current = simulation;

    // Center spokes carry the primary signal (thicker, score-keyed opacity);
    // cross-links are de-emphasized so they read as background texture.
    const link = g.append('g')
      .attr('class', 'links')
      .selectAll('line')
      .data(links)
      .join('line')
      .attr('class', (d) => {
        if (d.type === 'contains') return 'graph-link contains';
        return d.isCenter ? 'graph-link' : 'graph-link cross';
      })
      .attr('stroke-opacity', (d) => {
        if (d.type === 'contains') return 0.7;
        return d.isCenter ? 0.3 + (d.score || 0.5) * 0.5 : 0.12;
      })
      .attr('stroke-width', (d) => {
        if (d.type === 'contains') return 1.25;
        return d.isCenter ? 1 + (d.score || 0.5) * 5 : 0.75;
      });

    const node = g.append('g')
      .attr('class', 'nodes')
      .selectAll('g')
      .data(nodes)
      .join('g')
      .attr('class', (d) => ['node', isHub(d) && 'center', isCompound(d) && 'compound']
        .filter(Boolean).join(' '))
      .call(drag(simulation));

    node.append('circle')
      .attr('r', radius)
      // Category colors are the same in both themes; the centre's fill
      // (var(--color-primary)) and compound nodes' styling come from CSS.
      // A second hub keeps its category colour so the two are told apart.
      .attr('fill', (d) => {
        if (isCompound(d) || (isHub(d) && (!hasRoles || d.role === 'center'))) return null;
        return getCategoryColor(d.category);
      })
      .on('click', (event, d) => {
        event.stopPropagation();
        onNodeClickRef.current?.(d);
      });

    node.append('text')
      .attr('class', 'node-label')
      .text((d) => d.name)
      .attr('x', 0)
      .attr('y', (d) => radius(d) + 14)
      .attr('text-anchor', 'middle');

    const render = () => {
      link
        .attr('x1', (d) => d.source.x)
        .attr('y1', (d) => d.source.y)
        .attr('x2', (d) => d.target.x)
        .attr('y2', (d) => d.target.y);
      node.attr('transform', (d) => `translate(${d.x},${d.y})`);
    };
    simulation.on('tick', render);

    // Settle the layout before the first paint (instead of animating ~300
    // ticks, which background tabs throttle), then frame it: zoom out just
    // enough to show every node, never in past 1x. Dragging re-animates.
    simulation.stop();
    const ticks = Math.ceil(Math.log(simulation.alphaMin()) / Math.log(1 - simulation.alphaDecay()));
    simulation.tick(ticks);
    render();

    const pad = 36;
    const xs = nodes.map((n) => n.x);
    const ys = nodes.map((n) => n.y);
    const minX = Math.min(...xs) - pad;
    const maxX = Math.max(...xs) + pad;
    const minY = Math.min(...ys) - pad;
    const maxY = Math.max(...ys) + pad + 44; // labels below nodes + overlay controls
    const scale = Math.min(1, width / (maxX - minX), h / (maxY - minY));
    const fits = minX >= 0 && minY >= 0 && maxX <= width && maxY <= h;
    const initial = fits
      ? d3.zoomIdentity
      : d3.zoomIdentity
        .translate(width / 2 - (scale * (minX + maxX)) / 2, h / 2 - (scale * (minY + maxY)) / 2)
        .scale(scale);
    svg.call(zoom.transform, initial);
    initialTransformRef.current = initial;

    return () => simulation.stop();
  }, [data, showCrossLinks, hasSize, layout]);

  // Re-center on resize without rebuilding
  useEffect(() => {
    const simulation = simulationRef.current;
    if (!size || !simulation) return;
    const center = simulation.force('center');
    if (!center) return;
    center.x(size.width / 2).y(size.height / 2);
    for (const n of simulation.nodes()) {
      if (n.role === 'center' && n.fx != null) { n.fx = size.width * 0.2; n.fy = size.height / 2; }
      if (n.role === 'hub' && n.fx != null) { n.fx = size.width * 0.8; n.fy = size.height / 2; }
    }
    simulation.force('x')?.x(size.width / 2);
    simulation.force('y')?.y(size.height / 2);
    simulation.alpha(Math.max(simulation.alpha(), 0.15)).restart();
  }, [size]);

  function drag(simulation) {
    return d3.drag()
      .on('start', (event) => {
        if (!event.active) simulation.alphaTarget(0.3).restart();
        event.subject.fx = event.subject.x;
        event.subject.fy = event.subject.y;
      })
      .on('drag', (event) => {
        event.subject.fx = event.x;
        event.subject.fy = event.y;
      })
      .on('end', (event) => {
        if (!event.active) simulation.alphaTarget(0);
        event.subject.fx = null;
        event.subject.fy = null;
      });
  }

  const resetView = () => {
    if (!zoomRef.current) return;
    d3.select(svgRef.current)
      .transition()
      .duration(500)
      .call(zoomRef.current.transform, initialTransformRef.current);
  };

  return (
    <div
      ref={wrapperRef}
      className={`graph-explorer ${className}`.trim()}
      style={height ? { height } : undefined}
    >
      {size && (
        <svg
          ref={svgRef}
          width={size.width}
          height={size.height}
          viewBox={`0 0 ${size.width} ${size.height}`}
          role="img"
          aria-label="Ingredient pairing graph"
        />
      )}
      <div className="graph-controls">
        <button onClick={resetView}>Reset View</button>
      </div>
    </div>
  );
}

export default GraphExplorer;
