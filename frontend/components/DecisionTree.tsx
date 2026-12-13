/**
 :: Decision tree visualization component
 * Show final and path using React Flow
 */

"use client";

import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import { useTranslations } from "next-intl";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useOnViewportChange,
  Edge,
  Connection,
  addEdge,
  Node as FlowNode,
  MarkerType,
  type OnNodeDrag,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { EndStateNode, InitialNode, StepNode, KeyDecisionNode } from "./CustomNode";
import { Node as ApiNode, Edge as ApiEdge, NodePositionUpdate } from "@/lib/api";
import { getLayoutedElements, getTopologyLayout, getTimelineLayout, hasTimeData, getTimeRange, LayoutNode, LayoutEdge, getProbabilityColor } from "@/lib/layout";
import NodeDetailPopover from "./NodeDetailPopover";
import TimelineRuler from "./TimelineRuler";

export interface TreeLayoutInfo {
  canvasWidth: number;
  timeToX?: (date: Date) => number;
}

interface DecisionTreeProps {
  nodes: ApiNode[];
  edges: ApiEdge[];
  onNodeClick?: (nodeId: string) => void;
  onPositionsChange?: (positions: NodePositionUpdate[]) => void;
  onNextNodesChange?: (nextNodeIds: string[]) => void;
  layoutDirection?: "TB" | "LR";
  frontierNodeIds?: string[];
  treeViewMode?: "topology" | "timeline";
  highlightedNodeIds?: string[];
  activeTimeWindow?: { start?: string; end?: string } | null;
  onLayoutComputed?: (info: TreeLayoutInfo) => void;
  onViewportChange?: (vp: { x: number; zoom: number }) => void;
}

// Define node type map
const nodeTypes = {
  endState: EndStateNode,
  initial: InitialNode,
  step: StepNode,
  keyDecision: KeyDecisionNode,
};

// Default empty array to avoid creating new references at each rendering
const EMPTY_FRONTIER: string[] = [];

/** Internal component: Monitors changes in the viewport in the ReactFlow text and reports them to the parent component. */
function ViewportReporter({ onChange }: { onChange: (vp: { x: number; zoom: number }) => void }) {
  useOnViewportChange({
    onChange: useCallback((vp: { x: number; y: number; zoom: number }) => {
      onChange({ x: vp.x, zoom: vp.zoom });
    }, [onChange]),
  });
  return null;
}

export default function DecisionTree({
  nodes: apiNodes,
  edges: apiEdges,
  onNodeClick,
  onPositionsChange,
  onNextNodesChange,
  layoutDirection = "TB",
  frontierNodeIds,
  treeViewMode = "topology",
  highlightedNodeIds,
  activeTimeWindow,
  onLayoutComputed,
  onViewportChange,
}: DecisionTreeProps) {
  // Use a stable empty array reference
  const stableFrontierNodeIds = frontierNodeIds ?? EMPTY_FRONTIER;
  const t = useTranslations();
  const [isClient, setIsClient] = useState(false);

  // Popover Status
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [popoverPosition, setPopoverPosition] = useState({ x: 0, y: 0 });
  const [selectedNodeData, setSelectedNodeData] = useState<ApiNode | null>(null);

  // For collecting drag and drag changes, shivering saving
  const pendingPositionChanges = useRef<Map<string, { x: number; y: number }>>(new Map());
  const saveTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect(() => {
    setIsClient(true);
  }, []);

  // Finds the current station (deepest used node, or initial node)
  const currentNodeId = useMemo(() => {
    const happenedNodes = apiNodes.filter(n => n.reality_status === "happened");

    if (happenedNodes.length === 0) {
      // Use initial node as the current station when there is no successful node
      const initialNode = apiNodes.find(n => n.node_type === "initial");
      console.log("[DecisionTree] No happened nodes, using initial:", initialNode?.id);
      return initialNode?.id || null;
    }

    // Build a map to find the deepest happy node
    const edgeMap = new Map<string, string[]>();
    apiEdges.forEach(e => {
      if (!edgeMap.has(e.source)) edgeMap.set(e.source, []);
      edgeMap.get(e.source)!.push(e.target);
    });

    // Current station = happy node without subsequent node
    const deepestNode = happenedNodes.find(node => {
      const children = edgeMap.get(node.id) || [];
      return !children.some(childId =>
        happenedNodes.some(h => h.id === childId)
      );
    });
    console.log("[DecisionTree] Deepest happened node:", deepestNode?.id);
    return deepestNode?.id || null;
  }, [apiNodes, apiEdges]);

  // Next stop = frontierNodeIds (has been transmitted) or a pending node originating from currentNodeId.
  const nextNodeIds = useMemo(() => {
    if (stableFrontierNodeIds.length > 0) {
      console.log("[DecisionTree] Using frontierNodeIds:", stableFrontierNodeIds);
      return stableFrontierNodeIds;  // Linear mode: use the imported frontier nodes
    }
    if (!currentNodeId) {
      console.log("[DecisionTree] No currentNodeId, returning empty");
      return [];
    }

    // Non-linear mode: calculate the pending node from the current station
    const edgesFromCurrent = apiEdges.filter(e => e.source === currentNodeId);
    console.log("[DecisionTree] Edges from current node:", currentNodeId, edgesFromCurrent);

    const nextIds = edgesFromCurrent
      .map(e => e.target)
      .filter(targetId => {
        const node = apiNodes.find(n => n.id === targetId);
        const isPending = node && node.reality_status === "pending";
        console.log("[DecisionTree] Target node:", targetId, "isPending:", isPending, "status:", node?.reality_status);
        return isPending;
      });

    console.log("[DecisionTree] Next node IDs:", nextIds);
    return nextIds;
  }, [stableFrontierNodeIds, currentNodeId, apiEdges, apiNodes]);

  // Notify the parent component when nextNodeIds changes.
  useEffect(() => {
    if (onNextNodesChange) {
      onNextNodesChange(nextNodeIds);
    }
  }, [nextNodeIds, onNextNodesChange]);

  // Active Line = Connect from the node that has already occurred to the edge of the next station
  const activeEdgeIds = useMemo(() => {
    const nextSet = new Set(nextNodeIds);
    // It's only active when it starts from the node that has already happened.
    const happenedNodeIds = new Set(
      apiNodes
        .filter(n => n.reality_status === "happened")
        .map(n => n.id)
    );
    // Use initial if nocturned node
    if (happenedNodeIds.size === 0) {
      const initialNode = apiNodes.find(n => n.node_type === "initial");
      if (initialNode) {
        happenedNodeIds.add(initialNode.id);
      }
    }
    return new Set(
      apiEdges
        .filter(e => happenedNodeIds.has(e.source) && nextSet.has(e.target))
        .map(e => e.id)
    );
  }, [nextNodeIds, apiEdges, apiNodes]);

  // Check for time data, use time-driven layout
  const useTimeLayout = useMemo(() => hasTimeData(apiNodes), [apiNodes]);
  const timeRange = useMemo(() => getTimeRange(apiNodes), [apiNodes]);

  // Layout Constant
  const DEPTH_SPACING = 250;

  // Whether to use timeline view (only when there is time data + LR direction + timeline mode is available)
  const isTimelineMode = useTimeLayout && layoutDirection === "LR" && treeViewMode === "timeline";

  // Use dagre or time-driven layout and mark front node
  const { layoutedNodes, layoutedEdges, canvasWidth, depthTimeRanges, timeToX } = useMemo(() => {
    let nodes: LayoutNode[];
    let edges: LayoutEdge[];
    let width = 1200; // Default width
    let depthRanges: Map<number, { min: Date; max: Date }> | undefined;
    let mapTimeToX: ((date: Date) => number) | undefined;

    if (useTimeLayout && layoutDirection === "LR") {
      if (treeViewMode === "timeline") {
        // Time-to-time layout (time axis view)
        const result = getTimelineLayout(apiNodes, apiEdges);
        nodes = result.nodes;
        edges = result.edges;
        width = result.canvasWidth;
        depthRanges = result.depthTimeRanges;
        mapTimeToX = result.timeToX;
      } else {
        // Top-Deep-Plus Layout (Top-Up View)
        const result = getTopologyLayout(apiNodes, apiEdges, {
          depthSpacing: DEPTH_SPACING,
        });
        nodes = result.nodes;
        edges = result.edges;
        width = result.canvasWidth;
        depthRanges = result.depthTimeRanges;
      }
    } else {
      // Standard Dagre Layout
      const result = getLayoutedElements(apiNodes, apiEdges, layoutDirection);
      nodes = result.nodes;
      edges = result.edges;
    }

    // Create Frontier Set and add information to node data
    const frontierSet = new Set(nextNodeIds);
    const highlightSet = new Set(highlightedNodeIds || []);
    console.log("[DecisionTree] Creating layoutedNodes with frontierSet:", Array.from(frontierSet));

    const nodesWithFrontier = nodes.map(node => {
      // If node is the end of automatic detection, it should not be marked as front node
      const isAutoDetectedEnd = node.data?.metadata?.is_auto_detected_end === true;
      const isFrontier = frontierSet.has(node.id) && !isAutoDetectedEnd;
      if (isFrontier) {
        console.log("[DecisionTree] Node marked as frontier:", node.id);
      }
      return {
        ...node,
        data: {
          ...node.data,
          isFrontier,
          isHighlighted: highlightSet.has(node.id),
        },
      };
    });
    return { layoutedNodes: nodesWithFrontier, layoutedEdges: edges, canvasWidth: width, depthTimeRanges: depthRanges, timeToX: mapTimeToX };
  }, [apiNodes, apiEdges, layoutDirection, nextNodeIds, useTimeLayout, treeViewMode, highlightedNodeIds]);

  // Report layout information to parent component (for synchronized time machine steps)
  useEffect(() => {
    onLayoutComputed?.({ canvasWidth, timeToX });
  }, [canvasWidth, timeToX, onLayoutComputed]);

  // A supporting function to generate side styles
  const createEdgeConfig = useCallback((e: LayoutEdge) => {
    const isActive = activeEdgeIds.has(e.id);
    const isCycleEdge = e.data?.is_cycle_edge === true;

    // Orange on the circular side, blue on the active side and grey on the ordinary side
    const strokeColor = isCycleEdge
      ? "#f97316"  // orange-500
      : isActive
        ? "#3b82f6"  // blue-500
        : "#94a3b8"; // slate-400

    return {
      ...e,
      type: "default",
      animated: isActive || isCycleEdge,  // There's animation on the loop.
      label: e.label,
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: strokeColor,
        width: 20,
        height: 20,
      },
      style: {
        stroke: strokeColor,
        strokeWidth: isActive ? 3 : 2,
        strokeDasharray: isCycleEdge ? "5,5" : undefined,  // Cyclical side with a dashed line
      },
      labelStyle: { fontSize: 12, fill: "#64748b" },
    };
  }, [activeEdgeIds]);

  // React Flow state - Initializes using an empty array, completely dependent on useEffect updates.
  const [nodes, setNodes, onNodesChange] = useNodesState<any>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<any>([]);

  // Update Node - Use a function to update complete replacement nodes
  useEffect(() => {
    // Create a completely new object reference for each node, add a timetamp to ensure that React Flow detects changes
    const timestamp = Date.now();
    const newNodes = layoutedNodes.map(node => ({
      ...node,
      data: {
        ...node.data,
        _updateKey: `${node.id}-${node.data.isFrontier}-${timestamp}`,
      },
    }));
    console.log("[DecisionTree] Setting nodes with update keys:", newNodes.map(n => ({ id: n.id, isFrontier: n.data.isFrontier, key: n.data._updateKey })));
    // Use function update to ensure full replacement rather than consolidation
    setNodes(() => newNodes);
  }, [layoutedNodes, setNodes]);

  // Update edge
  useEffect(() => {
    const newEdges = layoutedEdges.map(createEdgeConfig);
    setEdges(() => newEdges);
  }, [layoutedEdges, createEdgeConfig, setEdges]);

  // Process Node Click - Show Eject Box for Details
  const handleNodeClick = useCallback(
    (event: React.MouseEvent, node: any) => {
      // Found corresponding raw node data
      const originalNode = apiNodes.find(n => n.id === node.id);
      if (originalNode) {
        setSelectedNodeData(originalNode);
        // Set popup box position to click position offset for mouse
        setPopoverPosition({
          x: event.clientX + 10,
          y: event.clientY + 10,
        });
        setPopoverOpen(true);
      }
    },
    [apiNodes]
  );

  // Process the tag reality button click
  const handleMarkReality = useCallback(() => {
    if (selectedNodeData && onNodeClick) {
      // Linear reasoning mode: verify whether it is a front node
      const isLinearMode = stableFrontierNodeIds.length > 0;
      if (isLinearMode && !stableFrontierNodeIds.includes(selectedNodeData.id)) {
        // Non-frontier nodes, silent ignores (users should not see the "mark reality" button)
        console.warn("[DecisionTree] Cannot mark non-frontier node in linear mode:", selectedNodeData.id);
        setPopoverOpen(false);
        return;
      }

      onNodeClick(selectedNodeData.id);
    }
  }, [selectedNodeData, onNodeClick, stableFrontierNodeIds]);

  // Process node drag end - collect position changes and save them in a tremor
  const handleNodeDragStop: OnNodeDrag = useCallback(
    (event, node) => {
      console.log("[DecisionTree] Node drag stop:", node.id, node.position);
      console.log("[DecisionTree] onPositionsChange exists:", !!onPositionsChange);

      if (!onPositionsChange) return;

      // Collect location changes
      pendingPositionChanges.current.set(node.id, {
        x: node.position.x,
        y: node.position.y,
      });

      // Clears the previous timer
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }

      // Wrightened: 500 ms after saving all changes
      saveTimeoutRef.current = setTimeout(() => {
        const positions: NodePositionUpdate[] = Array.from(
          pendingPositionChanges.current.entries()
        ).map(([nodeId, pos]) => ({
          node_id: nodeId,
          x: pos.x,
          y: pos.y,
        }));

        console.log("[DecisionTree] Saving positions:", positions);

        if (positions.length > 0) {
          onPositionsChange(positions);
          pendingPositionChanges.current.clear();
        }
      }, 500);
    },
    [onPositionsChange]
  );

  // Clear Timer
  useEffect(() => {
    return () => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
    };
  }, []);

  // Get Node type for popover display
  const getNodeTypeForPopover = (nodeType?: string): "endState" | "initial" | "step" | "keyDecision" => {
    switch (nodeType) {
      case "end_state":
        return "endState";
      case "initial":
        return "initial";
      case "key_decision":
        return "keyDecision";
      default:
        return "step";
    }
  };

  // If rendered on the service side, return load placeholder
  if (!isClient) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-slate-50">
        <div className="text-slate-500">{t('decisionTree.loadingTree')}</div>
      </div>
    );
  }

  return (
    <div className="w-full h-full" data-testid="decision-tree">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={handleNodeClick}
        onNodeDragStop={handleNodeDragStop}
        nodeTypes={nodeTypes}
        {...(isTimelineMode
          ? { defaultViewport: { x: 0, y: 0, zoom: 0.5 } }
          : { fitView: true, fitViewOptions: { maxZoom: 1, padding: 0.1 }, defaultViewport: { x: 0, y: 0, zoom: 1 } }
        )}
        minZoom={0.1}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        data-testid="react-flow-canvas"
      >
        {/* Synchronization of visual changes */}
        {onViewportChange && <ViewportReporter onChange={onViewportChange} />}
        <Background color="#e2e8f0" gap={16} />
        <Controls />
        <MiniMap
          nodeColor={(node) => {
            const data = node.data as { realityStatus?: string; metadata?: Record<string, any>; isFrontier?: boolean; probability?: number };
            if (data.realityStatus === "happened") return "#10b981"; // green
            if (data.realityStatus === "excluded") return "#ef4444"; // red
            if (data.isFrontier) return "#3b82f6"; // blue for frontier nodes
            if (data.metadata?.is_auto_detected_end) return getProbabilityColor(data.probability); // probability-based color for end states
            return "#cbd5e1";
          }}
          maskColor="rgba(0, 0, 0, 0.1)"
        />

        {/* Time-axis scale (only shown in time-driven layout) */}
        {useTimeLayout && layoutDirection === "LR" && (
          <TimelineRuler
            timeRange={timeRange}
            canvasWidth={canvasWidth}
            depthSpacing={DEPTH_SPACING}
            depthTimeRanges={depthTimeRanges}
            timeToX={timeToX}
            activeTimeWindow={activeTimeWindow}
          />
        )}
      </ReactFlow>

      {/* Popup Box for Node Details */}
      {selectedNodeData && (
        <NodeDetailPopover
          isOpen={popoverOpen}
          onClose={() => {
            setPopoverOpen(false);
            setSelectedNodeData(null);
          }}
          position={popoverPosition}
          title={selectedNodeData.label}
          description={selectedNodeData.description}
          probability={selectedNodeData.probability}
          nodeType={getNodeTypeForPopover(selectedNodeData.node_type)}
          realityStatus={selectedNodeData.reality_status}
          metadata={selectedNodeData.metadata}
          onMarkReality={handleMarkReality}
          canMarkReality={(() => {
            if (!onNodeClick) return false;
            // Linear reasoning mode: only frontier nodes can be marked
            const isLinearMode = stableFrontierNodeIds.length > 0;
            if (isLinearMode) {
              return stableFrontierNodeIds.includes(selectedNodeData.id);
            }
            // Final priority mode: Use nextNodeIds.
            return nextNodeIds.includes(selectedNodeData.id);
          })()}
          predictedTime={selectedNodeData.predicted_time}
          actualTime={selectedNodeData.actual_time}
          sources={selectedNodeData.sources}
        />
      )}
    </div>
  );
}
