import React, { useMemo, useState } from 'react'
import { Activity, GitBranch, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react'
import { CausalEdge, CausalGraphSnapshot, VariableSpec } from '../types'

interface Props {
  graph: CausalGraphSnapshot
  currentValues: Record<string, number>
  activeInterventions: Record<string, number>
  highlightedPaths?: string[][]
  selectedNode: string | null
  onSelectNode: (name: string | null) => void
  onRediscover: () => void
  isRediscovering?: boolean
}

const CATEGORY_STYLE: Record<
  VariableSpec['category'],
  { border: string; bg: string; badge: string; text: string; label: string }
> = {
  environment: {
    border: '#8B5CF6',
    bg: 'rgba(139, 92, 246, 0.12)',
    badge: '#8B5CF6',
    text: '#DDD6FE',
    label: 'ENV',
  },
  control: {
    border: '#22D3EE',
    bg: 'rgba(34, 211, 238, 0.12)',
    badge: '#06B6D4',
    text: '#CFFAFE',
    label: 'LEVER',
  },
  event: {
    border: '#EC4899',
    bg: 'rgba(236, 72, 153, 0.12)',
    badge: '#EC4899',
    text: '#FCE7F3',
    label: 'EVENT',
  },
  sensor: {
    border: '#F59E0B',
    bg: 'rgba(245, 158, 11, 0.10)',
    badge: '#D97706',
    text: '#FEF3C7',
    label: 'SENSOR',
  },
  target: {
    border: '#F43F5E',
    bg: 'rgba(244, 63, 94, 0.16)',
    badge: '#E11D48',
    text: '#FFE4E6',
    label: 'TARGET',
  },
}

export const CausalGraphPanel: React.FC<Props> = ({
  graph,
  currentValues,
  activeInterventions,
  highlightedPaths = [],
  selectedNode,
  onSelectNode,
  onRediscover,
  isRediscovering = false,
}) => {
  const [hoveredEdge, setHoveredEdge] = useState<CausalEdge | null>(null)

  const highlightedEdgeSet = useMemo(() => {
    const set = new Set<string>()
    for (const path of highlightedPaths) {
      for (let i = 0; i < path.length - 1; i++) {
        set.add(`${path[i]}->${path[i + 1]}`)
      }
    }
    return set
  }, [highlightedPaths])

  // Compute topological depth (longest path from roots) for clean left-to-right DAG layout
  const layout = useMemo(() => {
    const W = 860
    const H = 410
    const nodeNames = graph.nodes.map((n) => n.name)
    const specMap = new Map(graph.nodes.map((n) => [n.name, n]))
    const parents = new Map<string, string[]>()
    nodeNames.forEach((n) => parents.set(n, []))
    graph.edges.forEach((e) => {
      if (parents.has(e.target)) parents.get(e.target)!.push(e.source)
    })

    const depth = new Map<string, number>()
    for (const name of graph.topological_order) {
      const ps = parents.get(name) || []
      const d = ps.length === 0 ? 0 : Math.max(...ps.map((p) => (depth.get(p) ?? 0) + 1))
      depth.set(name, d)
    }
    // Force target node to rightmost column for visual clarity
    const maxNonTarget = Math.max(
      1,
      ...nodeNames
        .filter((n) => specMap.get(n)?.category !== 'target')
        .map((n) => depth.get(n) ?? 0)
    )
    for (const n of nodeNames) {
      const spec = specMap.get(n)
      if (spec?.category === 'target') {
        depth.set(n, maxNonTarget + 1)
      }
    }

    const layers = new Map<number, string[]>()
    for (const n of graph.topological_order) {
      const d = depth.get(n) ?? 0
      if (!layers.has(d)) layers.set(d, [])
      layers.get(d)!.push(n)
    }

    const sortedDepths = Array.from(layers.keys()).sort((a, b) => a - b)
    const numCols = Math.max(1, sortedDepths.length)
    const padX = 95
    const padY = 54
    const colStep = numCols > 1 ? (W - padX * 2) / (numCols - 1) : 0

    const pos = new Map<string, { x: number; y: number }>()
    sortedDepths.forEach((d, colIdx) => {
      const colNodes = layers.get(d)!
      const rowStep = (H - padY * 2) / Math.max(1, colNodes.length)
      colNodes.forEach((name, rowIdx) => {
        const y =
          colNodes.length === 1
            ? H / 2
            : padY + rowStep * (rowIdx + 0.5)
        pos.set(name, { x: padX + colIdx * colStep, y })
      })
    })

    return { W, H, pos, specMap }
  }, [graph])

  return (
    <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl flex flex-col overflow-hidden shadow-lg">
      {/* Header */}
      <div className="px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 bg-[#111927]">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-cyan-500/10 border border-cyan-500/25 text-cyan-400">
            <GitBranch className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-100 tracking-tight">
              Dynamic Causal Graph (SCM)
            </h2>
            <p className="text-[11px] text-slate-400">
              {graph.discovery_method} · v{graph.graph_version} · {graph.edges.length} edges ·{' '}
              {graph.sample_count} rolling ticks
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium bg-emerald-500/10 text-emerald-300 border border-emerald-500/25">
            <ShieldCheck className="w-3.5 h-3.5" />
            Stability {(graph.avg_edge_stability * 100).toFixed(0)}%
          </span>
          <button
            onClick={onRediscover}
            disabled={isRediscovering}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRediscovering ? 'animate-spin' : ''}`} />
            Re-discover
          </button>
        </div>
      </div>

      {/* Legend Bar */}
      <div className="px-4 py-2 border-b border-[#1A2436] bg-[#0C121D] flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="flex flex-wrap items-center gap-3">
          {(['control', 'environment', 'event', 'sensor', 'target'] as const).map((cat) => (
            <span key={cat} className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-sm"
                style={{ backgroundColor: CATEGORY_STYLE[cat].border }}
              />
              <span>{CATEGORY_STYLE[cat].label}</span>
            </span>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <span className="w-4 h-0.5 bg-cyan-400 inline-block" /> Positive cause
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-4 h-0.5 bg-emerald-400 inline-block" /> Mitigating (-)
          </span>
          <span className="inline-flex items-center gap-1 text-amber-300">
            <Sparkles className="w-3 h-3" /> Hover edge / click node
          </span>
        </div>
      </div>

      {/* SVG Canvas */}
      <div className="relative bg-[#090D16] flex-1 min-h-[370px]">
        <svg
          viewBox={`0 0 ${layout.W} ${layout.H}`}
          className="w-full h-full min-h-[370px] select-none"
        >
          <defs>
            <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
              <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#131C2E" strokeWidth="0.7" />
            </pattern>
            <marker
              id="arrow-pos"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#38BDF8" />
            </marker>
            <marker
              id="arrow-neg"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#10B981" />
            </marker>
            <marker
              id="arrow-hi"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#FBBF24" />
            </marker>
          </defs>

          <rect width={layout.W} height={layout.H} fill="url(#grid)" />

          {/* Edges */}
          {graph.edges.map((edge) => {
            const p1 = layout.pos.get(edge.source)
            const p2 = layout.pos.get(edge.target)
            if (!p1 || !p2) return null

            const dx = p2.x - p1.x
            const dy = p2.y - p1.y
            const dist = Math.hypot(dx, dy) || 1
            const ux = dx / dist
            const uy = dy / dist
            // Offset start/end to node rectangle boundary (~64x26)
            const x1 = p1.x + ux * 64
            const y1 = p1.y + uy * 22
            const x2 = p2.x - ux * 68
            const y2 = p2.y - uy * 24

            const mx = (x1 + x2) / 2
            const my = (y1 + y2) / 2 - (Math.abs(dy) < 20 ? 18 : 0)
            const pathD = `M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`

            const key = `${edge.source}->${edge.target}`
            const isHighlighted =
              highlightedEdgeSet.has(key) ||
              hoveredEdge?.source === edge.source && hoveredEdge?.target === edge.target ||
              selectedNode === edge.source ||
              selectedNode === edge.target

            const isNeg = edge.weight < 0
            const strokeColor = isHighlighted
              ? '#FBBF24'
              : isNeg
              ? '#10B981'
              : '#38BDF8'
            const strokeW = Math.min(4.2, Math.max(1.4, Math.abs(edge.weight) * 3.2))
            const opacity =
              selectedNode && selectedNode !== edge.source && selectedNode !== edge.target && highlightedEdgeSet.size === 0
                ? 0.25
                : isHighlighted
                ? 1
                : 0.68

            return (
              <g
                key={key}
                className="cursor-pointer"
                onMouseEnter={() => setHoveredEdge(edge)}
                onMouseLeave={() => setHoveredEdge(null)}
              >
                {/* Invisible wider hit target */}
                <path d={pathD} fill="none" stroke="transparent" strokeWidth={14} />
                <path
                  d={pathD}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={strokeW}
                  strokeOpacity={opacity}
                  markerEnd={
                    isHighlighted
                      ? 'url(#arrow-hi)'
                      : isNeg
                      ? 'url(#arrow-neg)'
                      : 'url(#arrow-pos)'
                  }
                />
                {isHighlighted && (
                  <path
                    d={pathD}
                    fill="none"
                    stroke="#FEF08A"
                    strokeWidth={1.6}
                    className="causal-flow-edge"
                  />
                )}
                {/* Edge weight pill */}
                <g transform={`translate(${(x1 + 2 * mx + x2) / 4}, ${(y1 + 2 * my + y2) / 4})`}>
                  <rect
                    x={-19}
                    y={-9}
                    width={38}
                    height={17}
                    rx={4}
                    fill="#0D1422"
                    stroke={isHighlighted ? '#FBBF24' : '#233148'}
                    strokeWidth={1}
                    opacity={opacity > 0.4 ? 0.95 : 0.4}
                  />
                  <text
                    textAnchor="middle"
                    dy="3.5"
                    fontSize="9.5"
                    fontFamily="ui-monospace, monospace"
                    fill={isNeg ? '#6EE7B7' : '#BAE6FD'}
                    opacity={opacity > 0.4 ? 1 : 0.4}
                  >
                    {edge.weight >= 0 ? '+' : ''}
                    {edge.weight.toFixed(2)}
                  </text>
                </g>
              </g>
            )
          })}

          {/* Nodes */}
          {graph.nodes.map((spec) => {
            const p = layout.pos.get(spec.name)
            if (!p) return null
            const st = CATEGORY_STYLE[spec.category]
            const val = currentValues[spec.name] ?? spec.nominal_val
            const isTarget = spec.category === 'target'
            const isSelected = selectedNode === spec.name
            const isIntervened = spec.name in activeInterventions

            const formattedVal = isTarget
              ? `${(val * 100).toFixed(1)}%`
              : `${val.toFixed(val >= 100 ? 0 : 1)}${spec.unit ? ` ${spec.unit}` : ''}`

            return (
              <g
                key={spec.name}
                transform={`translate(${p.x}, ${p.y})`}
                className="cursor-pointer"
                onClick={() => onSelectNode(isSelected ? null : spec.name)}
              >
                <rect
                  x={-64}
                  y={-27}
                  width={128}
                  height={54}
                  rx={9}
                  fill={isTarget && val >= 0.5 ? 'rgba(244, 63, 94, 0.25)' : '#111827'}
                  stroke={isSelected ? '#FBBF24' : isIntervened ? '#10B981' : st.border}
                  strokeWidth={isSelected || isIntervened ? 2.4 : 1.5}
                />
                {/* Top category stripe */}
                <rect
                  x={-64}
                  y={-27}
                  width={128}
                  height={16}
                  rx={4}
                  fill={st.bg}
                />
                <text
                  x={-56}
                  y={-15.5}
                  fontSize="8.5"
                  fontWeight="700"
                  letterSpacing="0.06em"
                  fill={st.text}
                >
                  {st.label}
                  {isIntervened ? ' · DO()' : ''}
                </text>
                <text
                  x={0}
                  y={4}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="600"
                  fill="#F1F5F9"
                >
                  {spec.label}
                </text>
                <text
                  x={0}
                  y={19.5}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="700"
                  fontFamily="ui-monospace, monospace"
                  fill={isTarget ? (val >= 0.5 ? '#FDA4AF' : '#6EE7B7') : '#93C5FD'}
                >
                  {formattedVal}
                </text>
              </g>
            )
          })}
        </svg>

        {/* Floating Edge Inspector Tooltip */}
        {hoveredEdge && (
          <div className="absolute bottom-3 left-3 bg-[#0D1524]/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl backdrop-blur pointer-events-none">
            <div className="font-semibold text-cyan-300 flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5" />
              {hoveredEdge.source} → {hoveredEdge.target}
              {hoveredEdge.lag > 0 && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300">
                  lag t-{hoveredEdge.lag}
                </span>
              )}
              {hoveredEdge.status !== 'stable' && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 uppercase">
                  {hoveredEdge.status}
                </span>
              )}
            </div>
            <div className="mt-1 grid grid-cols-3 gap-3 text-[11px] text-slate-300 font-mono">
              <span>β = {hoveredEdge.weight.toFixed(3)}</span>
              <span>r_partial = {hoveredEdge.partial_corr.toFixed(3)}</span>
              <span>p = {hoveredEdge.p_value.toExponential(1)}</span>
              <span>Stability: {(hoveredEdge.bootstrap_stability * 100).toFixed(0)}%</span>
              <span>Dir Conf: {(hoveredEdge.direction_confidence * 100).toFixed(0)}%</span>
              <span>Slope: {hoveredEdge.raw_slope.toFixed(3)}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
