/**
 :: Edit project pages
 :: Allow users to edit project information before reruning simulations
 */

"use client";

import { use, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useRouter } from "@/i18n/routing";
import { useTranslations } from "next-intl";
import apiClient, { Stakeholder, ProjectDetail } from "@/lib/api";
import FullScreenLoader, { LoadingStage } from "@/components/FullScreenLoader";

// Phase definition for saving and running
const SAVE_AND_RUN_STAGES: LoadingStage[] = [
  { key: "saving", labelKey: "fullScreenLoader.savingProject" },
  { key: "simulating", labelKey: "fullScreenLoader.runningSimulation" },
];

// Type of data source
type DataSource = "current" | "latest";

// Version Information Interface
interface VersionInfo {
  id: string;
  treeNumber: number;
  versionNumber: number;
  createdAt: string;
  context: string;
  stakeholders: Stakeholder[];
}

interface PageProps {
  params: Promise<{ id: string }>;
}

export default function EditProjectPage(props: PageProps) {
  const params = use(props.params);
  const projectId = params.id;
  const router = useRouter();
  const searchParams = useSearchParams();
  const t = useTranslations();

  // URL parameters
  const isRerun = searchParams.get("rerun") === "true";

  // Project data (including reasoning_mode)
  const [project, setProject] = useState<ProjectDetail | null>(null);

  // Form Status
  const [name, setName] = useState("");
  const [context, setContext] = useState("");
  const [stakeholders, setStakeholders] = useState<
    Omit<Stakeholder, "id" | "project_id">[]
  >([]);

  // Data source selection status
  const [dataSource, setDataSource] = useState<DataSource | null>(null);
  const [currentVersionInfo, setCurrentVersionInfo] = useState<VersionInfo | null>(null);
  const [latestVersionInfo, setLatestVersionInfo] = useState<VersionInfo | null>(null);
  // Whether the version selection needs to be shown (current version! = latest version)
  const [showVersionChoice, setShowVersionChoice] = useState(false);

  // Load State
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Fullscreen loading status
  const [showFullScreenLoader, setShowFullScreenLoader] = useState(false);
  const [currentLoadingStage, setCurrentLoadingStage] = useState("");

  // Loading project data and version information
  useEffect(() => {
    const loadData = async () => {
      try {
        setLoading(true);

        // 1. Load basic information on the project (for acquisition of name and mode of reasoning)
        const projectData = await apiClient.getProject(projectId);
        setProject(projectData);
        setName(projectData.name);

        // 2. Access to version tree information
        const versionTrees = await apiClient.getVersionTrees(projectId);
        const graphData = await apiClient.getGraph(projectId);
        const currentVersionId = graphData.current_version_id;

        if (!currentVersionId || versionTrees.trees.length === 0) {
          // No version, use of project data
          applyProjectData(projectData);
          setDataSource("latest");
          setLoading(false);
          return;
        }

        // 3. Finding the current and latest versions
        // Latest version = tree_number The largest tree among version_number, the largest version.
        // versionTrees.trees has been sorted in descending order according to tree_number, so the first tree is the latest one.
        let currentVersion: VersionInfo | null = null;
        let latestVersion: VersionInfo | null = null;

        // First find the current version and the tree where it is.
        for (const tree of versionTrees.trees) {
          for (const v of tree.versions) {
            if (v.id === currentVersionId) {
              const versionGraphData = await apiClient.getGraph(projectId, v.id);
              currentVersion = {
                id: v.id,
                treeNumber: tree.tree_number,
                versionNumber: v.version_number,
                createdAt: v.created_at,
                context: versionGraphData.context || "",
                stakeholders: versionGraphData.stakeholders || [],
              };
              break;
            }
          }
          if (currentVersion) break;
        }

        // Find the latest version: the latest version (version_number max) in the latest tree (tree_number max)
        if (versionTrees.trees.length > 0) {
          const latestTree = versionTrees.trees[0]; // The first tree is tree_number, the largest one.
          // Find the largest version of version_number in the latest tree.
          let maxVersionInTree = latestTree.versions[0];
          for (const v of latestTree.versions) {
            if (v.version_number > maxVersionInTree.version_number) {
              maxVersionInTree = v;
            }
          }

          // Load the latest version of data
          const latestGraphData = await apiClient.getGraph(projectId, maxVersionInTree.id);
          latestVersion = {
            id: maxVersionInTree.id,
            treeNumber: latestTree.tree_number,
            versionNumber: maxVersionInTree.version_number,
            createdAt: maxVersionInTree.created_at,
            context: latestGraphData.context || "",
            stakeholders: latestGraphData.stakeholders || [],
          };
        }

        setCurrentVersionInfo(currentVersion);
        setLatestVersionInfo(latestVersion);

        // 5. Whether or not to show the version selection
        const needChoice = !!(isRerun && currentVersion && latestVersion && currentVersion.id !== latestVersion.id);
        setShowVersionChoice(needChoice);

        if (needChoice) {
          // Waiting for user selection
        } else {
          // No choice, use the latest version of data directly
          if (latestVersion && latestVersion.context && latestVersion.stakeholders.length > 0) {
            applyVersionData(latestVersion);
          } else if (currentVersion && currentVersion.context && currentVersion.stakeholders.length > 0) {
            applyVersionData(currentVersion);
          } else {
            applyProjectData(projectData);
          }
          setDataSource("latest");
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : t("editProject.loadError"));
        console.error("Failed to load project:", err);
      } finally {
        setLoading(false);
      }
    };

    loadData();
  }, [projectId, t, isRerun]);

  // Application of project data to forms (for non-versions)
  const applyProjectData = (project: ProjectDetail) => {
    setContext(project.context);
    if (project.stakeholders && project.stakeholders.length > 0) {
      setStakeholders(
        project.stakeholders.map((s) => ({
          name: s.name,
          leverage: s.leverage,
          resistance: s.resistance,
          relationship: s.relationship,
          hidden_agenda: s.hidden_agenda || "",
        }))
      );
    } else {
      setStakeholders([
        { name: "", leverage: 5, resistance: 5, relationship: 5, hidden_agenda: "" },
      ]);
    }
  };

  // Apply version data to form
  const applyVersionData = (version: VersionInfo) => {
    setContext(version.context);
    if (version.stakeholders && version.stakeholders.length > 0) {
      setStakeholders(
        version.stakeholders.map((s) => ({
          name: s.name,
          leverage: s.leverage,
          resistance: s.resistance,
          relationship: s.relationship,
          hidden_agenda: s.hidden_agenda || "",
        }))
      );
    } else {
      setStakeholders([
        { name: "", leverage: 5, resistance: 5, relationship: 5, hidden_agenda: "" },
      ]);
    }
  };

  // Select Data Source
  const handleSelectSource = (source: DataSource) => {
    setDataSource(source);
    if (source === "current" && currentVersionInfo) {
      applyVersionData(currentVersionInfo);
    } else if (source === "latest" && latestVersionInfo) {
      applyVersionData(latestVersionInfo);
    }
  };

  const addStakeholder = () => {
    setStakeholders([
      ...stakeholders,
      {
        name: "",
        leverage: 5,
        resistance: 5,
        relationship: 5,
        hidden_agenda: "",
      },
    ]);
  };

  const removeStakeholder = (index: number) => {
    setStakeholders(stakeholders.filter((_, i) => i !== index));
  };

  const updateStakeholder = (
    index: number,
    field: keyof Omit<Stakeholder, "id" | "project_id">,
    value: string | number
  ) => {
    const updated = [...stakeholders];
    updated[index] = { ...updated[index], [field]: value };
    setStakeholders(updated);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    // Authentication
    if (!name.trim()) {
      setError(t("newProject.errorNameRequired"));
      return;
    }

    if (!context.trim()) {
      setError(t("newProject.errorContextRequired"));
      return;
    }

    const validStakeholders = stakeholders.filter((s) => s.name.trim());
    if (!project?.linear_input && validStakeholders.length === 0) {
      setError(t("newProject.errorStakeholderRequired"));
      return;
    }

    try {
      setSubmitting(true);

      const reasoningMode = project?.reasoning_mode as "end_state_first" | "linear" | undefined;

      // If rerun the simulation, show full screen loading
      if (isRerun && reasoningMode) {
        setShowFullScreenLoader(true);
        setCurrentLoadingStage("saving");
      }

      // Update project
      await apiClient.updateProject(projectId, {
        name,
        ...(project?.linear_input ? {} : { context, stakeholders: validStakeholders }),
      });

      // If rerun simulation process, run simulation
      if (isRerun && reasoningMode) {
        setCurrentLoadingStage("simulating");

        if (reasoningMode === "linear") {
          // Linear reasoning mode
          await apiClient.linearStart(projectId);
        } else {
          // End state priority mode
          await apiClient.runSimulation(projectId, { mode: reasoningMode });
        }
      }

      // Jump to Project Details Page
      router.push(`/project/${projectId}`);
    } catch (err: unknown) {
      setShowFullScreenLoader(false);
      setError(err instanceof Error ? err.message : t("editProject.saveError"));
      console.error("Failed to update project:", err);
    } finally {
      setSubmitting(false);
      // Note: Do not close FullScreenLoader here, because the page will redirect.
    }
  };

  const handleCancel = () => {
    router.push(`/project/${projectId}`);
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900 flex items-center justify-center">
        <div className="text-center">
          <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mb-4"></div>
          <p className="text-slate-600 dark:text-slate-400">{t("common.loading")}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
      {/* Header */}
      <header className="border-b border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800">
        <div className="container mx-auto px-6 py-4">
          <button
            onClick={handleCancel}
            className="text-sm text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white mb-2"
          >
            ← {t("editProject.backToProject")}
          </button>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
            {t("editProject.title")}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
            {isRerun ? t("editProject.subtitleRerun") : t("editProject.subtitle")}
          </p>
        </div>
      </header>

      {/* Main Content */}
      <main className="container mx-auto px-6 py-8">
        <div className="max-w-4xl mx-auto">
          <form
            onSubmit={handleSubmit}
            className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-6 space-y-6"
          >
            {/* Data Source Selection - Show only when viewing old versions */}
            {showVersionChoice && dataSource === null && currentVersionInfo && latestVersionInfo && (
              <div className="space-y-4">
                <div className="text-center">
                  <h3 className="text-lg font-medium text-slate-900 dark:text-white mb-2">
                    {t("editProject.selectSourceTitle")}
                  </h3>
                  <p className="text-sm text-slate-600 dark:text-slate-400">
                    {t("editProject.selectSourceDesc", {
                      treeNumber: currentVersionInfo.treeNumber,
                      versionNumber: currentVersionInfo.versionNumber,
                    })}
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  {/* Current View Version */}
                  <button
                    type="button"
                    onClick={() => handleSelectSource("current")}
                    className="text-left border-2 border-slate-200 dark:border-slate-700 hover:border-blue-500 dark:hover:border-blue-400 rounded-lg p-4 transition-colors"
                  >
                    <div className="flex items-center gap-2 mb-3">
                      <span className="font-medium text-slate-900 dark:text-white">
                        {t("editProject.currentVersionSource", {
                          treeNumber: currentVersionInfo.treeNumber,
                          versionNumber: currentVersionInfo.versionNumber,
                        })}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
                      {new Date(currentVersionInfo.createdAt).toLocaleString()}
                    </p>

                    {/* Context preview */}
                    <div className="mb-3">
                      <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                        {t("projectSnapshot.context")}
                      </div>
                      <div className="text-xs text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-700/50 rounded p-2 line-clamp-3">
                        {currentVersionInfo.context.length > 150
                          ? `${currentVersionInfo.context.slice(0, 150)}...`
                          : currentVersionInfo.context}
                      </div>
                    </div>

                    {/* Stakesholders Preview */}
                    <div>
                      <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                        {t("projectSnapshot.stakeholders")} ({currentVersionInfo.stakeholders.length})
                      </div>
                      <div className="space-y-1">
                        {currentVersionInfo.stakeholders.slice(0, 3).map((sh, index) => (
                          <div
                            key={index}
                            className="flex items-center justify-between text-xs bg-slate-100 dark:bg-slate-700/50 rounded px-2 py-1"
                          >
                            <span className="truncate">{sh.name}</span>
                            <span className="text-slate-500 flex-shrink-0 ml-2">
                              <span className="text-blue-600">{sh.leverage}</span>/
                              <span className="text-red-600">{sh.resistance}</span>/
                              <span className="text-green-600">{sh.relationship}</span>
                            </span>
                          </div>
                        ))}
                        {currentVersionInfo.stakeholders.length > 3 && (
                          <div className="text-xs text-slate-500 text-center">
                            +{currentVersionInfo.stakeholders.length - 3} more
                          </div>
                        )}
                      </div>
                    </div>
                  </button>

                  {/* Latest version */}
                  <button
                    type="button"
                    onClick={() => handleSelectSource("latest")}
                    className="text-left border-2 border-slate-200 dark:border-slate-700 hover:border-blue-500 dark:hover:border-blue-400 rounded-lg p-4 transition-colors"
                  >
                    <div className="flex items-center gap-2 mb-3">
                      <span className="font-medium text-slate-900 dark:text-white">
                        {t("editProject.latestVersionSource", {
                          treeNumber: latestVersionInfo.treeNumber,
                          versionNumber: latestVersionInfo.versionNumber,
                        })}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
                      {new Date(latestVersionInfo.createdAt).toLocaleString()}
                    </p>

                    {/* Context preview */}
                    <div className="mb-3">
                      <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                        {t("projectSnapshot.context")}
                      </div>
                      <div className="text-xs text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-700/50 rounded p-2 line-clamp-3">
                        {latestVersionInfo.context.length > 150
                          ? `${latestVersionInfo.context.slice(0, 150)}...`
                          : latestVersionInfo.context}
                      </div>
                    </div>

                    {/* Stakesholders Preview */}
                    <div>
                      <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                        {t("projectSnapshot.stakeholders")} ({latestVersionInfo.stakeholders.length})
                      </div>
                      <div className="space-y-1">
                        {latestVersionInfo.stakeholders.slice(0, 3).map((sh, index) => (
                          <div
                            key={index}
                            className="flex items-center justify-between text-xs bg-slate-100 dark:bg-slate-700/50 rounded px-2 py-1"
                          >
                            <span className="truncate">{sh.name}</span>
                            <span className="text-slate-500 flex-shrink-0 ml-2">
                              <span className="text-blue-600">{sh.leverage}</span>/
                              <span className="text-red-600">{sh.resistance}</span>/
                              <span className="text-green-600">{sh.relationship}</span>
                            </span>
                          </div>
                        ))}
                        {latestVersionInfo.stakeholders.length > 3 && (
                          <div className="text-xs text-slate-500 text-center">
                            +{latestVersionInfo.stakeholders.length - 3} more
                          </div>
                        )}
                      </div>
                    </div>
                  </button>
                </div>
              </div>
            )}

            {/* Rerun Info Banner - Shows only when a data source is selected */}
            {isRerun && (dataSource !== null || !showVersionChoice) && (
              <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4">
                <div className="flex items-start gap-3">
                  <span className="text-xl">🔄</span>
                  <div>
                    <p className="text-sm font-medium text-blue-800 dark:text-blue-200">
                      {t("editProject.rerunBannerTitle")}
                    </p>
                    <p className="text-sm text-blue-700 dark:text-blue-300 mt-1">
                      {t("editProject.rerunBannerDesc")}
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Error Message */}
            {error && (
              <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4">
                <p className="text-red-800 dark:text-red-200">{error}</p>
              </div>
            )}

            {/* Table Fields - Show only after selecting the data source */}
            {dataSource !== null && (
              <>
                {/* Project name */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
                    {t("newProject.nameLabel")} *
                  </label>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                    placeholder={t("newProject.namePlaceholder")}
                    className="w-full px-4 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                  />
                </div>

                {/* Project background */}
                <div>
                  <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
                    {t("newProject.contextLabel")} *
                  </label>
                  <textarea
                    value={context}
                    readOnly={project?.reasoning_mode === "linear" && Boolean(project?.linear_input)}
                    onChange={(e) => setContext(e.target.value)}
                    required
                    rows={6}
                    placeholder={t("newProject.contextPlaceholder")}
                    className="w-full px-4 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                  />
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                    {project?.linear_input ? t("kgReasoning.savedInputNotice") : t("newProject.contextHelp")}
                  </p>
                </div>

                {/* New linear initialization has no interpersonal scores. */}
                {!project?.linear_input && <div>
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <h3 className="text-sm font-medium text-slate-700 dark:text-slate-300">
                        {t("newProject.stakeholdersLabel")} *
                      </h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                        {t("newProject.stakeholdersHelp")}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={addStakeholder}
                      className="px-3 py-1 text-sm bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors"
                    >
                      + {t("newProject.addStakeholder")}
                    </button>
                  </div>

                  <div className="space-y-4">
                    {stakeholders.map((stakeholder, index) => (
                      <div
                        key={index}
                        className="border border-slate-200 dark:border-slate-700 rounded-lg p-4"
                      >
                        <div className="flex items-start justify-between mb-3">
                          <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
                            {t("newProject.stakeholderNumber", { number: index + 1 })}
                          </h4>
                          {stakeholders.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeStakeholder(index)}
                              className="text-red-600 hover:text-red-700 text-sm"
                            >
                              {t("common.delete")}
                            </button>
                          )}
                        </div>

                        <div className="space-y-3">
                          {/* Name */}
                          <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
                              {t("newProject.nameOrOrg")} *
                            </label>
                            <input
                              type="text"
                              value={stakeholder.name}
                              onChange={(e) =>
                                updateStakeholder(index, "name", e.target.value)
                              }
                              placeholder={t("newProject.nameOrOrgPlaceholder")}
                              className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                            />
                          </div>

                          <div className="grid grid-cols-3 gap-3">
                            {/* Leverage */}
                            <div>
                              <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
                                {t("newProject.leverage")}
                              </label>
                              <input
                                type="number"
                                min="0"
                                max="10"
                                value={stakeholder.leverage}
                                onChange={(e) => {
                                  const value = e.target.value === "" ? 0 : parseFloat(e.target.value);
                                  updateStakeholder(index, "leverage", value);
                                }}
                                className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                              />
                            </div>

                            {/* Resistance */}
                            <div>
                              <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
                                {t("newProject.resistance")}
                              </label>
                              <input
                                type="number"
                                min="0"
                                max="10"
                                value={stakeholder.resistance}
                                onChange={(e) => {
                                  const value = e.target.value === "" ? 0 : parseFloat(e.target.value);
                                  updateStakeholder(index, "resistance", value);
                                }}
                                className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                              />
                            </div>

                            {/* Relationship */}
                            <div>
                              <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
                                {t("newProject.relationship")}
                              </label>
                              <input
                                type="number"
                                min="0"
                                max="10"
                                value={stakeholder.relationship}
                                onChange={(e) => {
                                  const value = e.target.value === "" ? 0 : parseFloat(e.target.value);
                                  updateStakeholder(index, "relationship", value);
                                }}
                                className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                              />
                            </div>
                          </div>

                          {/* Hidden Agenda */}
                          <div>
                            <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
                              {t("newProject.hiddenAgenda")}
                            </label>
                            <input
                              type="text"
                              value={stakeholder.hidden_agenda || ""}
                              onChange={(e) =>
                                updateStakeholder(
                                  index,
                                  "hidden_agenda",
                                  e.target.value
                                )
                              }
                              placeholder={t("newProject.hiddenAgendaPlaceholder")}
                              className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
                            />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>}

                {/* Submit button */}
                <div className="flex items-center justify-end gap-3 pt-6 border-t border-slate-200 dark:border-slate-700">
                  <button
                    type="button"
                    onClick={handleCancel}
                    disabled={submitting}
                    className="px-6 py-2 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors disabled:opacity-50"
                  >
                    {t("common.cancel")}
                  </button>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:bg-slate-400 disabled:cursor-not-allowed font-medium"
                  >
                    {submitting
                      ? t("editProject.saving")
                      : isRerun
                        ? t("editProject.saveAndRun")
                        : t("editProject.save")}
                  </button>
                </div>
              </>
            )}
          </form>
        </div>
      </main>

      {/* Fullscreen load mask */}
      <FullScreenLoader
        isVisible={showFullScreenLoader}
        currentStage={currentLoadingStage}
        stages={SAVE_AND_RUN_STAGES}
      />
    </div>
  );
}
