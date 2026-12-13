/**
 * Custom React Flow nodes
 * Supports different types: end state, path step, branch point
 */

"use client";

import { memo } from "react";
import { Handle, Position, useNodeId } from "@xyflow/react";
import { getNodeStyle, getProbabilityColor } from "../utils/layout";

export interface CustomNodeData {
  label: string;
  description?: string;
  probability?: number;
  realityStatus?: "pending" | "happened" | "excluded";
  metadata?: Record<string, any>;
  isFrontier?: boolean;
}

interface CustomNodeProps {
  data: CustomNodeData;
  id?: string;
}

// Custom comparison function to ensure re-render when isFrontier changes
const areNodePropsEqual = (prevProps: CustomNodeProps, nextProps: CustomNodeProps) => {
  const prevKey = (prevProps.data as any)._updateKey;
  const nextKey = (nextProps.data as any)._updateKey;
  if (prevKey !== nextKey) {
    return false;
  }
  const prevIsKeyDecision = prevProps.data.metadata?.is_key_decision || prevProps.data.metadata?.is_branch_point;
  const nextIsKeyDecision = nextProps.data.metadata?.is_key_decision || nextProps.data.metadata?.is_branch_point;
  const prevIsAutoDetectedEnd = prevProps.data.metadata?.is_auto_detected_end;
  const nextIsAutoDetectedEnd = nextProps.data.metadata?.is_auto_detected_end;
  return (
    prevProps.data.label === nextProps.data.label &&
    prevProps.data.description === nextProps.data.description &&
    prevProps.data.probability === nextProps.data.probability &&
    prevProps.data.realityStatus === nextProps.data.realityStatus &&
    prevProps.data.isFrontier === nextProps.data.isFrontier &&
    prevIsKeyDecision === nextIsKeyDecision &&
    prevIsAutoDetectedEnd === nextIsAutoDetectedEnd
  );
};

// End state node
export const EndStateNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const probabilityColor = getProbabilityColor(data.probability);
  const isFrontier = data.isFrontier === true;
  const isAutoDetectedEnd = data.metadata?.is_auto_detected_end === true;

  let borderColor = style.borderColor;
  let borderWidth = style.borderWidth;
  let backgroundColor = style.backgroundColor;
  let ringClass = "";

  if (isFrontier) {
    borderColor = "#3b82f6";
    borderWidth = 2;
    backgroundColor = "#eff6ff";
    ringClass = "animate-next-step ring-2 ring-blue-400";
  } else if (isAutoDetectedEnd) {
    borderColor = probabilityColor;
    borderWidth = 2;
  }

  return (
    <div
      data-testid={`node-end-${nodeId}`}
      className={`px-3 py-2 rounded-lg shadow-md w-[180px] ${ringClass}`}
      style={{
        borderWidth: `${borderWidth}px`,
        borderColor: borderColor,
        backgroundColor: backgroundColor,
        opacity: style.opacity,
      }}
    >
      <Handle type="target" position={Position.Left} />

      <div className="flex items-start gap-2">
        {isFrontier && (
          <span className="text-lg" title="Next step">
            👆
          </span>
        )}
        {isAutoDetectedEnd && !isFrontier && (
          <span className="text-lg" title="Detected end state">
            🎯
          </span>
        )}
        <div className="flex-1">
          <div className="text-xs font-semibold text-slate-500 uppercase mb-1">
            {isAutoDetectedEnd ? "Detected End" : "End State"}
          </div>

          <div className="text-sm font-bold text-slate-900 mb-1">{data.label}</div>
        </div>
      </div>

      {data.description && (
        <div className="text-xs text-slate-600 mb-2 line-clamp-2">
          {data.description}
        </div>
      )}

      {data.probability !== undefined && (
        <div className="flex items-center gap-2">
          <div className="text-xs text-slate-500">Probability:</div>
          <div
            className="text-sm font-bold"
            style={{ color: probabilityColor }}
          >
            {(data.probability * 100).toFixed(1)}%
          </div>
        </div>
      )}

      {isFrontier && (
        <div className="mt-2 text-xs font-medium text-blue-600">Click for next step</div>
      )}

      {data.realityStatus === "happened" && (
        <div className="mt-2 text-xs font-medium text-green-700 bg-green-100 px-2 py-1 rounded">
          ✓ Happened
        </div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-2 text-xs font-medium text-red-700 bg-red-100 px-2 py-1 rounded">
          ✗ Excluded
        </div>
      )}
    </div>
  );
}, areNodePropsEqual);

EndStateNode.displayName = "EndStateNode";

// Initial state node
export const InitialNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);

  return (
    <div
      data-testid={`node-initial-${nodeId}`}
      className="px-3 py-2 rounded-lg shadow-md w-[150px] border-l-4"
      style={{
        borderWidth: `${style.borderWidth}px`,
        borderColor: style.borderColor,
        backgroundColor: "#eff6ff",
        opacity: style.opacity,
        borderLeftColor: "#3b82f6",
      }}
    >
      <div className="text-xs font-semibold text-blue-600 uppercase mb-1">
        Current State
      </div>

      <div className="text-sm font-bold text-slate-900 mb-1">{data.label}</div>

      {data.description && (
        <div className="text-xs text-slate-600 line-clamp-2">
          {data.description}
        </div>
      )}

      <Handle type="source" position={Position.Right} />
    </div>
  );
}, areNodePropsEqual);

InitialNode.displayName = "InitialNode";

// Path step node
export const StepNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const isFrontier = data.isFrontier === true;

  const borderColor = isFrontier ? "#3b82f6" : style.borderColor;
  const borderWidth = isFrontier ? 2 : style.borderWidth;
  const backgroundColor = isFrontier ? "#eff6ff" : style.backgroundColor;

  return (
    <div
      data-testid={`node-step-${nodeId}`}
      className={`px-2 py-2 rounded-md shadow-sm w-[160px] ${isFrontier ? 'animate-next-step ring-2 ring-blue-400' : ''}`}
      style={{
        borderWidth: `${borderWidth}px`,
        borderColor: borderColor,
        backgroundColor: backgroundColor,
        opacity: style.opacity,
      }}
    >
      <Handle type="target" position={Position.Left} />

      <div className="flex items-start gap-2">
        {isFrontier && (
          <span className="text-lg" title="Next step">
            👆
          </span>
        )}
        <div className="flex-1">
          <div className="text-sm font-semibold text-slate-900 leading-tight">
            {data.label}
          </div>

          {data.description && (
            <div className="text-xs text-slate-600 mt-1 line-clamp-2">
              {data.description}
            </div>
          )}

          {data.probability !== undefined && (
            <div className="text-xs text-slate-500 mt-1">
              Probability: {(data.probability * 100).toFixed(0)}%
            </div>
          )}
        </div>
      </div>

      {isFrontier && (
        <div className="mt-1 text-xs font-medium text-blue-600">Click for next step</div>
      )}

      {data.realityStatus === "happened" && (
        <div className="mt-1 text-xs font-medium text-green-700">✓ Happened</div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-1 text-xs font-medium text-red-700">✗ Excluded</div>
      )}

      <Handle type="source" position={Position.Right} />
    </div>
  );
}, areNodePropsEqual);

StepNode.displayName = "StepNode";

// Key decision point node
export const KeyDecisionNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const isFrontier = data.isFrontier === true;

  const borderColor = isFrontier ? "#3b82f6" : style.borderColor;
  const borderWidth = isFrontier ? 2 : style.borderWidth;
  const backgroundColor = isFrontier ? "#eff6ff" : style.backgroundColor;

  return (
    <div
      data-testid={`node-key-decision-${nodeId}`}
      className={`px-2 py-2 rounded-md shadow-sm w-[160px] ${isFrontier ? 'animate-next-step ring-2 ring-blue-400' : ''}`}
      style={{
        borderWidth: `${borderWidth}px`,
        borderColor: borderColor,
        backgroundColor: backgroundColor,
        opacity: style.opacity,
      }}
    >
      <Handle type="target" position={Position.Left} />

      <div className="flex items-start gap-2">
        <div className="flex flex-col gap-0.5">
          {isFrontier && (
            <span className="text-lg leading-none" title="Next step">👆</span>
          )}
          <span className="text-lg leading-none" title="Key decision point">🎯</span>
        </div>
        <div className="flex-1">
          <div className="text-sm font-semibold text-slate-900 leading-tight">
            {data.label}
          </div>

          {data.description && (
            <div className="text-xs text-slate-600 mt-1 line-clamp-2">
              {data.description}
            </div>
          )}
        </div>
      </div>

      {isFrontier && (
        <div className="mt-1 text-xs font-medium text-blue-600">Click for next step</div>
      )}

      {data.realityStatus === "happened" && (
        <div className="mt-1 text-xs font-medium text-green-700">✓ Happened</div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-1 text-xs font-medium text-red-700">✗ Excluded</div>
      )}

      <Handle type="source" position={Position.Right} />
    </div>
  );
}, areNodePropsEqual);

KeyDecisionNode.displayName = "KeyDecisionNode";
