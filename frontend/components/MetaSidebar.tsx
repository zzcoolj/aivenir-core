/**
 :: Meta Sidebar Component
 * Unified management of the information area on the right side: version history, LLM statistics, etc.
 :: Support for overall folding/expanding
 */

"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useTranslations } from "next-intl";
import apiClient, {
  GraphVersion,
  VersionTree,
  VersionTreeResponse,
  LLMUsageStats,
  Stakeholder,
} from "@/lib/api";
import MultiverseView from "./MultiverseView";

interface MetaSidebarProps {
  projectId: string;
  currentVersionId?: string;
  onVersionChange: (versionId: string) => void;
  hasSimulation: boolean;
  snapshotContext?: string;
  snapshotStakeholders?: Stakeholder[];
  onRerunClick?: () => void;
  isCollapsed?: boolean;
  onCollapsedChange?: (collapsed: boolean) => void;
  projectReasoningMode?: string; // Project-level reasoning model for backward compatibility with old versions
  onDeleteProjectClick?: () => void; // Open Delete Item Dialogue
  projectName?: string; // Name of the project for hazard area display
}

// Delete confirmation dialogue type
type DeleteTarget = {
  type: "tree";
  treeId: string;
  treeNumber: number;
  versionCount: number;
} | {
  type: "version";
  versionId: string;
  versionLabel: string;
  childrenCount: number;
};

// Phase Name Map
const STAGE_LABELS: Record<string, string> = {
  generate_end_states: "Generate End States",
  generate_paths: "Generate Paths",
  merge_similar_nodes: "Merge Nodes",
  regenerate_from_reality: "Regenerate from Reality",
  unknown: "Unknown",
};

export default function MetaSidebar({
  projectId,
  currentVersionId,
  onVersionChange,
  hasSimulation,
  snapshotContext,
  snapshotStakeholders,
  onRerunClick,
  isCollapsed: controlledIsCollapsed,
  onCollapsedChange,
  projectReasoningMode,
  onDeleteProjectClick,
  projectName,
}: MetaSidebarProps) {
  const t = useTranslations();
  const [internalIsCollapsed, setInternalIsCollapsed] = useState(false);
  const [contextExpanded, setContextExpanded] = useState(false);

  // Eggs: multiple cosmic interfaces
  const [multiverseClickCount, setMultiverseClickCount] = useState(0);
  const [showMultiverse, setShowMultiverse] = useState(false);
  const multiverseTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Delete confirmation dialogue state
  const [deleteTarget, setDeleteTarget] = useState<DeleteTarget | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Version history spread state (widening switch)
  const [isVersionExpanded, setIsVersionExpanded] = useState(false);

  // Support controlled and uncontrolled mode
  const isCollapsed = controlledIsCollapsed ?? internalIsCollapsed;

  const setIsCollapsed = (value: boolean) => {
    setInternalIsCollapsed(value);
    onCollapsedChange?.(value);
  };

  // Version Data Status
  const [versionData, setVersionData] = useState<VersionTreeResponse | null>(null);
  const [versionLoading, setVersionLoading] = useState(true);
  const [versionError, setVersionError] = useState<string | null>(null);

  // LLM Statistics status
  const [llmStats, setLLMStats] = useState<LLMUsageStats | null>(null);
  const [llmLoading, setLLMLoading] = useState(true);
  const [llmError, setLLMError] = useState<string | null>(null);

  // Load Version Data
  const loadVersions = useCallback(async () => {
    try {
      setVersionLoading(true);
      setVersionError(null);
      const data = await apiClient.getVersionTrees(projectId);
      setVersionData(data);
    } catch (err) {
      console.error("Failed to load versions:", err);
      setVersionError(t("versions.loadError"));
    } finally {
      setVersionLoading(false);
    }
  }, [projectId, t]);

  // Load LLM statistics
  const loadLLMStats = useCallback(async () => {
    if (!hasSimulation) {
      setLLMLoading(false);
      return;
    }
    try {
      setLLMLoading(true);
      setLLMError(null);
      const data = await apiClient.getLLMUsage(projectId);
      setLLMStats(data);
    } catch (err: any) {
      console.error("Failed to load LLM usage:", err);
      setLLMError(err.message || "Failed to load LLM usage stats");
    } finally {
      setLLMLoading(false);
    }
  }, [projectId, hasSimulation]);

  useEffect(() => {
    loadVersions();
    loadLLMStats();
  }, [loadVersions, loadLLMStats]);

  // When currentVersionId changes, reload the version data (for example, after marking reality)
  useEffect(() => {
    if (currentVersionId) {
      loadVersions();
    }
  }, [currentVersionId, loadVersions]);

  // Process Version Switches
  const handleVersionClick = async (versionId: string) => {
    if (versionId === currentVersionId) return;

    try {
      await apiClient.checkoutVersion(projectId, versionId);
      onVersionChange(versionId);
      setVersionData((prev) =>
        prev ? { ...prev, current_version_id: versionId } : null
      );
    } catch (err) {
      console.error("Failed to checkout version:", err);
    }
  };

  // Eggs: Five consecutive hits on the version history into multiple universe interfaces
  const handleVersionTitleClick = () => {
    // Clear the timeout before
    if (multiverseTimeoutRef.current) {
      clearTimeout(multiverseTimeoutRef.current);
    }

    const newCount = multiverseClickCount + 1;
    setMultiverseClickCount(newCount);

    if (newCount >= 5) {
      // Trigger the egg!
      setShowMultiverse(true);
      setMultiverseClickCount(0);
    } else {
      // Reset without clicking in 3 seconds
      multiverseTimeoutRef.current = setTimeout(() => {
        setMultiverseClickCount(0);
      }, 3000);
    }
  };

  // Calculates the number of sub-versions of the version (regression)
  const countChildren = (versionId: string, allVersions: GraphVersion[]): number => {
    const directChildren = allVersions.filter(v => v.parent_version_id === versionId);
    let count = directChildren.length;
    for (const child of directChildren) {
      count += countChildren(child.id, allVersions);
    }
    return count;
  };

  // Process deletion confirmation
  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;

    setIsDeleting(true);
    try {
      if (deleteTarget.type === "tree") {
        const result = await apiClient.deleteVersionTree(projectId, deleteTarget.treeId);
        if (result.new_current_version_id) {
          onVersionChange(result.new_current_version_id);
        } else if (!result.new_current_version_id && versionData?.trees.length === 1) {
          // Removed the only push tree and returned to unsimulated status.
          onVersionChange("");
        }
      } else {
        const result = await apiClient.deleteVersion(projectId, deleteTarget.versionId);
        if (result.new_current_version_id) {
          onVersionChange(result.new_current_version_id);
        }
      }
      // Reload Version Data
      await loadVersions();
    } catch (err) {
      console.error("Failed to delete:", err);
    } finally {
      setIsDeleting(false);
      setDeleteTarget(null);
    }
  };

  // Request deletion of a version tree
  const requestDeleteTree = (tree: VersionTree, e: React.MouseEvent) => {
    e.stopPropagation();
    setDeleteTarget({
      type: "tree",
      treeId: tree.tree_id,
      treeNumber: tree.tree_number,
      versionCount: tree.versions.length,
    });
  };

  // Request to delete version
  const requestDeleteVersion = (version: GraphVersion, allVersions: GraphVersion[], e: React.MouseEvent) => {
    e.stopPropagation();
    const childrenCount = countChildren(version.id, allVersions);
    setDeleteTarget({
      type: "version",
      versionId: version.id,
      versionLabel: version.label || `v${version.version_number}`,
      childrenCount,
    });
  };

  // Fetch display labels for regenerate mode
  const getRegenerateLabel = (version: GraphVersion): string => {
    try {
      const meta = JSON.parse(version.version_metadata || "{}");
      const mode = meta.mode;
      switch (mode) {
        case "probability": return t("versions.regenerateProbability");
        case "paths": return t("versions.regeneratePaths");
        case "full": return t("versions.regenerateFull");
        default: return t("versions.regenerated");
      }
    } catch {
      return t("versions.regenerated");
    }
  };

  // Get the reasoning mode of the extrapolation tree
  const getTreeReasoningMode = (tree: VersionTree): string | null => {
    // Get Logic Modes from the first version of a tree
    // All versions of the same tree share the same reasoning pattern.
    if (tree.versions.length === 0) {
      return projectReasoningMode || null;
    }

    try {
      const firstVersion = tree.versions[0];
      const meta = JSON.parse(firstVersion.version_metadata || "{}");

      // Priority 1: Use version metadata if present (most accurate)
      if (meta.reasoning_mode) {
        return meta.reasoning_mode;
      }

      // Priority 2: Fallback to historical default for legacy simulations
      // All pre-Stage 6.0 simulations used end_state_first
      // Note: Do not use projectReasoningMode as a refund, because the project mode represents
      // "The default mode of the current new rollover," not "History."
      return "end_state_first";
    } catch {
      // JSON Parsing failed, using the historical default value.
      return "end_state_first";
    }
  };

  // Rendering version tree nodes
  const renderVersionNode = (
    version: GraphVersion,
    allVersions: GraphVersion[],
    depth: number = 0
  ) => {
    const isCurrent = version.id === (currentVersionId || versionData?.current_version_id);
    const children = allVersions.filter((v) => v.parent_version_id === version.id);

    return (
      <div key={version.id} className="relative group/version">
        <div className="flex items-center">
          <button
            onClick={() => handleVersionClick(version.id)}
            className={`
              flex-1 text-left px-3 py-2 rounded-md text-sm transition-colors
              flex items-center gap-2
              ${
                isCurrent
                  ? "bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300"
                  : "hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300"
              }
            `}
            style={{ paddingLeft: `${12 + depth * 16}px` }}
          >
            <span
              className={`
              w-2 h-2 rounded-full flex-shrink-0
              ${isCurrent ? "bg-blue-500" : "bg-slate-400 dark:bg-slate-500"}
            `}
            />

            <div className="flex-1 min-w-0">
              {/* First row: Version number + type label */}
              <div className="flex items-center gap-2">
                <span className="font-medium">v{version.version_number}</span>
                {version.source === "mark_reality" && (
                  <span className="text-xs px-1.5 py-0.5 bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-300 rounded">
                    {t("versions.markedReality")}
                  </span>
                )}
                {version.source === "restructure" && (
                  <span className="text-xs px-1.5 py-0.5 bg-purple-100 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300 rounded">
                    {t("versions.restructured")}
                  </span>
                )}
                {version.source === "regenerate" && (
                  <span className="text-xs px-1.5 py-0.5 bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 rounded">
                    {getRegenerateLabel(version)}
                  </span>
                )}
              </div>
              {/* Second line: Only mark_reality shows the name of the marked node. */}
              {version.source === "mark_reality" && version.label && (
                <div className="text-xs text-green-600 dark:text-green-400 mt-0.5 truncate" title={version.label.replace(/^(?:Reality marked|标记现实): /, "")}>
                  └ {version.label.replace(/^(?:Reality marked|标记现实): /, "")}
                </div>
              )}
              {/* Third line: Time stamp */}
              <div className="text-xs text-slate-500 dark:text-slate-400">
                {new Date(version.created_at).toLocaleString()}
              </div>
            </div>

            {isCurrent && (
              <span className="text-xs text-blue-600 dark:text-blue-400 flex-shrink-0">
                {t("versions.current")}
              </span>
            )}
          </button>

          {/* Delete button - Suspend display when non-current version */}
          {!isCurrent && (
            <button
              onClick={(e) => requestDeleteVersion(version, allVersions, e)}
              className="p-1 rounded opacity-0 group-hover/version:opacity-100 hover:bg-red-100 dark:hover:bg-red-900/30 text-slate-400 hover:text-red-500 dark:hover:text-red-400 transition-all"
              title={t("versions.delete")}
            >
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
              </svg>
            </button>
          )}
        </div>

        {children.length > 0 && (
          <div className="relative">
            <div
              className="absolute left-5 top-0 bottom-0 w-px bg-slate-200 dark:bg-slate-700"
              style={{ marginLeft: `${depth * 16}px` }}
            />
            {children.map((child) => renderVersionNode(child, allVersions, depth + 1))}
          </div>
        )}
      </div>
    );
  };

  // Rendering version tree
  const renderTree = (tree: VersionTree) => {
    const rootVersions = tree.versions.filter((v) => !v.parent_version_id);
    // Check if the current version is in this tree
    const currentInTree = tree.versions.some(v => v.id === (currentVersionId || versionData?.current_version_id));

    return (
      <div key={tree.tree_id} className="mb-4 group/tree">
        <div className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-slate-600 dark:text-slate-400">
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"
            />
          </svg>
          <span className="flex-1 flex items-center gap-2">
            <span>{t("versions.simulation")} #{tree.tree_number}</span>
            {(() => {
              const mode = getTreeReasoningMode(tree);
              if (mode === "linear") {
                return (
                  <span className="text-xs px-1.5 py-0.5 bg-orange-100 dark:bg-orange-900/30 text-orange-700 dark:text-orange-300 rounded">
                    {t("versions.linearMode")}
                  </span>
                );
              } else if (mode === "end_state_first") {
                return (
                  <span className="text-xs px-1.5 py-0.5 bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-300 rounded">
                    {t("versions.endStateFirstMode")}
                  </span>
                );
              }
              return null;
            })()}
          </span>
          {/* Delete the slide tree button - Suspend display when not current tree */}
          {!currentInTree && (
            <button
              onClick={(e) => requestDeleteTree(tree, e)}
              className="p-1 rounded opacity-0 group-hover/tree:opacity-100 hover:bg-red-100 dark:hover:bg-red-900/30 text-slate-400 hover:text-red-500 dark:hover:text-red-400 transition-all"
              title={t("versions.deleteTree")}
            >
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
              </svg>
            </button>
          )}
        </div>

        <div className="space-y-1">
          {rootVersions.map((version) => renderVersionNode(version, tree.versions))}
        </div>
      </div>
    );
  };

  const formatNumber = (n: number) => n.toLocaleString();

  // Collapse Status
  if (isCollapsed) {
    return (
      <div className="w-12 bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 flex flex-col items-center py-4">
        <button
          onClick={() => setIsCollapsed(false)}
          className="p-2 rounded-md hover:bg-slate-100 dark:hover:bg-slate-700"
          title={t("metaSidebar.expand")}
        >
          <svg
            className="w-5 h-5 text-slate-600 dark:text-slate-400"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M15 19l-7-7 7-7"
            />
          </svg>
        </button>
      </div>
    );
  }

  return (
    <div className={`${isVersionExpanded ? "w-[420px]" : "w-72"} bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 flex flex-col transition-all duration-300`}>
      {/* Title Bar */}
      <div className="flex items-center justify-between px-4 py-3">
        <h3 className="font-semibold text-slate-900 dark:text-white">
          {t("metaSidebar.title")}
        </h3>
        <button
          onClick={() => setIsCollapsed(true)}
          className="p-1 rounded hover:bg-slate-100 dark:hover:bg-slate-700"
          title={t("metaSidebar.collapse")}
        >
          <svg
            className="w-4 h-4 text-slate-500"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M9 5l7 7-7 7"
            />
          </svg>
        </button>
      </div>

      {/* Content Area - Scrollable */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {/* Version of the history card */}
        <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3">
          <div className="flex items-center justify-between mb-3">
            <h4
              onClick={handleVersionTitleClick}
              className="text-sm font-medium text-slate-900 dark:text-white flex items-center gap-2 cursor-pointer select-none hover:text-purple-600 dark:hover:text-purple-400 transition-colors"
            >
              <svg className="w-4 h-4 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                />
              </svg>
              {t("versions.title")}
              {/* Egg tip: Show the click progress */}
              {multiverseClickCount > 0 && multiverseClickCount < 5 && (
                <span className="ml-2 text-purple-500 dark:text-purple-400 easter-egg-hint">
                  {"●".repeat(multiverseClickCount)}
                  <span className="text-purple-300 dark:text-purple-600">
                    {"○".repeat(5 - multiverseClickCount)}
                  </span>
                </span>
              )}
            </h4>
            {/* Expand/Shrink buttons */}
            {versionData && versionData.trees.length > 0 && (
              <button
                onClick={() => setIsVersionExpanded(!isVersionExpanded)}
                className={`p-1 rounded hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors ${isVersionExpanded ? "text-blue-500 hover:text-blue-600" : "text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"}`}
                title={isVersionExpanded ? t("versions.collapseFull") : t("versions.expandFull")}
              >
                <svg className={`w-4 h-4 transition-transform ${isVersionExpanded ? "rotate-180" : ""}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
                </svg>
              </button>
            )}
          </div>

          {versionLoading ? (
            <div className="flex items-center justify-center py-4">
              <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-blue-500" />
            </div>
          ) : versionError ? (
            <div className="text-center py-4 text-red-500 dark:text-red-400 text-sm">
              {versionError}
              <button
                onClick={loadVersions}
                className="block mx-auto mt-2 text-blue-500 hover:underline"
              >
                {t("common.retry")}
              </button>
            </div>
          ) : !versionData || versionData.trees.length === 0 ? (
            <div className="text-center py-2 text-slate-500 dark:text-slate-400 text-sm">
              {t("versions.empty")}
            </div>
          ) : (
            versionData.trees.map(renderTree)
          )}
        </div>

        {/* Project snapshot card */}
        {hasSimulation && (snapshotContext || (snapshotStakeholders && snapshotStakeholders.length > 0)) && (
          <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3">
            <h4 className="text-sm font-medium text-slate-900 dark:text-white flex items-center gap-2 mb-3">
              <svg className="w-4 h-4 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                />
              </svg>
              {t("projectSnapshot.title")}
            </h4>

            <div className="space-y-3">
              {/* Context Background */}
              {snapshotContext && (
                <div>
                  <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                    {t("projectSnapshot.context")}
                  </div>
                  <div className="text-sm text-slate-700 dark:text-slate-300 bg-slate-50 dark:bg-slate-700/50 rounded p-2">
                    {contextExpanded || snapshotContext.length <= 100 ? (
                      <span>{snapshotContext}</span>
                    ) : (
                      <span>{snapshotContext.slice(0, 100)}...</span>
                    )}
                    {snapshotContext.length > 100 && (
                      <button
                        onClick={() => setContextExpanded(!contextExpanded)}
                        className="block mt-1 text-xs text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300"
                      >
                        {contextExpanded ? t("projectSnapshot.showLess") : t("projectSnapshot.showMore")}
                      </button>
                    )}
                  </div>
                </div>
              )}

              {/* Stakesholders Stakeholders */}
              {snapshotStakeholders && snapshotStakeholders.length > 0 && (
                <div>
                  <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                    {t("projectSnapshot.stakeholders")} ({snapshotStakeholders.length})
                  </div>
                  <div className="space-y-1">
                    {snapshotStakeholders.map((sh, index) => (
                      <div
                        key={sh.id || index}
                        className="flex items-center justify-between p-2 bg-slate-50 dark:bg-slate-700/50 rounded text-xs"
                      >
                        <span className="font-medium text-slate-800 dark:text-slate-200 truncate flex-1 mr-2">
                          {sh.name}
                        </span>
                        <div className="flex items-center gap-1 text-slate-500 dark:text-slate-400 flex-shrink-0">
                          <span title={t("newProject.leverage")} className="text-blue-600 dark:text-blue-400">{sh.leverage}</span>
                          <span>/</span>
                          <span title={t("newProject.resistance")} className="text-red-600 dark:text-red-400">{sh.resistance}</span>
                          <span>/</span>
                          <span title={t("newProject.relationship")} className="text-green-600 dark:text-green-400">{sh.relationship}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Modify Hint */}
              <div className="text-xs text-slate-500 dark:text-slate-400 pt-1 border-t border-slate-100 dark:border-slate-700">
                <span>{t("projectSnapshot.editHint")} </span>
                {onRerunClick ? (
                  <button
                    onClick={onRerunClick}
                    className="text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 underline"
                  >
                    {t("projectSnapshot.rerunLink")}
                  </button>
                ) : (
                  <span className="text-blue-500 dark:text-blue-400">
                    {t("projectSnapshot.rerunLink")}
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {/* LLM Statistics card */}
        {hasSimulation && (
          <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3">
            <h4 className="text-sm font-medium text-slate-900 dark:text-white flex items-center gap-2 mb-3">
              <svg className="w-4 h-4 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"
                />
              </svg>
              {t("llmUsage.title")}
            </h4>

            {llmLoading ? (
              <div className="flex items-center justify-center py-4">
                <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-blue-500" />
              </div>
            ) : llmError ? (
              <div className="text-center py-4 text-red-500 dark:text-red-400 text-sm">
                {llmError}
                <button
                  onClick={loadLLMStats}
                  className="block mx-auto mt-2 text-blue-500 hover:underline"
                >
                  {t("common.retry")}
                </button>
              </div>
            ) : llmStats && llmStats.total_calls > 0 ? (
              <div className="space-y-3">
                {/* Total statistics - compact version */}
                <div className="grid grid-cols-3 gap-2">
                  <div className="bg-blue-50 dark:bg-blue-900/20 rounded-lg p-2 text-center">
                    <div className="text-lg font-bold text-blue-600 dark:text-blue-400">
                      {formatNumber(llmStats.total_calls)}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-400">
                      {t("llmUsage.totalCalls")}
                    </div>
                  </div>
                  <div className="bg-green-50 dark:bg-green-900/20 rounded-lg p-2 text-center">
                    <div className="text-lg font-bold text-green-600 dark:text-green-400">
                      {formatNumber(llmStats.total_input_tokens)}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-400">
                      {t("llmUsage.inputTokens")}
                    </div>
                  </div>
                  <div className="bg-purple-50 dark:bg-purple-900/20 rounded-lg p-2 text-center">
                    <div className="text-lg font-bold text-purple-600 dark:text-purple-400">
                      {formatNumber(llmStats.total_output_tokens)}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-400">
                      {t("llmUsage.outputTokens")}
                    </div>
                  </div>
                </div>

                {/* Statistical analysis by model */}
                {Object.keys(llmStats.by_model).length > 0 && (
                  <div>
                    <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-2">
                      {t("llmUsage.byModel")}
                    </div>
                    <div className="space-y-1">
                      {Object.entries(llmStats.by_model).map(([model, data]) => (
                        <div
                          key={model}
                          className="flex items-center justify-between p-2 bg-slate-50 dark:bg-slate-700/50 rounded text-xs"
                        >
                          <span className="font-medium text-slate-800 dark:text-slate-200 truncate">
                            {model}
                          </span>
                          <span className="text-slate-600 dark:text-slate-400 flex-shrink-0 ml-2">
                            {data.calls} {t("llmUsage.calls")}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Statistical analysis by stage */}
                {Object.keys(llmStats.by_stage).length > 0 && (
                  <div>
                    <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-2">
                      {t("llmUsage.byStage")}
                    </div>
                    <div className="space-y-1">
                      {Object.entries(llmStats.by_stage).map(([stage, data]) => (
                        <div
                          key={stage}
                          className="flex items-center justify-between p-2 bg-slate-50 dark:bg-slate-700/50 rounded text-xs"
                        >
                          <span className="font-medium text-slate-800 dark:text-slate-200 truncate">
                            {STAGE_LABELS[stage] || stage}
                          </span>
                          <span className="text-slate-600 dark:text-slate-400 flex-shrink-0 ml-2">
                            {data.calls} {t("llmUsage.calls")}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-2 text-slate-500 dark:text-slate-400 text-sm">
                {t("llmUsage.noData")}
              </div>
            )}
          </div>
        )}

        {/* Dangerous area - Delete item */}
        {onDeleteProjectClick && (
          <div className="border border-red-200 dark:border-red-900/50 rounded-lg p-3 bg-red-50/50 dark:bg-red-900/10">
            <h4 className="text-sm font-medium text-red-700 dark:text-red-400 flex items-center gap-2 mb-3">
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                />
              </svg>
              {t("dangerZone.title")}
            </h4>

            <button
              onClick={onDeleteProjectClick}
              className="w-full px-3 py-2 text-sm font-medium text-red-700 dark:text-red-400 bg-white dark:bg-slate-800 border border-red-300 dark:border-red-800 rounded-md hover:bg-red-100 dark:hover:bg-red-900/30 transition-colors"
            >
              {t("dangerZone.deleteProject")}
              {projectName && (
                <span className="font-normal"> "{projectName}"</span>
              )}
            </button>

            <p className="mt-2 text-xs text-red-600/70 dark:text-red-400/70">
              {t("dangerZone.deleteWarning")}
            </p>
          </div>
        )}
      </div>

      {/* Multi-Cosmos egg interface */}
      {showMultiverse && versionData && (
        <MultiverseView
          versions={versionData.trees.flatMap(tree => tree.versions)}
          projectId={projectId}
          currentVersionId={currentVersionId || versionData.current_version_id}
          onClose={() => setShowMultiverse(false)}
        />
      )}

      {/* Delete confirmation dialogue */}
      {deleteTarget && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-white dark:bg-slate-800 rounded-lg shadow-xl max-w-md w-full mx-4 overflow-hidden">
            {/* Title */}
            <div className="flex items-center gap-3 px-6 py-4 border-b border-slate-200 dark:border-slate-700">
              <div className="w-10 h-10 rounded-full bg-red-100 dark:bg-red-900/30 flex items-center justify-center">
                <svg className="w-5 h-5 text-red-600 dark:text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
              </div>
              <h3 className="text-lg font-semibold text-slate-900 dark:text-white">
                {t("versions.confirmDelete")}
              </h3>
            </div>

            {/* Content */}
            <div className="px-6 py-4">
              <p className="text-slate-700 dark:text-slate-300">
                {deleteTarget.type === "tree" ? (
                  <>
                    {t("versions.confirmDeleteTree", {
                      treeNumber: deleteTarget.treeNumber,
                      count: deleteTarget.versionCount
                    })}
                  </>
                ) : (
                  <>
                    {deleteTarget.childrenCount > 0
                      ? t("versions.confirmDeleteBranch", {
                          label: deleteTarget.versionLabel,
                          count: deleteTarget.childrenCount + 1
                        })
                      : t("versions.confirmDeleteVersion", {
                          label: deleteTarget.versionLabel
                        })
                    }
                  </>
                )}
              </p>
              <p className="mt-2 text-sm text-red-600 dark:text-red-400">
                {t("versions.deleteWarning")}
              </p>
            </div>

            {/* button */}
            <div className="flex justify-end gap-3 px-6 py-4 bg-slate-50 dark:bg-slate-900/50">
              <button
                onClick={() => setDeleteTarget(null)}
                disabled={isDeleting}
                className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-700 border border-slate-300 dark:border-slate-600 rounded-md hover:bg-slate-50 dark:hover:bg-slate-600 transition-colors disabled:opacity-50"
              >
                {t("common.cancel")}
              </button>
              <button
                onClick={handleDeleteConfirm}
                disabled={isDeleting}
                className="px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-md transition-colors disabled:opacity-50 flex items-center gap-2"
              >
                {isDeleting && (
                  <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white" />
                )}
                {t("versions.deleteButton")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
