/**
 * Project details page
 :: Show decision tree and terminal dashboards to support nodes tagging reality and regeneration
 */

"use client";

import { use, useEffect, useState, useCallback, useMemo, useRef } from "react";
import { useRouter } from "@/i18n/routing";
import { useTranslations } from "next-intl";
import apiClient, {
  Project,
  EndState,
  Node,
  Edge,
  SimulationStatus,
  MarkRealityRequest,
  Stakeholder,
  NodePositionUpdate,
  LinearStatusResponse,
  MarkRealityResponse,
} from "@/lib/api";
import ResearchGoal from "@/components/linear/ResearchGoal";
import { InitializationKnowledgeGraph } from "@/components/linear/KnowledgeGraphViewer";
import DecisionTree, { TreeLayoutInfo } from "@/components/DecisionTree";
import EndStateDashboard from "@/components/EndStateDashboard";
import MarkRealityDialog from "@/components/MarkRealityDialog";
import RegenerateOptionsDialog, { RegenerateMode } from "@/components/RegenerateOptionsDialog";
import MetaSidebar from "@/components/MetaSidebar";
import ConfirmDialog from "@/components/ConfirmDialog";
import DeleteProjectDialog from "@/components/DeleteProjectDialog";
import FullScreenLoader, { LoadingStage } from "@/components/FullScreenLoader";
import ExpandableText from "@/components/ExpandableText";
import LinearControlPanel from "@/components/LinearControlPanel";
import RealityWatcherPanel from "@/components/RealityWatcherPanel";
import SuggestionPanel from "@/components/SuggestionPanel";
import ForecastPanel from "@/components/ForecastPanel";
import TimeMachineStepTimeline from "@/components/TimeMachineStepTimeline";

// Full-screen loading phase definition
const SIMULATION_STAGES: LoadingStage[] = [
  { key: "simulating", labelKey: "fullScreenLoader.runningSimulation" },
];

const REGENERATE_STAGES: LoadingStage[] = [
  { key: "regenerating", labelKey: "fullScreenLoader.regenerating" },
];

const MARK_REALITY_STAGES: LoadingStage[] = [
  { key: "marking", labelKey: "fullScreenLoader.markingReality" },
];

interface PageProps {
  params: Promise<{ id: string }>;
}

export default function ProjectPage(props: PageProps) {
  const params = use(props.params);
  const projectId = params.id;
  const router = useRouter();
  const t = useTranslations();

  const [project, setProject] = useState<Project | null>(null);
  const [endStates, setEndStates] = useState<EndState[]>([]);
  const [nodes, setNodes] = useState<Node[]>([]);
  const [currentKnowledgeGraph,setCurrentKnowledgeGraph]=useState<unknown>(null);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [status, setStatus] = useState<SimulationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [layoutError, setLayoutError] = useState<string | null>(null);
  const [simulating, setSimulating] = useState(false);
  const [regenerating, setRegenerating] = useState(false);

  // Mark Realism Dialogue Status
  const [markRealityDialogOpen, setMarkRealityDialogOpen] = useState(false);
  const [selectedNode, setSelectedNode] = useState<Node | null>(null);

  // Version Management Status
  const [currentVersionId, setCurrentVersionId] = useState<string | undefined>(undefined);
  const [latestVersionId, setLatestVersionId] = useState<string | undefined>(undefined);  // Updated version of the project

  // Final dashboard folding status
  const [endStateDashboardCollapsed, setEndStateDashboardCollapsed] = useState(false);
  // MetaSidebar Folded state
  const [metaSidebarCollapsed, setMetaSidebarCollapsed] = useState(false);

  // Confirm Dialog Status
  const [rerunConfirmOpen, setRerunConfirmOpen] = useState(false);

  // Forecast status of the update dialogue box
  const [regenerateDialogOpen, setRegenerateDialogOpen] = useState(false);
  const [excludedNodesCount, setExcludedNodesCount] = useState(0);

  // Remove Item Dialogue Status
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);

  // Project snapshot status (for display of information bar)
  const [snapshotContext, setSnapshotContext] = useState<string | undefined>();
  const [snapshotStakeholders, setSnapshotStakeholders] = useState<Stakeholder[]>([]);

  // Allows marking as a real next step node ID list
  const [allowedNextNodeIds, setAllowedNextNodeIds] = useState<string[]>([]);

  // Fullscreen loading status
  const [showFullScreenLoader, setShowFullScreenLoader] = useState(false);
  const [currentLoadingStage, setCurrentLoadingStage] = useState("");
  const [currentLoadingStages, setCurrentLoadingStages] = useState<LoadingStage[]>([]);

  // Linear reasoning status
  const [linearStatus, setLinearStatus] = useState<LinearStatusResponse | null>(null);
  const [isLinearMode, setIsLinearMode] = useState(false);
  const [isAdvancing, setIsAdvancing] = useState(false);
  const [frontierNodeIds, setFrontierNodeIds] = useState<string[]>([]);
  const [autoAdvanceStatus, setAutoAdvanceStatus] = useState<MarkRealityResponse["auto_advance_status"]>();

  // Decision Tree View Mode (Top-up View vs Time Axis View)
  const [treeViewMode, setTreeViewMode] = useState<"topology" | "timeline">("topology");

  // Time machine step highlight nodes
  const [highlightedNodeIds, setHighlightedNodeIds] = useState<string[]>([]);

  // Time machine step time axis sync status
  const [activeTimeWindow, setActiveTimeWindow] = useState<{ start: string; end: string } | null>(null);
  const [treeLayoutInfo, setTreeLayoutInfo] = useState<TreeLayoutInfo | null>(null);
  const stepSyncOuterRef = useRef<HTMLDivElement>(null);
  const stepSyncInnerRef = useRef<HTMLDivElement>(null);

  // AI Recommended related status
  const [pendingSuggestionsCount, setPendingSuggestionsCount] = useState(0);

  /**
   :: A unified version of data loading function
   :: Ensure that all states are correctly updated and address inconsistencies between different code path status updates
   */
  const loadVersionData = useCallback(async (versionId: string) => {
    // 1. Logic model for judging projects first
    const isLinear = project?.reasoning_mode === "linear";

    // 2. Obtaining graphic data according to mode
    let graphData: any;
    if (isLinear) {
      // Linear mode: Use linear/graph API.
      graphData = await apiClient.getLinearGraph(projectId);
    } else {
      // Final mode: Use paths API.
      graphData = await apiClient.getGraph(projectId, versionId);
    }

    // 3. Determine reasoning mode (set it first to ensure correct calculation in subsequent useMemo)
    setIsLinearMode(isLinear);

    // 4. Update all relevant status
    setCurrentVersionId(versionId);
    setNodes(graphData.nodes);
    setCurrentKnowledgeGraph(graphData.knowledge_graph ?? null);
    // Convert edge data to a unified format (linear mode returns source_id/target_id, needs to be converted to source/target)
    const normalizedEdges = (graphData.edges || []).map((e: any) => ({
      id: e.id,
      source: e.source || e.source_id,
      target: e.target || e.target_id,
      action_label: e.action_label,
      probability: e.probability,
      is_cycle_edge: e.is_cycle_edge,
      cycle_info: e.cycle_info,
    }));
    setEdges(normalizedEdges);
    setSnapshotContext(graphData.context);
    setSnapshotStakeholders(graphData.stakeholders || []);

    // 5. Set a specific state according to mode
    if (isLinear) {
      // Linear Mode: Set the frontier nodes
      setFrontierNodeIds(graphData.frontier_node_ids || []);

      // Attempt to load linear state (used for LinearControlPanel display)
      try {
        const linearStatusData = await apiClient.getLinearStatus(projectId);
        setLinearStatus(linearStatusData);
      } catch {
        // Ignore Errors
      }

    } else {
      // End state priority mode
      setFrontierNodeIds([]);
      setLinearStatus(null);

      // Ensure loading endStates
      if (graphData.end_states && graphData.end_states.length > 0) {
        setEndStates(graphData.end_states);
      } else {
        // If there is no graphData, please request separately.
        const endStatesData = await apiClient.getEndStates(projectId);
        setEndStates(endStatesData);
      }
    }
  }, [projectId, project?.reasoning_mode]);

  useEffect(() => {
    loadProjectData();
  }, [projectId]);

  const loadProjectData = async () => {
    try {
      setLoading(true);
      setError(null);

      // Parallel loading of project information and simulation status
      const [projectData, statusData] = await Promise.all([
        apiClient.getProject(projectId),
        apiClient.getSimulationStatus(projectId),
      ]);

      setProject(projectData);
      setStatus(statusData);

      // Determines whether or not it is linear (use of settings for simulation data, if any)
      const isLinear = projectData.reasoning_mode === "linear";
      setIsLinearMode(isLinear);

      // Loading image data if there is a simulation
      if (statusData.has_simulation) {
        if (isLinear) {
          // 🔧 Linear mode: Load image data directly, no version required ID.
          const graphData = await apiClient.getLinearGraph(projectId);

          // Set Data Status Directly
          setNodes(graphData.nodes || []);
          setCurrentKnowledgeGraph(graphData.knowledge_graph ?? null);
          // Convert LinearEdge to Edge format (source_id/target_id → source/target)
          const normalizedEdges = (graphData.edges || []).map(e => ({
            id: e.id,
            source: e.source || e.source_id,
            target: e.target || e.target_id,
            probability: e.probability,
          }));
          setEdges(normalizedEdges);
          setLatestVersionId("linear"); // Placeholder
          setCurrentVersionId("linear");

          // Set a linear mode-specific status
          if (graphData.frontier_node_ids) {
            setFrontierNodeIds(graphData.frontier_node_ids);
          }

          // Load linear status (used for LinearControlPanel display)
          try {
            const linearStatusData = await apiClient.getLinearStatus(projectId);
            setLinearStatus(linearStatusData);
          } catch {
            // Ignore Errors
          }
        } else {
          // 🔧 End state mode: Get the version ID and load it through loadVersionData.
          const initialGraphData = await apiClient.getGraph(projectId);
          const versionId = initialGraphData.current_version_id;

          setLatestVersionId(versionId);

          if (versionId) {
            await loadVersionData(versionId);
          }
        }
      }
    } catch (err: any) {
      setError(err.message || "Failed to load project");
      console.error("Error loading project:", err);
    } finally {
      setLoading(false);
    }
  };

  const handleRunSimulationClick = () => {
    // Run the simulation directly using the reasoning_mode project.
    handleRunSimulation();
  };

  // Delete Item Handling
  const handleDeleteProject = async () => {
    try {
      await apiClient.deleteProject(projectId);
      router.push("/");
    } catch (err: any) {
      console.error("Failed to delete project:", err);
      throw err;
    }
  };

  const handleRunSimulation = async () => {
    if (!project) return;

    // Show confirmation dialogue first if simulation data are available
    if (hasSimulation) {
      setRerunConfirmOpen(true);
      return;
    }

    // No simulation data, run directly
    await executeSimulation();
  };

  const executeSimulation = async () => {
    if (!project) return;

    try {
      setSimulating(true);
      setError(null);

      // Show Full Screen Loading
      setCurrentLoadingStages(SIMULATION_STAGES);
      setCurrentLoadingStage("simulating");
      setShowFullScreenLoader(true);

      // reasoning_mode for the used project
      const mode = project.reasoning_mode as "end_state_first" | "linear";
      if (mode === "linear") {
        // Linear reasoning model: start linear reasoning
        await apiClient.linearStart(projectId);
        setIsLinearMode(true);
      } else {
        // End state priority mode
        await apiClient.runSimulation(projectId, { mode });
        setIsLinearMode(false);
      }

      // Reload Data
      await loadProjectData();
    } catch (err: any) {
      setError(err.message || "Failed to run simulation");
      console.error("Error running simulation:", err);
    } finally {
      setSimulating(false);
      setShowFullScreenLoader(false);
    }
  };

  // Linear reasoning: Start (initialization)
  const handleLinearStart = async () => {
    try {
      setSimulating(true);
      setError(null);

      // Show Full Screen Loading
      setCurrentLoadingStages(SIMULATION_STAGES);
      setCurrentLoadingStage("simulating");
      setShowFullScreenLoader(true);

      await apiClient.linearStart(projectId);

      // Reload Data
      await loadProjectData();
    } catch (err: any) {
      setError(err.message || "Failed to start linear reasoning");
      console.error("Error starting linear reasoning:", err);
    } finally {
      setSimulating(false);
      setShowFullScreenLoader(false);
    }
  };

  // Linear reasoning: push further
  const handleLinearAdvance = async () => {
    try {
      setIsAdvancing(true);
      setError(null);

      await apiClient.linearAdvance(projectId, { steps: 1 });
      setAutoAdvanceStatus(undefined);

      // Reload Data
      await loadProjectData();
    } catch (err: any) {
      setError(err.message || "Failed to advance");
      console.error("Error advancing linear reasoning:", err);
    } finally {
      setIsAdvancing(false);
    }
  };

  const handleRerunConfirm = () => {
    setRerunConfirmOpen(false);
    // Go to Edit Page
    router.push(`/project/${projectId}/edit?rerun=true`);
  };

  // Check if node can be marked as a reality
  const canNodeBeMarked = (nodeId: string): boolean => {
    // Multi-Cosmic Model: Any version can mark reality and create new branches
    // Must be the next step to reach node (cannot jump)
    if (allowedNextNodeIds.length > 0 && !allowedNextNodeIds.includes(nodeId)) {
      return false;
    }
    return true;
  };

  const handleNodeClick = (nodeId: string) => {
    if (isLinearMode && project?.linear_input) return;
    const node = nodes.find((n) => n.id === nodeId);
    if (!node) return;
    if (node.reality_status === "happened" || node.reality_status === "excluded") return;

    // Linear mode: Mark frontier node only allowed
    if (isLinearMode && frontierNodeIds.length > 0 && !frontierNodeIds.includes(nodeId)) {
      return;
    }

    setSelectedNode(node);
    setMarkRealityDialogOpen(true);
  };

  const handleMarkReality = async (data: MarkRealityRequest) => {
    if (!selectedNode) return;

    // Security check: ensure node can be marked
    if (!canNodeBeMarked(selectedNode.id)) {
      console.warn("Cannot mark this node as reality");
      return;
    }

    try {
      // Close the dialogue box and show fullscreen loading
      setMarkRealityDialogOpen(false);
      setCurrentLoadingStages(MARK_REALITY_STAGES);
      setCurrentLoadingStage("marking");
      setShowFullScreenLoader(true);

      const result = await apiClient.markNodeAsReality(projectId, selectedNode.id, data);

      if (isLinearMode) {
        // Realism tags are always saved; the reason is retained when auto-propelled failure, allowing the control panel to provide a visible retest.
        setAutoAdvanceStatus(
          result.auto_advanced ? undefined : (result.auto_advance_status || "failed")
        );
        await loadProjectData();
        setShowFullScreenLoader(false);
        setSelectedNode(null);
        // Linear mode does not need to show a regeneration dialog (auto-advance processed)
      } else {
        // End state priority mode
        if (result.new_version_id) {
          setLatestVersionId(result.new_version_id);
          // Load version data using a uniform function
          await loadVersionData(result.new_version_id);

          // Calculate the number of nodes to be cut
          const graphData = await apiClient.getGraph(projectId, result.new_version_id);
          const excludedCount = graphData.nodes.filter(
            (n: Node) => n.reality_status === "excluded"
          ).length;
          setExcludedNodesCount(excludedCount);
        } else {
          // Compatibility with old logic: reloading data
          await loadProjectData();
        }

        setShowFullScreenLoader(false);
        setSelectedNode(null);

        // Check for final node
        if (selectedNode.node_type === "end_state") {
          // Final node: Do not pop up and regenerate dialogue
          console.log("End state marked as happened. Project completed.");
        } else {
          // Normal Node: Show the forecast update dialogue
          setRegenerateDialogOpen(true);
        }
      }
    } catch (err: any) {
      console.error("Failed to mark reality:", err);
      setShowFullScreenLoader(false);
      throw err;
    }
  };

  // Process the forecast update model selection
  const handleRegenerateConfirm = async (mode: RegenerateMode) => {
    // Close Dialogue
    setRegenerateDialogOpen(false);

    // If you choose not to, go straight back.
    if (mode === "none") {
      return;
    }

    try {
      setRegenerating(true);
      setError(null);

      // Show Full Screen Loading
      setCurrentLoadingStages(REGENERATE_STAGES);
      setCurrentLoadingStage("regenerating");
      setShowFullScreenLoader(true);

      const result = await apiClient.regenerateFromReality(projectId, mode);

      if (!result.success) {
        throw new Error(result.errors?.join("；") || result.message || "Forecast Update Failed");
      }

      // If you have returned to the new version ID, switch to the new version.
      if (result.new_version_id) {
        setLatestVersionId(result.new_version_id);
        // Load version data using a uniform function
        await loadVersionData(result.new_version_id);
      } else {
        // Reload Data
        await loadProjectData();
      }
    } catch (err: any) {
      setError(err.message || t("project.regenerateFailed"));
      console.error("Error regenerating:", err);
    } finally {
      setRegenerating(false);
      setShowFullScreenLoader(false);
    }
  };

  // Save node position change (solely save to the backend, do not update local status to avoid looping)
  const handlePositionsChange = useCallback(async (positions: NodePositionUpdate[]) => {
    console.log("[ProjectPage] handlePositionsChange called with:", positions);
    try {
      const result = await apiClient.updateNodePositions(projectId, positions);
      console.log("[ProjectPage] Position update result:", result);
      setLayoutError(null);
      // Does not update the local nodes status - the position is managed in the React Flow state within DecisionTree.
      // Next load will fetch saving position from the backend
    } catch (err) {
      console.error("Failed to save node positions:", err);
      setLayoutError(t("project.saveLayoutFailed"));
    }
  }, [projectId, t]);

  // Reset node layout
  const handleResetLayout = useCallback(async () => {
    try {
      await apiClient.resetNodePositions(projectId);
      setLayoutError(null);
      // Reload data to get a reset layout
      await loadProjectData();
    } catch (err) {
      console.error("Failed to reset layout:", err);
      setLayoutError(t("project.resetLayoutFailed"));
    }
  }, [projectId, loadProjectData, t]);

  const handleEndStateClick = (endStateId: string) => {
    // TODO: Highlights the corresponding final path
    console.log("End state clicked:", endStateId);
  };

  // Watcher Refresh data after running finished
  const handleWatcherRunComplete = () => {
    loadProjectData();
  };

  // Decision tree layout information echo (Sync time machine step locator)
  const handleLayoutComputed = useCallback((info: TreeLayoutInfo) => {
    setTreeLayoutInfo(info);
  }, []);

  // Decision tree view mouth change echo (sync time machine step strip smoothing/scaling)
  const handleViewportChange = useCallback((vp: { x: number; zoom: number }) => {
    if (stepSyncOuterRef.current) {
      stepSyncOuterRef.current.style.transform = `translateX(${vp.x}px)`;
    }
    if (stepSyncInnerRef.current) {
      stepSyncInnerRef.current.style.transform = `scale(${vp.zoom})`;
    }
  }, []);

  // AI It is recommended to refresh the data after processing is completed.
  const handleSuggestionHandled = () => {
    loadProjectData();
  };

  // Version Switch Processing
  const handleVersionChange = async (versionId: string) => {
    try {
      // Load version data using a uniform function
      await loadVersionData(versionId);
    } catch (err: any) {
      console.error("Failed to load version:", err);
      setError(err.message || t("versions.loadError"));
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900 flex items-center justify-center">
        <div className="text-center">
          <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mb-4"></div>
          <p className="text-slate-600 dark:text-slate-400">{t("project.loadingProject")}</p>
        </div>
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900 flex items-center justify-center">
        <div className="text-center">
          <div className="text-6xl mb-4">⚠️</div>
          <h2 className="text-xl font-semibold text-slate-900 dark:text-white mb-2">
            {t("project.loadFailed")}
          </h2>
          <p className="text-slate-600 dark:text-slate-400 mb-4">{error}</p>
          <button
            onClick={() => router.push("/")}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
          >
            {t("common.backToHome")}
          </button>
        </div>
      </div>
    );
  }

  const hasSimulation = status?.has_simulation || false;

  return (
    <>
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
        {/* Header */}
        <header className="border-b border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800">
          <div className="container mx-auto px-6 py-4">
            <button
              onClick={() => router.push("/")}
              className="text-sm text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white mb-2"
            >
              ← {t("common.backToList")}
            </button>
            <div className="flex flex-col gap-4 sm:flex-row sm:justify-between sm:gap-6">
              <div className="min-w-0 flex-1">
                <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
                  {project.name}
                </h1>
                <div className="mt-1">
                  {isLinearMode && project.linear_input ? (
                    <ResearchGoal initialization={project.linear_input} context={project.context} />
                  ) : (
                    <ExpandableText
                      text={project.context}
                      maxLines={2}
                      className="text-sm text-slate-600 dark:text-slate-400"
                      expandLabel={t("common.expand")}
                      collapseLabel={t("common.collapse")}
                    />
                  )}
                </div>
              </div>

              <div className="flex items-start gap-3 flex-shrink-0">
                <button
                  onClick={handleRunSimulationClick}
                  disabled={simulating}
                  className="min-h-12 w-24 px-2 py-2 text-sm bg-blue-500 text-white rounded-lg hover:bg-blue-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  {simulating
                    ? t("project.running")
                    : hasSimulation
                      ? t("project.rerunSimulation")
                      : t("project.runSimulation")}
                </button>
              </div>
            </div>
          </div>
        </header>

        {/* Main Content */}
        <main className="container mx-auto px-6 py-6">
          {isLinearMode && !!project.linear_input && <InitializationKnowledgeGraph value={currentKnowledgeGraph ?? project.linear_input} collapsible />}
          {!hasSimulation && !isLinearMode ? (
            <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-12 text-center">
              <div className="text-6xl mb-4">🎯</div>
              <h2 className="text-xl font-semibold text-slate-900 dark:text-white mb-2">
                {t("project.noSimulationData")}
              </h2>
              <p className="text-slate-600 dark:text-slate-400 mb-6">
                {t("project.noSimulationDesc")}
              </p>
              <button
                onClick={handleRunSimulationClick}
                disabled={simulating}
                className="px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-slate-400 transition-colors font-medium"
              >
                {simulating ? t("project.running") : t("project.runSimulation")}
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-6 lg:flex-row">
              {/* Main content area */}
              <div className="flex-1 min-w-0 flex flex-col gap-6 md:flex-row">
                {/* Left: Final dashboard or linear reasoning control panel */}
                <div className={`flex-shrink-0 ${endStateDashboardCollapsed ? 'w-12' : 'w-full md:w-64 xl:w-72 2xl:w-80'}`}>
                  {isLinearMode ? (
                    <div className="space-y-4">
                      <LinearControlPanel
                        isKG={!!project?.linear_input}
                        projectId={projectId}
                        onAdvance={handleLinearAdvance}
                        onStart={handleLinearStart}
                        onGraphUpdate={loadProjectData}
                        isAdvancing={isAdvancing}
                        autoAdvanceStatus={autoAdvanceStatus}
                        isStarting={simulating}
                        pendingSuggestionsCount={pendingSuggestionsCount}
                      />
                      <SuggestionPanel
                        projectId={projectId}
                        onSuggestionHandled={handleSuggestionHandled}
                        onSuggestionsCountChange={setPendingSuggestionsCount}
                      />
                      <RealityWatcherPanel
                        projectId={projectId}
                        onRunComplete={handleWatcherRunComplete}
                        onRetryAdvance={handleLinearAdvance}
                      />
                      <ForecastPanel
                        projectId={projectId}
                      />
                    </div>
                  ) : (
                    <EndStateDashboard
                      endStates={endStates}
                      onEndStateClick={handleEndStateClick}
                      isCollapsed={endStateDashboardCollapsed}
                      onCollapsedChange={setEndStateDashboardCollapsed}
                    />
                  )}
                </div>

                {/* Right: Decision Tree - Autofill Remaining Space */}
                <div className="flex-1 min-w-0">
                  <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4">
                    <div className="flex items-center justify-between mb-4">
                      <div className="flex items-center gap-2">
                        <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                          {t("decisionTree.title")}
                        </h2>
                        {/* One key folding/expanding side panel buttons */}
                        <button
                          onClick={() => {
                            const bothCollapsed = endStateDashboardCollapsed && metaSidebarCollapsed;
                            setEndStateDashboardCollapsed(!bothCollapsed);
                            setMetaSidebarCollapsed(!bothCollapsed);
                          }}
                          className="p-1 rounded hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 transition-colors flex items-center"
                          title={endStateDashboardCollapsed && metaSidebarCollapsed ? t("decisionTree.expandBoth") : t("decisionTree.collapseBoth")}
                        >
                          {endStateDashboardCollapsed && metaSidebarCollapsed ? (
                            /* > Expand Both Sides */
                            <>
                              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                              </svg>
                              <svg className="w-3 h-3 -ml-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 5l-7 7 7 7" />
                              </svg>
                            </>
                          ) : (
                            /* Put both sides together. */
                            <>
                              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 5l-7 7 7 7" />
                              </svg>
                              <svg className="w-3 h-3 -ml-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                              </svg>
                            </>
                          )}
                        </button>
                      </div>
                      <div className="flex items-center gap-4">
                        <div className="text-sm text-slate-600 dark:text-slate-400">
                          {(() => {
                            if (isLinearMode) {
                              // Linear mode: Show steps, nodes, frontier statistics
                              const step = linearStatus?.current_step ?? 0;
                              const frontierCount = frontierNodeIds.length;
                              return `${t("decisionTree.step")} ${step} · ${nodes.length} ${t("decisionTree.stepNodes")} · ${frontierCount} ${t("decisionTree.frontier")}`;
                            }

                            const stepNodes = nodes.filter(n => n.node_type === "step");
                            // Calculate the number of evolutionary paths: Use DFS to traverse from the initial node to all terminal nodes and count the number of paths.
                            const initialNode = nodes.find(n => n.node_type === "initial");
                            const endStateNodeIds = new Set(nodes.filter(n => n.node_type === "end_state").map(n => n.id));

                            // Build the adjacency table
                            const adjacency: Record<string, string[]> = {};
                            for (const edge of edges) {
                              if (!adjacency[edge.source]) adjacency[edge.source] = [];
                              adjacency[edge.source].push(edge.target);
                            }

                            // DFS Calculate the number of paths from the initial node to the final node.
                            let pathCount = 0;
                            if (initialNode) {
                              const countPaths = (nodeId: string, visited: Set<string>): number => {
                                if (endStateNodeIds.has(nodeId)) return 1;
                                if (visited.has(nodeId)) return 0; // Avoid Clock
                                visited.add(nodeId);
                                const children = adjacency[nodeId] || [];
                                let count = 0;
                                for (const child of children) {
                                  count += countPaths(child, new Set(visited));
                                }
                                return count;
                              };
                              pathCount = countPaths(initialNode.id, new Set());
                            }

                            return `${endStates.length} ${t("decisionTree.endStatesUnit")} · ${stepNodes.length} ${t("decisionTree.stepNodes")} · ${pathCount} ${t("decisionTree.paths")}`;
                          })()}
                        </div>
                        {/* Layout Mode Switch - Displays in linear mode only */}
                        {isLinearMode && (
                          <div className="flex items-center bg-slate-100 dark:bg-slate-700 rounded p-0.5">
                            <button
                              onClick={() => setTreeViewMode("topology")}
                              className={`text-xs px-2 py-1 rounded transition-colors ${
                                treeViewMode === "topology"
                                  ? "bg-white dark:bg-slate-600 text-slate-900 dark:text-white shadow-sm"
                                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
                              }`}
                            >
                              {t("decisionTree.topologyView")}
                            </button>
                            <button
                              onClick={() => setTreeViewMode("timeline")}
                              className={`text-xs px-2 py-1 rounded transition-colors ${
                                treeViewMode === "timeline"
                                  ? "bg-white dark:bg-slate-600 text-slate-900 dark:text-white shadow-sm"
                                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
                              }`}
                            >
                              {t("decisionTree.timelineView")}
                            </button>
                          </div>
                        )}
                        <button
                          onClick={handleResetLayout}
                          className="text-xs px-2 py-1 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 rounded transition-colors"
                          title={t("decisionTree.resetLayout")}
                        >
                          {t("decisionTree.resetLayout")}
                        </button>
                        {!(isLinearMode && project.linear_input) && <div className="text-xs text-slate-500 dark:text-slate-500">
                          {t("decisionTree.clickToMark")}
                        </div>}
                      </div>
                    </div>

                    <div className="h-[calc(100vh-280px)] min-h-[600px] max-h-[1000px] border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden">
                      <DecisionTree
                        nodes={nodes}
                        edges={edges}
                        onNodeClick={isLinearMode && project.linear_input ? undefined : handleNodeClick}
                        onPositionsChange={handlePositionsChange}
                        onNextNodesChange={setAllowedNextNodeIds}
                        layoutDirection="LR"
                        frontierNodeIds={isLinearMode ? frontierNodeIds : undefined}
                        treeViewMode={treeViewMode}
                        highlightedNodeIds={highlightedNodeIds}
                        activeTimeWindow={activeTimeWindow}
                        onLayoutComputed={handleLayoutComputed}
                        onViewportChange={treeViewMode === "timeline" ? handleViewportChange : undefined}
                      />
                    </div>
                    {layoutError && (
                      <div className="mt-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
                        {layoutError}
                      </div>
                    )}

                    {/* Time machine step time axis (linear mode only) */}
                    {isLinearMode && (
                      <TimeMachineStepTimeline
                        projectId={projectId}
                        nodes={nodes}
                        onHighlightNodes={setHighlightedNodeIds}
                        onActiveTimeWindowChange={setActiveTimeWindow}
                        layoutInfo={treeViewMode === "timeline" ? treeLayoutInfo : null}
                        syncOuterRef={stepSyncOuterRef}
                        syncInnerRef={stepSyncInnerRef}
                      />
                    )}
                  </div>
                </div>
              </div>

              {/* Right side: Meta sidebar (version history + project snapshot + LLM statistics) */}
              <MetaSidebar
                projectId={projectId}
                currentVersionId={currentVersionId}
                onVersionChange={handleVersionChange}
                hasSimulation={hasSimulation}
                snapshotContext={snapshotContext}
                snapshotStakeholders={snapshotStakeholders}
                onRerunClick={handleRunSimulationClick}
                isCollapsed={metaSidebarCollapsed}
                onCollapsedChange={setMetaSidebarCollapsed}
                projectReasoningMode={project?.reasoning_mode}
                onDeleteProjectClick={() => setDeleteDialogOpen(true)}
                projectName={project?.name}
              />
            </div>
          )}
        </main>
      </div>

      {/* Mark Realism Dialogue */}
      {selectedNode && !(isLinearMode && project?.linear_input) && (
        <MarkRealityDialog
          isOpen={markRealityDialogOpen}
          nodeId={selectedNode.id}
          nodeLabel={selectedNode.label}
          nodeDescription={selectedNode.description}
          nodeType={selectedNode.node_type}
          onClose={() => {
            setMarkRealityDialogOpen(false);
            setSelectedNode(null);
          }}
          onSubmit={handleMarkReality}
          isLinearMode={project?.reasoning_mode === "linear"}
        />
      )}

      {/* Rerun Simulation Confirmation Dialogue */}
      <ConfirmDialog
        isOpen={rerunConfirmOpen}
        onClose={() => {
          setRerunConfirmOpen(false);
        }}
        onConfirm={handleRerunConfirm}
        title={t("confirmDialog.rerunSimulation.title")}
        description={t("confirmDialog.rerunSimulation.description")}
        icon="🔄"
        confirmText={t("confirmDialog.rerunSimulation.confirm")}
        confirmButtonClassName="bg-blue-600 hover:bg-blue-700"
        isLoading={simulating}
        loadingText={t("project.running")}
      >
        <div className="space-y-4">
          <div className="bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-lg p-4">
            <p className="text-sm font-medium text-amber-800 dark:text-amber-200 mb-2">
              {t("confirmDialog.rerunSimulation.whatItDoes")}
            </p>
            <ul className="text-sm text-amber-700 dark:text-amber-300 space-y-2">
              <li className="flex items-start gap-2">
                <span className="mt-0.5">•</span>
                <span>{t("confirmDialog.rerunSimulation.action1")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-0.5">•</span>
                <span>{t("confirmDialog.rerunSimulation.action2")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-0.5">•</span>
                <span>{t("confirmDialog.rerunSimulation.action3")}</span>
              </li>
            </ul>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-500">
            💡 {t("confirmDialog.rerunSimulation.note")}
          </p>
        </div>
      </ConfirmDialog>

      {/* Forecast Update Options Dialogue */}
      <RegenerateOptionsDialog
        isOpen={regenerateDialogOpen}
        onClose={() => setRegenerateDialogOpen(false)}
        onConfirm={handleRegenerateConfirm}
        excludedNodesCount={excludedNodesCount}
        isLoading={regenerating}
      />

      {/* Delete Item Confirmation Dialogue */}
      <DeleteProjectDialog
        isOpen={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        onConfirm={handleDeleteProject}
        projectName={project.name}
      />

      {/* Fullscreen load mask */}
      <FullScreenLoader
        isVisible={showFullScreenLoader}
        currentStage={currentLoadingStage}
        stages={currentLoadingStages}
      />
    </>
  );
}
