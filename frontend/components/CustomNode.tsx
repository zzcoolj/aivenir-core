/**
 * Customizing React Flow Node
 :: Different types of support: final, path steps, branch points
 */

import { memo } from "react";
import { useTranslations } from "next-intl";
import { Handle, Position, useNodeId } from "@xyflow/react";
import { getNodeStyle, getProbabilityColor, formatTimeDisplay } from "@/lib/layout";
import { Source } from "@/lib/api";

interface CustomNodeData {
  label: string;
  description?: string;
  probability?: number;
  realityStatus?: "pending" | "happened" | "excluded";
  metadata?: Record<string, any>;
  isFrontier?: boolean;
  isHighlighted?: boolean;
  // Time information
  predictedTime?: string;
  actualTime?: string;
  // Source citation
  sources?: Source[];
}

/**
 :: Time information display component
 */
const TimeDisplay = ({ predictedTime, actualTime }: { predictedTime?: string; actualTime?: string }) => {
  if (!predictedTime && !actualTime) return null;

  return (
    <div className="flex items-center gap-1 text-xs text-slate-500 mt-1">
      {predictedTime && (
        <span title="Projected time">
          {formatTimeDisplay(predictedTime)}
        </span>
      )}
      {actualTime && (
        <span className="text-green-600 font-medium" title="Actual occurrence time">
          {predictedTime && " → "}
          {formatTimeDisplay(actualTime)}
        </span>
      )}
    </div>
  );
};

/**
 :: Source label display component
 */
const SourceBadges = ({ sources }: { sources?: Source[] }) => {
  if (!sources || sources.length === 0) return null;

  // Show only first 2 sources
  const displaySources = sources.slice(0, 2);
  const moreCount = sources.length - 2;

  return (
    <div className="flex items-center gap-1 flex-wrap mt-1">
      {displaySources.map((source, idx) => (
        <a
          key={source.id || idx}
          href={source.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-0.5 px-1.5 py-0.5 bg-blue-50 hover:bg-blue-100 text-blue-700 text-[10px] rounded transition-colors"
          title={source.title}
          onClick={(e) => e.stopPropagation()}
        >
          <span className="text-[8px]">
            {source.sourceType === 'news_api' ? '📰' : '🔍'}
          </span>
          <span className="truncate max-w-[60px]">
            {source.sourceName || 'Link'}
          </span>
        </a>
      ))}
      {moreCount > 0 && (
        <span className="text-[10px] text-slate-400">
          +{moreCount}
        </span>
      )}
    </div>
  );
};

interface CustomNodeProps {
  data: CustomNodeData;
  id?: string;
}

function PendingVerificationBadge({ data }: CustomNodeProps) {
  const t = useTranslations("watcher");
  if (data.realityStatus !== "pending" || data.metadata?.event_semantics !== "kg-coexisting-events-v1" ||
      data.metadata?.watcher_validation?.outcome !== "unknown") return null;
  return <div className="mt-1 rounded bg-amber-100 px-2 py-1 text-xs text-amber-900"
    title={t("pendingVerificationHint")} data-testid="pending-verification-badge">{t("pendingVerification")}</div>;
}

// Custom Comparison Functions to Ensure Rendering Key Data Changes
const areNodePropsEqual = (prevProps: CustomNodeProps, nextProps: CustomNodeProps) => {
  // Check _updateKey Force update
  const prevKey = (prevProps.data as any)._updateKey;
  const nextKey = (nextProps.data as any)._updateKey;
  if (prevKey !== nextKey) {
    return false;
  }
  // Check both old and new field names (reverse compatibility)
  const prevIsKeyDecision = prevProps.data.metadata?.is_key_decision || prevProps.data.metadata?.is_branch_point;
  const nextIsKeyDecision = nextProps.data.metadata?.is_key_decision || nextProps.data.metadata?.is_branch_point;
  return (
    prevProps.data.label === nextProps.data.label &&
    prevProps.data.description === nextProps.data.description &&
    prevProps.data.probability === nextProps.data.probability &&
    prevProps.data.realityStatus === nextProps.data.realityStatus &&
    prevProps.data.isFrontier === nextProps.data.isFrontier &&
    prevProps.data.isHighlighted === nextProps.data.isHighlighted &&
    prevProps.data.predictedTime === nextProps.data.predictedTime &&
    prevProps.data.actualTime === nextProps.data.actualTime &&
    prevProps.data.sources?.length === nextProps.data.sources?.length &&
    prevProps.data.metadata?.watcher_validation?.outcome === nextProps.data.metadata?.watcher_validation?.outcome &&
    prevIsKeyDecision === nextIsKeyDecision
  );
};

// Final node (for final priority model)
export const EndStateNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const probabilityColor = getProbabilityColor(data.probability);
  const isFrontier = data.isFrontier === true;
  const hasTimeOrSources = data.predictedTime || data.actualTime || (data.sources && data.sources.length > 0);

  // Frontier Node uses a blue highlight border, other uses probability-based colours
  let borderColor = style.borderColor;
  let borderWidth = style.borderWidth;
  let backgroundColor = style.backgroundColor;
  let ringClass = "";

  if (isFrontier) {
    // Frontier Node - Blue
    borderColor = "#3b82f6";
    borderWidth = 2;
    backgroundColor = "#eff6ff";
    ringClass = "animate-next-step ring-2 ring-blue-400";
  }

  return (
    <div
      data-testid={`node-end-${nodeId}`}
      className={`px-3 py-2 rounded-lg shadow-md w-[200px] ${ringClass}`}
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
          <span className="text-lg" title="Next">
            👆
          </span>
        )}
        <div className="flex-1">
          <div className="text-xs font-semibold text-slate-500 uppercase mb-1">
            Final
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

      {/* Time information */}
      <TimeDisplay predictedTime={data.predictedTime} actualTime={data.actualTime} />

      {/* Source Tag */}
      <SourceBadges sources={data.sources} />

      {isFrontier && (
        <div className="mt-2 text-xs font-medium text-blue-600">Click to go next</div>
      )}

      {data.realityStatus === "happened" && !hasTimeOrSources && (
        <div className="mt-2 text-xs font-medium text-green-700 bg-green-100 px-2 py-1 rounded">
          Happened
        </div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-2 text-xs font-medium text-red-700 bg-red-100 px-2 py-1 rounded">
          Excluded
        </div>
      )}

      {/* The final node is the end point. No output connection points are required. */}
    </div>
  );
}, areNodePropsEqual);

EndStateNode.displayName = "EndStateNode";

// Initial state node (current status)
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
        backgroundColor: "#eff6ff", // blue-50
        opacity: style.opacity,
        borderLeftColor: "#3b82f6", // blue-500
      }}
    >
      {/* The initial node is only output, not input */}
      <div className="text-xs font-semibold text-blue-600 uppercase mb-1">
        Current status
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

// Path Step Node
export const StepNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const isFrontier = data.isFrontier === true;
  const isHighlighted = data.isHighlighted === true;
  const hasTimeOrSources = data.predictedTime || data.actualTime || (data.sources && data.sources.length > 0);

  // Frontier Node uses a blue highlight border
  const borderColor = isFrontier ? "#3b82f6" : style.borderColor;
  const borderWidth = isFrontier ? 2 : style.borderWidth;
  const backgroundColor = isFrontier ? "#eff6ff" : style.backgroundColor;

  const ringClass = isFrontier
    ? 'animate-next-step ring-2 ring-blue-400'
    : isHighlighted
      ? 'ring-2 ring-amber-400'
      : '';

  return (
    <div
      data-testid={`node-step-${nodeId}`}
      className={`px-2 py-2 rounded-md shadow-sm w-[180px] ${ringClass}`}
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
          <span className="text-lg" title="Next">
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

          {/* Time information */}
          <TimeDisplay predictedTime={data.predictedTime} actualTime={data.actualTime} />

          {/* Source Tag */}
          <SourceBadges sources={data.sources} />
        </div>
      </div>

      {isFrontier && (
        <div className="mt-1 text-xs font-medium text-blue-600">Click to go next</div>
      )}

      {data.realityStatus === "happened" && !hasTimeOrSources && (
        <div className="mt-1 text-xs font-medium text-green-700">Happened</div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-1 text-xs font-medium text-red-700">Excluded</div>
      )}

      <PendingVerificationBadge data={data} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}, areNodePropsEqual);

StepNode.displayName = "StepNode";

// Key decision point nodes
export const KeyDecisionNode = memo(({ data, id }: CustomNodeProps) => {
  const nodeId = useNodeId() || id;
  const style = getNodeStyle(data.realityStatus);
  const isFrontier = data.isFrontier === true;
  const isHighlighted = data.isHighlighted === true;
  const hasTimeOrSources = data.predictedTime || data.actualTime || (data.sources && data.sources.length > 0);

  // Frontier Node uses a blue highlight border
  const borderColor = isFrontier ? "#3b82f6" : style.borderColor;
  const borderWidth = isFrontier ? 2 : style.borderWidth;
  const backgroundColor = isFrontier ? "#eff6ff" : style.backgroundColor;

  const ringClass = isFrontier
    ? 'animate-next-step ring-2 ring-blue-400'
    : isHighlighted
      ? 'ring-2 ring-amber-400'
      : '';

  return (
    <div
      data-testid={`node-key-decision-${nodeId}`}
      className={`px-2 py-2 rounded-md shadow-sm w-[180px] ${ringClass}`}
      style={{
        borderWidth: `${borderWidth}px`,
        borderColor: borderColor,
        backgroundColor: backgroundColor,
        opacity: style.opacity,
      }}
    >
      <Handle type="target" position={Position.Left} />

      <div className="flex items-start gap-2">
        {/* Show the next step above the key decision point. */}
        <div className="flex flex-col gap-0.5">
          {isFrontier && (
            <span className="text-lg leading-none" title="Next">👆</span>
          )}
          <span className="text-lg leading-none" title="Key decision-making points">🎯</span>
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

          {data.probability !== undefined && (
            <div className="text-xs text-slate-500 mt-1">
              Probability: {(data.probability * 100).toFixed(0)}%
            </div>
          )}

          {/* Time information */}
          <TimeDisplay predictedTime={data.predictedTime} actualTime={data.actualTime} />

          {/* Source Tag */}
          <SourceBadges sources={data.sources} />
        </div>
      </div>

      {isFrontier && (
        <div className="mt-1 text-xs font-medium text-blue-600">Click to go next</div>
      )}

      {data.realityStatus === "happened" && !hasTimeOrSources && (
        <div className="mt-1 text-xs font-medium text-green-700">Happened</div>
      )}

      {data.realityStatus === "excluded" && (
        <div className="mt-1 text-xs font-medium text-red-700">Excluded</div>
      )}

      <PendingVerificationBadge data={data} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}, areNodePropsEqual);

KeyDecisionNode.displayName = "KeyDecisionNode";
