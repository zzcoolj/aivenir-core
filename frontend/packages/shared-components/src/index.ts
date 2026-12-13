/**
 * @aivenir/shared-components
 * Shared React components for Aivenir products
 */

// Types
export type {
  Node,
  Edge,
  EndState,
  NodePositionUpdate,
} from "./types";

// Decision Tree
export { default as DecisionTree } from "./DecisionTree";
export type { DecisionTreeProps } from "./DecisionTree";

// Custom Nodes
export {
  EndStateNode,
  InitialNode,
  StepNode,
  KeyDecisionNode,
} from "./CustomNode";
export type { CustomNodeData } from "./CustomNode";

// Node Detail Popover
export { default as NodeDetailPopover } from "./NodeDetailPopover";
export type { NodeDetailPopoverProps } from "./NodeDetailPopover";

// Layout utilities
export {
  getLayoutedElements,
  getNodeStyle,
  getProbabilityColor,
} from "./utils/layout";
export type { LayoutNode, LayoutEdge } from "./utils/layout";
