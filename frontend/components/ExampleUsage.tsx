/**
 :: Example component: Show how to use error processing and loading
 *
 :: This document demonstrates best practices:
 * - ErrorBoundary usage
 :: - Toast Notification
 ?
 * - API Error handling
 */

"use client";

import React, { useState } from "react";
import { ErrorBoundary, SimpleErrorFallback } from "./ErrorBoundary";
import { useToast, ToastContainer } from "./Toast";
import {
  Spinner,
  LoadingOverlay,
  LoadingInline,
  ButtonWithLoading,
} from "./Spinner";
import {
  ProjectCardSkeleton,
  EndStateDashboardSkeleton,
  ListSkeleton,
} from "./SkeletonLoader";
import { useAPIWithToast, projectAPI, simulationAPI } from "../lib/useAPI";

/**
 * Example: Project List Component
 */
export const ProjectListExample: React.FC = () => {
  const toast = useToast();

  const {
    data: projects,
    loading,
    error,
    execute: loadProjects,
  } = useAPIWithToast(projectAPI.getProjects, toast, {
    successMessage: "Project load successful",
    showSuccessToast: false, // List of successful loads does not show last
  });

  React.useEffect(() => {
    loadProjects();
  }, []);

  return (
    <ErrorBoundary
      fallback={<SimpleErrorFallback message="Failed to load list of items" />}
    >
      <div className="p-6">
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-2xl font-bold">My project.</h2>
          <button
            onClick={() => loadProjects()}
            disabled={loading}
            className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
          >
            {loading ? <LoadingInline message="Refreshing..." /> : "Refresh"}
          </button>
        </div>

        {loading && !projects && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {Array.from({ length: 6 }).map((_, i) => (
              <ProjectCardSkeleton key={i} />
            ))}
          </div>
        )}

        {error && (
          <div className="text-center py-12">
            <SimpleErrorFallback
              message="Loading failed"
              onRetry={() => loadProjects()}
            />
          </div>
        )}

        {projects && projects.length === 0 && (
          <div className="text-center py-12 text-gray-500">
            <p>There's no project yet. Start creating the first one!</p>
          </div>
        )}

        {projects && projects.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {projects.map((project: any) => (
              <ProjectCard key={project.id} project={project} toast={toast} />
            ))}
          </div>
        )}

        <ToastContainer toasts={toast.toasts} onClose={toast.closeToast} />
      </div>
    </ErrorBoundary>
  );
};

/**
 :: Example: Project card components
 */
const ProjectCard: React.FC<{ project: any; toast: any }> = ({
  project,
  toast,
}) => {
  const [isDeleting, setIsDeleting] = useState(false);

  const handleDelete = async () => {
    if (!confirm("Are you sure you want to delete this item?")) return;

    setIsDeleting(true);
    try {
      await projectAPI.deleteProject(project.id);
      toast.success("Project deleted.");
    } catch (error) {
      toast.error("Could not delete the project. Try again.");
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="bg-white rounded-lg shadow p-6 hover:shadow-lg transition-shadow">
      <h3 className="text-xl font-semibold mb-2">{project.name}</h3>
      <p className="text-gray-600 mb-4 line-clamp-2">{project.context}</p>

      <div className="flex gap-2">
        <button className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700">
          View Details
        </button>
        <ButtonWithLoading
          loading={isDeleting}
          onClick={handleDelete}
          className="px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700"
        >
          Delete
        </ButtonWithLoading>
      </div>
    </div>
  );
};

/**
 :: Example: run simulation component
 */
export const RunSimulationExample: React.FC<{ projectId: string }> = ({
  projectId,
}) => {
  const toast = useToast();
  const [showOverlay, setShowOverlay] = useState(false);

  const {
    loading,
    execute: runSimulation,
  } = useAPIWithToast(
    () => simulationAPI.runSimulation(projectId),
    toast,
    {
      successMessage: "Simulation runs successfully!",
      errorMessage: "Simulation running failed",
    }
  );

  const handleRun = async () => {
    setShowOverlay(true);
    await runSimulation();
    setShowOverlay(false);
  };

  return (
    <ErrorBoundary>
      <div className="p-6">
        <ButtonWithLoading
          loading={loading}
          onClick={handleRun}
          className="px-6 py-3 bg-green-600 text-white rounded-lg hover:bg-green-700 font-medium"
        >
          Run simulation
        </ButtonWithLoading>

        {showOverlay && loading && (
          <LoadingOverlay message="Running simulations, which may take some time..." />
        )}

        <ToastContainer toasts={toast.toasts} onClose={toast.closeToast} />
      </div>
    </ErrorBoundary>
  );
};

/**
 :: Example: terminal dashboard component (with skeleton screens)
 */
export const EndStateDashboardExample: React.FC<{ projectId: string }> = ({
  projectId,
}) => {
  const toast = useToast();

  const {
    data: endStates,
    loading,
    error,
    execute: loadEndStates,
  } = useAPIWithToast(() => simulationAPI.getEndStates(projectId), toast, {
    showSuccessToast: false,
  });

  React.useEffect(() => {
    loadEndStates();
  }, [projectId]);

  return (
    <ErrorBoundary>
      <div className="p-6">
        <h2 className="text-2xl font-bold mb-6">Final analysis</h2>

        {loading && <EndStateDashboardSkeleton />}

        {error && (
          <SimpleErrorFallback
            message="Failed to load terminal data"
            onRetry={() => loadEndStates()}
          />
        )}

        {endStates && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {endStates.end_states?.map((endState: any) => (
              <div
                key={endState.id}
                className="bg-white rounded-lg shadow p-6"
              >
                <h3 className="text-lg font-semibold mb-2">{endState.label}</h3>
                <p className="text-gray-600 mb-3">{endState.description}</p>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-gray-500">Probability</span>
                  <span className="font-bold text-blue-600">
                    {(endState.probability * 100).toFixed(1)}%
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}

        <ToastContainer toasts={toast.toasts} onClose={toast.closeToast} />
      </div>
    </ErrorBoundary>
  );
};

/**
 :: Example: Form submission (with authentication error processing)
 */
export const CreateProjectFormExample: React.FC = () => {
  const toast = useToast();
  const [formData, setFormData] = useState({ name: "", context: "" });

  const {
    loading,
    execute: createProject,
  } = useAPIWithToast(() => projectAPI.createProject(formData), toast, {
    successMessage: "Project was successfully created!",
    onSuccess: () => {
      // Reset Forms
      setFormData({ name: "", context: "" });
    },
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    // Front-end Authentication
    if (!formData.name.trim()) {
      toast.error("Enter a project name.");
      return;
    }

    if (!formData.context.trim()) {
      toast.error("Enter the project context.");
      return;
    }

    await createProject();
  };

  return (
    <ErrorBoundary>
      <div className="max-w-2xl mx-auto p-6">
        <h2 className="text-2xl font-bold mb-6">Create a new project</h2>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Project name
            </label>
            <input
              type="text"
              value={formData.name}
              onChange={(e) =>
                setFormData({ ...formData, name: e.target.value })
              }
              className="w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              placeholder="Enter the name of the item"
              disabled={loading}
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Project background
            </label>
            <textarea
              value={formData.context}
              onChange={(e) =>
                setFormData({ ...formData, context: e.target.value })
              }
              className="w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              rows={4}
              placeholder="Describe the background and objectives of the project"
              disabled={loading}
            />
          </div>

          <ButtonWithLoading
            type="submit"
            loading={loading}
            className="w-full px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 font-medium"
          >
            Create a project
          </ButtonWithLoading>
        </form>

        <ToastContainer toasts={toast.toasts} onClose={toast.closeToast} />
      </div>
    </ErrorBoundary>
  );
};
