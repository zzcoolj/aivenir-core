/**
 * Aivenir workbench home page with the project list and mode selector.
 */

"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations, useLocale } from "next-intl";
import { useRouter } from "@/i18n/routing";
import apiClient, { Project } from "@/lib/api";
import AppHeader from "@/components/AppHeader";
import BatchDeleteDialog from "@/components/BatchDeleteDialog";

export default function Home() {
  const t = useTranslations();
  const locale = useLocale();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();

  // Batch Selection State
  const [isSelectMode, setIsSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [showDeleteDialog, setShowDeleteDialog] = useState(false);

  const loadProjects = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await apiClient.listProjects();
      setProjects(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load projects");
      console.error("Error loading projects:", err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const handleProjectClick = (projectId: string) => {
    router.push(`/project/${projectId}`);
  };

  const handleCreateProject = () => {
    router.push("/project/new");
  };

  const handleStartTimeMachine = () => {
    router.push("/time-machine");
  };

  // Batch Selection Process Functions
  const toggleSelectMode = () => {
    setIsSelectMode(!isSelectMode);
    setSelectedIds(new Set());
  };

  const toggleProjectSelection = (projectId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    const newSelected = new Set(selectedIds);
    if (newSelected.has(projectId)) {
      newSelected.delete(projectId);
    } else {
      newSelected.add(projectId);
    }
    setSelectedIds(newSelected);
  };

  const selectAllProjects = () => {
    if (selectedIds.size === projects.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(projects.map((p) => p.id)));
    }
  };

  const handleBatchDelete = async () => {
    try {
      await apiClient.deleteProjectsBatch(
        Array.from(selectedIds)
      );
      // Refresh List of Items
      await loadProjects();
      // Exit Selection Mode
      setIsSelectMode(false);
      setSelectedIds(new Set());
      setShowDeleteDialog(false);
    } catch (err: unknown) {
      console.error("Failed to delete projects:", err);
      setShowDeleteDialog(false);
    }
  };

  const getSelectedProjectNames = () => {
    return projects
      .filter((p) => selectedIds.has(p.id))
      .map((p) => p.name);
  };

  return (
    <div className="app-page">
      <AppHeader />

      {/* Main Content */}
      <main className="app-shell app-main">
        <div className="page-heading">
          <div>
            <p className="eyebrow">{t('common.appDescription')}</p>
            <h1 className="page-heading__title">
            {t('home.title')}
            </h1>
          </div>
          <div className="flex items-center gap-3">
            {projects.length > 0 && (
              <button
                onClick={toggleSelectMode}
                className={`px-4 py-2 rounded-lg transition-colors font-medium ${
                  isSelectMode
                    ? "bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
                }`}
              >
                {isSelectMode ? t("batchDelete.cancel") : t("batchDelete.manage")}
              </button>
            )}
            {!isSelectMode && (
              <>
                <button
                  onClick={handleStartTimeMachine}
                  className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  {t('home.timeMachine')}
                </button>
                <button
                  onClick={handleCreateProject}
                  className="button button--primary"
                >
                  + {t('home.createNew')}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Select Mode Toolbar */}
        {isSelectMode && projects.length > 0 && (
          <div className="flex items-center justify-between bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4 mb-6">
            <div className="flex items-center gap-4">
              <button
                onClick={selectAllProjects}
                className="text-sm text-blue-600 dark:text-blue-400 hover:underline"
              >
                {selectedIds.size === projects.length
                  ? t("batchDelete.deselectAll")
                  : t("batchDelete.selectAll")}
              </button>
              <span className="text-sm text-slate-600 dark:text-slate-400">
                {t("batchDelete.selected", { count: selectedIds.size })}
              </span>
            </div>
            <button
              onClick={() => setShowDeleteDialog(true)}
              disabled={selectedIds.size === 0}
              className="px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {t("batchDelete.deleteSelected")}
            </button>
          </div>
        )}

        {/* Loading State */}
        {loading && (
          <div className="text-center py-12">
            <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600"></div>
            <p className="text-slate-600 dark:text-slate-400 mt-4">{t('common.loading')}</p>
          </div>
        )}

        {/* Error State */}
        {error && (
          <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 mb-6">
            <p className="text-red-800 dark:text-red-200">{t('common.error')}: {error}</p>
            <button
              onClick={loadProjects}
              className="mt-2 text-sm text-red-600 dark:text-red-400 underline"
            >
              {t('common.retry')}
            </button>
          </div>
        )}

        {/* Projects Grid */}
        {!loading && !error && (
          <>
            {projects.length === 0 ? (
              <div className="empty-state">
                <div className="empty-state__mark" aria-hidden="true">↗</div>
                <h2 className="empty-state__title">
                  {t('home.noProjects')}
                </h2>
                <p className="empty-state__body">
                  {t('home.noProjectsDesc')}
                </p>
                <button
                  onClick={handleCreateProject}
                  className="button button--primary"
                >
                  {t('home.createProject')}
                </button>
                <button
                  onClick={handleStartTimeMachine}
                  className="mt-3 text-sm text-slate-600 underline hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                >
                  {t('home.timeMachine')}
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                {projects.map((project) => (
                  <div
                    key={project.id}
                    onClick={(e) => {
                      if (isSelectMode) {
                        toggleProjectSelection(project.id, e);
                      } else {
                        handleProjectClick(project.id);
                      }
                    }}
                    className={`bg-white dark:bg-slate-800 rounded-lg border p-6 transition-all cursor-pointer ${
                      isSelectMode && selectedIds.has(project.id)
                        ? "border-blue-500 dark:border-blue-400 ring-2 ring-blue-500/20"
                        : "border-slate-200 dark:border-slate-700 hover:shadow-lg hover:border-blue-400 dark:hover:border-blue-600"
                    }`}
                  >
                    <div className="flex items-start justify-between mb-2">
                      <div className="flex items-start gap-3">
                        {isSelectMode && (
                          <div
                            onClick={(e) => toggleProjectSelection(project.id, e)}
                            className={`w-5 h-5 rounded border-2 flex items-center justify-center flex-shrink-0 mt-0.5 transition-colors ${
                              selectedIds.has(project.id)
                                ? "bg-blue-600 border-blue-600"
                                : "border-slate-300 dark:border-slate-600"
                            }`}
                          >
                            {selectedIds.has(project.id) && (
                              <svg
                                className="w-3 h-3 text-white"
                                fill="none"
                                viewBox="0 0 24 24"
                                stroke="currentColor"
                                strokeWidth={3}
                              >
                                <path
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                  d="M5 13l4 4L19 7"
                                />
                              </svg>
                            )}
                          </div>
                        )}
                        <h3 className="text-lg font-semibold text-slate-900 dark:text-white">
                          {project.name}
                        </h3>
                      </div>
                      <span
                        className={`text-xs px-2 py-0.5 rounded-full font-medium flex-shrink-0 ${
                          project.reasoning_mode === "linear"
                            ? "bg-orange-100 text-orange-700 dark:bg-orange-900/30 dark:text-orange-300"
                            : "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300"
                        }`}
                      >
                        {project.reasoning_mode === "linear"
                          ? t("modes.linear.title")
                          : t("modes.endStateFirst.title")}
                      </span>
                    </div>
                    <p className={`text-sm text-slate-600 dark:text-slate-400 mb-4 line-clamp-3 ${isSelectMode ? "ml-8" : ""}`}>
                      {project.context}
                    </p>
                    <div className={`text-xs text-slate-500 dark:text-slate-500 ${isSelectMode ? "ml-8" : ""}`}>
                      {t('home.createdAt')}{" "}
                      {new Date(project.created_at).toLocaleDateString(locale)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-200 dark:border-slate-700 mt-12">
        <div className="container mx-auto px-6 py-4 text-center text-sm text-slate-600 dark:text-slate-400">
          <p>{t('home.footer')}</p>
        </div>
      </footer>

      {/* Batch-Deletion Confirmation Dialog */}
      <BatchDeleteDialog
        isOpen={showDeleteDialog}
        onClose={() => setShowDeleteDialog(false)}
        onConfirm={handleBatchDelete}
        projectNames={getSelectedProjectNames()}
        selectedCount={selectedIds.size}
      />
    </div>
  );
}
