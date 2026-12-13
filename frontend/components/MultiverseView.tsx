/**
 :: Time Planning Bureau - Multi-Cosmos egg interface
 * Bureau of Time - Multiverse Easter Egg
 *
 :: A powerful version of the historical visualization interface that demonstrates the concept of multiple cosmic versions
 */

"use client";

import { useEffect, useState, useMemo, useCallback, lazy, Suspense } from "react";
import { createPortal } from "react-dom";
import { useTranslations } from "next-intl";
import apiClient, { EndState } from "@/lib/api";

// Dynamic import of 3D components (reduce initial loading)
const MultiverseView3D = lazy(() => import("./MultiverseView3D"));

// View Mode
type ViewMode = "2d" | "3d";

// Version Information Interface
interface VersionInfo {
  id: string;
  version_number: number;
  label?: string;
  source: string;
  created_at: string;
  parent_version_id?: string;
  tree_id: string;
  tree_number: number;
  has_children: boolean;
}

// Version Tree Node
interface TreeNode {
  version: VersionInfo;
  children: TreeNode[];
  x: number;
  y: number;
  depth: number;
}

// Side information
interface Edge {
  id: string;
  from: { x: number; y: number };
  to: { x: number; y: number };
}

// Final data (each version)
interface VersionEndStates {
  active: EndState[];
  excluded: EndState[];
}

interface MultiverseViewProps {
  versions: VersionInfo[];
  projectId: string;
  onClose: () => void;
  currentVersionId?: string;
}

export default function MultiverseView({
  versions,
  projectId,
  onClose,
  currentVersionId,
}: MultiverseViewProps) {
  const t = useTranslations("multiverse");
  const [mounted, setMounted] = useState(false);
  const [versionEndStates, setVersionEndStates] = useState<Map<string, VersionEndStates>>(new Map());
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<ViewMode>("2d");

  // Scale Status
  const [scale, setScale] = useState(1);
  const MIN_SCALE = 0.3;
  const MAX_SCALE = 2;
  const SCALE_STEP = 0.1;

  // Drag to horizontal status
  const [position, setPosition] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });

  // Zoom Processing Functions
  const handleZoomIn = useCallback(() => {
    setScale((s) => Math.min(MAX_SCALE, s + SCALE_STEP));
  }, []);

  const handleZoomOut = useCallback(() => {
    setScale((s) => Math.max(MIN_SCALE, s - SCALE_STEP));
  }, []);

  const handleResetZoom = useCallback(() => {
    setScale(1);
    setPosition({ x: 0, y: 0 });
  }, []);

  // Roller scale (direct support, no need to hold Ctrl)
  const handleWheel = useCallback(
    (e: React.WheelEvent) => {
      e.preventDefault();
      const delta = e.deltaY > 0 ? -SCALE_STEP : SCALE_STEP;
      setScale((s) => Math.max(MIN_SCALE, Math.min(MAX_SCALE, s + delta)));
    },
    []
  );

  // Drag Start
  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    // Only respond to left
    if (e.button !== 0) return;
    setIsDragging(true);
    setDragStart({ x: e.clientX - position.x, y: e.clientY - position.y });
  }, [position]);

  // Draging
  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!isDragging) return;
    setPosition({
      x: e.clientX - dragStart.x,
      y: e.clientY - dragStart.y,
    });
  }, [isDragging, dragStart]);

  // Drag End
  const handleMouseUp = useCallback(() => {
    setIsDragging(false);
  }, []);

  // End drag when the mouse leaves
  const handleMouseLeave = useCallback(() => {
    setIsDragging(false);
  }, []);

  useEffect(() => {
    setMounted(true);
    return () => setMounted(false);
  }, []);

  // Loads final data for each version
  useEffect(() => {
    async function loadEndStates() {
      setLoading(true);
      const dataMap = new Map<string, VersionEndStates>();

      for (const version of versions) {
        try {
          const graphData = await apiClient.getGraph(projectId, version.id);

          // Separation of active and excluded finals
          const excludedNodeIds = new Set(
            graphData.nodes
              .filter((n: any) => n.reality_status === "excluded" && n.node_type === "end_state")
              .map((n: any) => n.id)
          );

          const endStates = graphData.end_states || [];
          const active = endStates.filter((es: EndState) => !excludedNodeIds.has(es.id));
          const excluded = endStates.filter((es: EndState) => excludedNodeIds.has(es.id));

          dataMap.set(version.id, { active, excluded });
        } catch (err) {
          console.error(`Failed to load end states for version ${version.id}:`, err);
          dataMap.set(version.id, { active: [], excluded: [] });
        }
      }

      setVersionEndStates(dataMap);
      setLoading(false);
    }

    if (versions.length > 0) {
      loadEndStates();
    }
  }, [versions, projectId]);

  // Build Version Tree
  const { tree, edges, svgSize } = useMemo(() => {
    if (versions.length === 0) {
      return { tree: null, edges: [], svgSize: { width: 800, height: 600 } };
    }

    // Build a tree by pressing parent_version_id.
    const versionMap = new Map<string, VersionInfo>();
    versions.forEach((v) => versionMap.set(v.id, v));

    // Root node found (no parent or parent is not in list)
    const roots: VersionInfo[] = [];
    const childrenMap = new Map<string, VersionInfo[]>();

    versions.forEach((v) => {
      if (!v.parent_version_id || !versionMap.has(v.parent_version_id)) {
        roots.push(v);
      } else {
        const siblings = childrenMap.get(v.parent_version_id) || [];
        siblings.push(v);
        childrenMap.set(v.parent_version_id, siblings);
      }
    });

    // Recursive Build Tree
    function buildNode(version: VersionInfo, depth: number): TreeNode {
      const children = (childrenMap.get(version.id) || [])
        .sort((a, b) => a.version_number - b.version_number)
        .map((child) => buildNode(child, depth + 1));

      return {
        version,
        children,
        x: 0,
        y: 0,
        depth,
      };
    }

    // Layout Parameter
    const NODE_WIDTH = 320;
    const NODE_HEIGHT = 180;
    const HORIZONTAL_GAP = 120; // Horizontal spacing between nodes
    const VERTICAL_GAP = 100;   // Vertical spacing between branches

    // Horizontal layout: spread from left to right, branch up and down
    let currentY = 100;

    function layoutNode(node: TreeNode, x: number): void {
      node.x = x;

      if (node.children.length === 0) {
        // Leaf nodes, assign Y position
        node.y = currentY;
        currentY += NODE_HEIGHT + VERTICAL_GAP;
      } else {
        // First layout subnode (extends to right)
        node.children.forEach((child) => {
          layoutNode(child, x + NODE_WIDTH + HORIZONTAL_GAP);
        });

        // Parent point Y Centred over Sons
        const firstChild = node.children[0];
        const lastChild = node.children[node.children.length - 1];
        node.y = (firstChild.y + lastChild.y) / 2;
      }
    }

    // Build a tree for all root nodes
    const allTrees: TreeNode[] = roots
      .sort((a, b) => a.tree_number - b.tree_number || a.version_number - b.version_number)
      .map((root) => buildNode(root, 0));

    // Layout of all trees (horizontal: starting on the left)
    allTrees.forEach((rootNode) => {
      layoutNode(rootNode, 100);
    });

    // Collect all sides (horizontal connections: right to left)
    const allEdges: Edge[] = [];
    function collectEdges(node: TreeNode) {
      node.children.forEach((child) => {
        allEdges.push({
          id: `${node.version.id}-${child.version.id}`,
          from: { x: node.x + NODE_WIDTH, y: node.y + NODE_HEIGHT / 2 },
          to: { x: child.x, y: child.y + NODE_HEIGHT / 2 },
        });
        collectEdges(child);
      });
    }
    allTrees.forEach(collectEdges);

    // Calculate the size of SVG.
    let maxX = 0;
    let maxY = 0;
    function findMaxBounds(node: TreeNode) {
      maxX = Math.max(maxX, node.x + NODE_WIDTH);
      maxY = Math.max(maxY, node.y + NODE_HEIGHT);
      node.children.forEach(findMaxBounds);
    }
    allTrees.forEach(findMaxBounds);

    return {
      tree: allTrees,
      edges: allEdges,
      svgSize: {
        width: Math.max(800, maxX + 80),
        height: Math.max(600, maxY + 120),
      },
    };
  }, [versions]);

  // Get Probability Colour Class
  const getProbabilityClass = (prob: number) => {
    if (prob >= 0.6) return "prob-high";
    if (prob >= 0.3) return "prob-medium";
    return "prob-low";
  };

  // Formatting Date
  const formatDate = (dateStr: string) => {
    const date = new Date(dateStr);
    return date.toLocaleString("zh-CN", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  // Get a version of the display name (consistent with the history of the version)
  const getVersionDisplayName = (version: VersionInfo) => {
    return version.label || `v${version.version_number}`;
  };

  // Collect all nodes for rendering cards
  const allNodes = useMemo(() => {
    if (!tree) return [];
    const nodes: { node: TreeNode; index: number }[] = [];
    let index = 0;

    const traverse = (node: TreeNode) => {
      nodes.push({ node, index });
      index++;
      node.children.forEach(traverse);
    };

    tree.forEach(traverse);
    return nodes;
  }, [tree]);

  // Rendering version card (HTML, using absolute positioning)
  const renderVersionCard = useCallback(
    (node: TreeNode, index: number) => {
      const { version } = node;
      const endStates = versionEndStates.get(version.id) || { active: [], excluded: [] };
      const isCurrentVersion = version.id === currentVersionId;

      return (
        <div
          key={version.id}
          style={{
            position: 'absolute',
            left: `${node.x}px`,
            top: `${node.y}px`,
            width: '320px',
            animationDelay: `${index * 0.1}s`,
          }}
          className={`version-node node-enter p-4 ${
            isCurrentVersion ? "version-node-active ring-2 ring-purple-500" : ""
          }`}
        >
          {/* The head of the version */}
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <div
                className={`w-3 h-3 rounded-full ${
                  isCurrentVersion ? "bg-purple-400 shadow-lg shadow-purple-400/50" : "bg-blue-400 shadow-lg shadow-blue-400/50"
                }`}
              />
              <span className="text-white text-lg font-semibold">
                {getVersionDisplayName(version)}
              </span>
              {version.source === "restructure" && (
                <span className="text-xs px-2 py-0.5 bg-purple-500/30 text-purple-300 rounded-full">
                  {t("restructured")}
                </span>
              )}
              {isCurrentVersion && (
                <span className="text-xs px-2 py-0.5 bg-purple-500/50 text-purple-200 rounded-full font-medium">
                  {t("current")}
                </span>
              )}
            </div>
            <span className="text-slate-500 text-xs">
              {formatDate(version.created_at)}
            </span>
          </div>

          {/* Final Card Stack */}
          <div className="end-state-stack flex flex-wrap gap-3">
            {endStates.active.slice(0, 4).map((es, i) => (
              <div
                key={es.id}
                className="end-state-card flex-shrink-0"
                style={{ animationDelay: `${index * 0.1 + i * 0.05}s` }}
              >
                <div className="text-slate-300 text-sm mb-1 truncate max-w-[80px]">
                  {es.label.length > 6 ? es.label.slice(0, 6) + "..." : es.label}
                </div>
                <div className={`text-xl font-bold ${getProbabilityClass(es.probability)}`}>
                  {Math.round(es.probability * 100)}%
                </div>
              </div>
            ))}

            {endStates.active.length > 4 && (
              <div className="end-state-card flex-shrink-0 flex items-center justify-center">
                <span className="text-slate-400 text-base font-medium">
                  +{endStates.active.length - 4}
                </span>
              </div>
            )}
          </div>

          {/* Excluded Final */}
          {endStates.excluded.length > 0 && (
            <div className="mt-3 text-sm text-slate-500">
              {t("excludedEndStates", { count: endStates.excluded.length })}
            </div>
          )}
        </div>
      );
    },
    [versionEndStates, currentVersionId, t]
  );

  // Rendering the Line of Destiny
  const renderEdges = useCallback(() => {
    return edges.map((edge, i) => {
      // Create a Bézier curve path - horizontal control point for horizontal layout
      const midX = (edge.from.x + edge.to.x) / 2;
      const deltaY = Math.abs(edge.to.y - edge.from.y);

      // If it's like a horizontal line, add a curve to make it more visible.
      const curveOffset = deltaY < 20 ? 30 : 0;
      const path = `M ${edge.from.x} ${edge.from.y} C ${midX} ${edge.from.y - curveOffset}, ${midX} ${edge.to.y - curveOffset}, ${edge.to.x} ${edge.to.y}`;

      return (
        <g key={edge.id}>
          {/* Light background */}
          <path
            d={path}
            fill="none"
            stroke="url(#aurora-gradient)"
            strokeWidth="6"
            strokeOpacity="0.3"
            className="timeline-edge"
            style={{ animationDelay: `${i * 0.2}s` }}
          />
          {/* Main */}
          <path
            d={path}
            fill="none"
            stroke="url(#aurora-gradient)"
            strokeWidth="2"
            className="timeline-edge"
            style={{ animationDelay: `${i * 0.2}s` }}
          />
          {/* Connect points */}
          <circle cx={edge.from.x} cy={edge.from.y} r="4" className="connection-point" />
          <circle cx={edge.to.x} cy={edge.to.y} r="4" className="connection-point" />
        </g>
      );
    });
  }, [edges]);

  if (!mounted) return null;

  // If 3D mode, render 3D component
  if (viewMode === "3d") {
    return (
      <Suspense
        fallback={
          <div
            className="fixed inset-0 z-[99999] bg-[#030308] flex items-center justify-center"
          >
            <div className="text-white/50 flex flex-col items-center gap-4">
              <div className="w-12 h-12 border-2 border-purple-500/30 border-t-purple-500 rounded-full animate-spin" />
              <span className="text-lg tracking-wider">{t("connecting")}</span>
            </div>
          </div>
        }
      >
        <MultiverseView3D
          versions={versions}
          projectId={projectId}
          currentVersionId={currentVersionId}
          onClose={onClose}
          onSwitchTo2D={() => setViewMode("2d")}
        />
      </Suspense>
    );
  }

  const content = (
    <div
      className="multiverse-container multiverse-enter flex flex-col"
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        width: '100vw',
        height: '100vh',
        zIndex: 99999,
        isolation: 'isolate',
        backgroundColor: '#050510',
      }}
    >
      {/* Star Background */}
      <div className="multiverse-stars absolute inset-0 pointer-events-none" />

      {/* Top Bar */}
      <header className="relative z-10 flex items-center justify-between px-8 py-6 border-b border-white/5">
        <button
          onClick={onClose}
          className="flex items-center gap-2 text-white/50 hover:text-white/90 transition-colors group"
        >
          <svg
            className="w-5 h-5 group-hover:-translate-x-1 transition-transform"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
          </svg>
          <span>{t("backToReality")}</span>
        </button>

        <div className="text-center">
          <h1 className="text-3xl font-bold tracking-[0.2em] gradient-text">
            {t("title")}
          </h1>
          <p className="text-[10px] tracking-[0.4em] text-slate-500 mt-1 uppercase">
            {t("subtitle")}
          </p>
        </div>

        <div className="w-32 flex items-center justify-end gap-3">
          {/* 2D/3D Switch - This code only runs in 2D mode here. */}
          <div className="flex bg-slate-800/50 rounded-lg p-1">
            <button
              className="px-3 py-1 text-xs font-medium rounded bg-purple-600 text-white shadow-lg shadow-purple-600/30"
            >
              2D
            </button>
            <button
              onClick={() => setViewMode("3d")}
              className="px-3 py-1 text-xs font-medium rounded text-slate-400 hover:text-white transition-all"
            >
              3D
            </button>
          </div>
          <span className="text-sm text-slate-400">
            {versions.length} {t("timelines")}
          </span>
        </div>
      </header>

      {/* Main Content Area */}
      <div
        className={`relative flex-1 overflow-hidden multiverse-perspective ${isDragging ? 'cursor-grabbing' : 'cursor-grab'}`}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseLeave}
      >
        {loading ? (
          <div className="flex items-center justify-center h-full">
            <div className="text-white/50 flex flex-col items-center gap-4">
              <div className="w-12 h-12 border-2 border-purple-500/30 border-t-purple-500 rounded-full animate-spin" />
              <span className="text-lg tracking-wider">{t("connecting")}</span>
            </div>
          </div>
        ) : (
          <div
            className="multiverse-3d-scene relative"
            style={{
              paddingLeft: '60px',
              paddingRight: '100px',
              paddingTop: '40px',
              paddingBottom: '40px',
              transform: `translate(${position.x}px, ${position.y}px) scale(${scale})`,
              transformOrigin: 'top left',
              userSelect: isDragging ? 'none' : 'auto',
            }}
          >
            {/* SVG only renders the edges (fate line) */}
            <svg
              width={svgSize.width}
              height={svgSize.height}
              className="absolute top-[40px] left-[60px] pointer-events-none"
              style={{ zIndex: 1 }}
            >
              <defs>
                {/* Auroral gradient */}
                <linearGradient id="aurora-gradient" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#3b82f6" stopOpacity="0.6" />
                  <stop offset="30%" stopColor="#8b5cf6" stopOpacity="1" />
                  <stop offset="70%" stopColor="#ec4899" stopOpacity="0.8" />
                  <stop offset="100%" stopColor="#3b82f6" stopOpacity="0.6" />
                </linearGradient>

                {/* Lightizing Filters */}
                <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
                  <feGaussianBlur stdDeviation="4" result="coloredBlur" />
                  <feMerge>
                    <feMergeNode in="coloredBlur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {/* Rendering the Line of Destiny */}
              <g>{renderEdges()}</g>
            </svg>

            {/* HTML Card layer */}
            <div
              style={{
                width: svgSize.width,
                height: svgSize.height,
                zIndex: 10,
                position: 'relative',
              }}
            >
              {allNodes.map(({ node, index }) => renderVersionCard(node, index))}
            </div>
          </div>
        )}

        {/* Scale Control Panel */}
        <div className="fixed bottom-20 right-6 z-20 flex flex-col gap-2 bg-slate-800/80 backdrop-blur-sm rounded-lg p-2 border border-white/10">
          <button
            onClick={handleZoomIn}
            disabled={scale >= MAX_SCALE}
            className="w-8 h-8 flex items-center justify-center text-white/70 hover:text-white hover:bg-white/10 rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed"
            title="Zoom in (on wheel)"
          >
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 6v12M6 12h12" />
            </svg>
          </button>
          <button
            onClick={handleResetZoom}
            className="w-8 h-8 flex items-center justify-center text-xs font-medium text-white/70 hover:text-white hover:bg-white/10 rounded transition-colors"
            title="Reset Scale"
          >
            {Math.round(scale * 100)}%
          </button>
          <button
            onClick={handleZoomOut}
            disabled={scale <= MIN_SCALE}
            className="w-8 h-8 flex items-center justify-center text-white/70 hover:text-white hover:bg-white/10 rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed"
            title="Zoom out (under wheel)"
          >
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 12h12" />
            </svg>
          </button>
        </div>
      </div>

      {/* Introduction at the bottom */}
      <footer className="relative z-10 text-center py-4 border-t border-white/5">
        <p className="text-sm text-slate-500 italic font-light tracking-wide">
          "{t("quote")}"
        </p>
      </footer>

      {/* Operation Hint */}
      <div className="absolute bottom-4 right-6 text-xs text-slate-600 flex items-center gap-4">
        <span>{t("controls.drag2d")}</span>
        <span>{t("controls.scroll")}</span>
        <span>{t("pressEsc")}</span>
      </div>
    </div>
  );

  return createPortal(content, document.body);
}
