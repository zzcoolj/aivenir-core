/**
 * Decision Tree Visualization Component
 * Uses React Flow to display end states and paths
 */

"use client";

import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  MarkerType,
  type OnNodeDrag,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { EndStateNode, InitialNode, StepNode, KeyDecisionNode } from "../CustomNode";
import type { Node as ApiNode, Edge as ApiEdge, NodePositionUpdate } from "../types";
import { getLayoutedElements, type LayoutEdge, getProbabilityColor } from "../utils/layout";
import NodeDetailPopover from "../NodeDetailPopover";

export interface DecisionTreeProps {
  nodes: ApiNode[];
  edges: ApiEdge[];
  onNodeClick?: (nodeId: string) => void;
  onPositionsChange?: (positions: NodePositionUpdate[]) => void;
  onNextNodesChange?: (nextNodeIds: string[]) => void;
  layoutDirection?: "TB" | "LR";
  frontierNodeIds?: string[];
  // Demo mode props
  readOnly?: boolean;
  onInteractionBlocked?: () => void;
}

// Node type mapping
const nodeTypes = {
  endState: EndStateNode,
  initial: InitialNode,
  step: StepNode,
  keyDecision: KeyDecisionNode,
};

const EMPTY_FRONTIER: string[] = [];

export default function DecisionTree({
  nodes: apiNodes,
  edges: apiEdges,
  onNodeClick,
  onPositionsChange,
  onNextNodesChange,
  layoutDirection = "TB",
  frontierNodeIds,
  readOnly = false,
  onInteractionBlocked,
}: DecisionTreeProps) {
  const stableFrontierNodeIds = frontierNodeIds ?? EMPTY_FRONTIER;
  const [isClient, setIsClient] = useState(false);

  // Popover state
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [popoverPosition, setPopoverPosition] = useState({ x: 0, y: 0 });
  const [selectedNodeData, setSelectedNodeData] = useState<ApiNode | null>(null);

  // Position changes buffer for debounced saving
  const pendingPositionChanges = useRef<Map<string, { x: number; y: number }>>(new Map());
  const saveTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect(() => {
    setIsClient(true);
  }, []);

  // Find current node (deepest happened node, or initial node)
  const currentNodeId = useMemo(() => {
    const happenedNodes = apiNodes.filter(n => n.reality_status === "happened");

    if (happenedNodes.length === 0) {
      const initialNode = apiNodes.find(n => n.node_type === "initial");
      return initialNode?.id || null;
    }

    const edgeMap = new Map<string, string[]>();
    apiEdges.forEach(e => {
      if (!edgeMap.has(e.source)) edgeMap.set(e.source, []);
      edgeMap.get(e.source)!.push(e.target);
    });

    const deepestNode = happenedNodes.find(node => {
      const children = edgeMap.get(node.id) || [];
      return !children.some(childId =>
        happenedNodes.some(h => h.id === childId)
      );
    });
    return deepestNode?.id || null;
  }, [apiNodes, apiEdges]);

  // Next nodes = frontierNodeIds or pending nodes reachable from currentNodeId
  const nextNodeIds = useMemo(() => {
    if (stableFrontierNodeIds.length > 0) {
      return stableFrontierNodeIds;
    }
    if (!currentNodeId) {
      return [];
    }

    const edgesFromCurrent = apiEdges.filter(e => e.source === currentNodeId);

    const nextIds = edgesFromCurrent
      .map(e => e.target)
      .filter(targetId => {
        const node = apiNodes.find(n => n.id === targetId);
        return node && node.reality_status === "pending";
      });

    return nextIds;
  }, [stableFrontierNodeIds, currentNodeId, apiEdges, apiNodes]);

  // Notify parent when nextNodeIds changes
  useEffect(() => {
    if (onNextNodesChange) {
      onNextNodesChange(nextNodeIds);
    }
  }, [nextNodeIds, onNextNodesChange]);

  // Active edges = from happened nodes to next nodes
  const activeEdgeIds = useMemo(() => {
    const nextSet = new Set(nextNodeIds);
    const happenedNodeIds = new Set(
      apiNodes
        .filter(n => n.reality_status === "happened")
        .map(n => n.id)
    );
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

  // Layout calculation with frontier marking
  const { layoutedNodes, layoutedEdges } = useMemo(() => {
    const { nodes, edges } = getLayoutedElements(
      apiNodes,
      apiEdges,
      layoutDirection
    );
    const frontierSet = new Set(nextNodeIds);

    const nodesWithFrontier = nodes.map(node => {
      const isAutoDetectedEnd = node.data?.metadata?.is_auto_detected_end === true;
      const isFrontier = frontierSet.has(node.id) && !isAutoDetectedEnd;
      return {
        ...node,
        data: {
          ...node.data,
          isFrontier,
        },
      };
    });
    return { layoutedNodes: nodesWithFrontier, layoutedEdges: edges };
  }, [apiNodes, apiEdges, layoutDirection, nextNodeIds]);

  // Edge style configuration
  const createEdgeConfig = useCallback((e: LayoutEdge) => {
    const isActive = activeEdgeIds.has(e.id);
    const isCycleEdge = e.data?.is_cycle_edge === true;

    const strokeColor = isCycleEdge
      ? "#f97316"
      : isActive
        ? "#3b82f6"
        : "#94a3b8";

    return {
      ...e,
      type: "default",
      animated: isActive || isCycleEdge,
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
        strokeDasharray: isCycleEdge ? "5,5" : undefined,
      },
      labelStyle: { fontSize: 12, fill: "#64748b" },
    };
  }, [activeEdgeIds]);

  // React Flow state
  const [nodes, setNodes, onNodesChange] = useNodesState<any>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<any>([]);

  // Update nodes
  useEffect(() => {
    const timestamp = Date.now();
    const newNodes = layoutedNodes.map(node => ({
      ...node,
      data: {
        ...node.data,
        _updateKey: `${node.id}-${node.data.isFrontier}-${timestamp}`,
      },
    }));
    setNodes(() => newNodes);
  }, [layoutedNodes, setNodes]);

  // Update edges
  useEffect(() => {
    const newEdges = layoutedEdges.map(createEdgeConfig);
    setEdges(() => newEdges);
  }, [layoutedEdges, createEdgeConfig, setEdges]);

  // Handle node click - show detail popover
  const handleNodeClick = useCallback(
    (event: React.MouseEvent, node: any) => {
      const originalNode = apiNodes.find(n => n.id === node.id);
      if (originalNode) {
        setSelectedNodeData(originalNode);
        setPopoverPosition({
          x: event.clientX + 10,
          y: event.clientY + 10,
        });
        setPopoverOpen(true);
      }
    },
    [apiNodes]
  );

  // Handle mark reality button click
  const handleMarkReality = useCallback(() => {
    if (!selectedNodeData) return;

    if (readOnly) {
      // In demo mode, block the interaction
      onInteractionBlocked?.();
      setPopoverOpen(false);
      return;
    }

    // Linear mode: verify it's a frontier node
    const isLinearMode = stableFrontierNodeIds.length > 0;
    if (isLinearMode && !stableFrontierNodeIds.includes(selectedNodeData.id)) {
      setPopoverOpen(false);
      return;
    }

    if (onNodeClick) {
      onNodeClick(selectedNodeData.id);
    }
  }, [selectedNodeData, onNodeClick, stableFrontierNodeIds, readOnly, onInteractionBlocked]);

  // Handle node drag - debounced position save
  const handleNodeDragStop: OnNodeDrag = useCallback(
    (event, node) => {
      if (readOnly || !onPositionsChange) return;

      pendingPositionChanges.current.set(node.id, {
        x: node.position.x,
        y: node.position.y,
      });

      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }

      saveTimeoutRef.current = setTimeout(() => {
        const positions: NodePositionUpdate[] = Array.from(
          pendingPositionChanges.current.entries()
        ).map(([nodeId, pos]) => ({
          node_id: nodeId,
          x: pos.x,
          y: pos.y,
        }));

        if (positions.length > 0) {
          onPositionsChange(positions);
          pendingPositionChanges.current.clear();
        }
      }, 500);
    },
    [onPositionsChange, readOnly]
  );

  // Cleanup timer
  useEffect(() => {
    return () => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
    };
  }, []);

  // Get node type for popover display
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

  // Server-side rendering placeholder
  if (!isClient) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-slate-50">
        <div className="text-slate-500">Loading decision tree...</div>
      </div>
    );
  }

  return (
    <div className="w-full h-full" data-testid="decision-tree">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={readOnly ? undefined : onNodesChange}
        onEdgesChange={readOnly ? undefined : onEdgesChange}
        onNodeClick={handleNodeClick}
        onNodeDragStop={readOnly ? undefined : handleNodeDragStop}
        nodeTypes={nodeTypes}
        nodesDraggable={!readOnly}
        nodesConnectable={!readOnly}
        elementsSelectable={!readOnly}
        fitView
        minZoom={0.1}
        maxZoom={2}
        defaultViewport={{ x: 0, y: 0, zoom: 1 }}
        proOptions={{ hideAttribution: true }}
        data-testid="react-flow-canvas"
      >
        <Background color="#e2e8f0" gap={16} />
        <Controls showInteractive={!readOnly} />
        <MiniMap
          nodeColor={(node) => {
            const data = node.data as { realityStatus?: string; metadata?: Record<string, any>; isFrontier?: boolean; probability?: number };
            if (data.realityStatus === "happened") return "#10b981";
            if (data.realityStatus === "excluded") return "#ef4444";
            if (data.isFrontier) return "#3b82f6";
            if (data.metadata?.is_auto_detected_end) return getProbabilityColor(data.probability);
            return "#cbd5e1";
          }}
          maskColor="rgba(0, 0, 0, 0.1)"
        />
      </ReactFlow>

      {/* Node detail popover */}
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
            const isLinearMode = stableFrontierNodeIds.length > 0;
            if (isLinearMode) {
              return stableFrontierNodeIds.includes(selectedNodeData.id);
            }
            return nextNodeIds.includes(selectedNodeData.id);
          })()}
          readOnly={readOnly}
          onInteractionBlocked={onInteractionBlocked}
        />
      )}
    </div>
  );
}
