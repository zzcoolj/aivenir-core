"use client";

import React from "react";

/**
 * Loating Spinner Component
 *
 :: Rotation indicator to display loading status
 */

interface SpinnerProps {
  size?: "sm" | "md" | "lg";
  color?: string;
  className?: string;
}

const sizeMap = {
  sm: "h-4 w-4 border-2",
  md: "h-8 w-8 border-3",
  lg: "h-12 w-12 border-4",
};

export const Spinner: React.FC<SpinnerProps> = ({
  size = "md",
  color = "border-blue-600",
  className = "",
}) => {
  return (
    <div
      className={`animate-spin rounded-full border-t-transparent ${sizeMap[size]} ${color} ${className}`}
      role="status"
      aria-label="Loading"
    >
      <span className="sr-only">Loading...</span>
    </div>
  );
};

/**
 :: Fullscreen load overlay
 */
interface LoadingOverlayProps {
  message?: string;
}

export const LoadingOverlay: React.FC<LoadingOverlayProps> = ({
  message = "Loading...",
}) => {
  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 backdrop-blur-sm">
      <div className="bg-white rounded-lg p-8 flex flex-col items-center gap-4 shadow-2xl">
        <Spinner size="lg" />
        <p className="text-gray-700 text-lg font-medium">{message}</p>
      </div>
    </div>
  );
};

/**
 :: Inline loading status
 */
interface LoadingInlineProps {
  message?: string;
  size?: "sm" | "md" | "lg";
}

export const LoadingInline: React.FC<LoadingInlineProps> = ({
  message = "Loading...",
  size = "sm",
}) => {
  return (
    <div className="flex items-center gap-2">
      <Spinner size={size} />
      <span className="text-gray-600">{message}</span>
    </div>
  );
};

/**
 * Button Loading State
 */
interface ButtonSpinnerProps {
  loading: boolean;
  children: React.ReactNode;
  className?: string;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit" | "reset";
}

export const ButtonWithLoading: React.FC<ButtonSpinnerProps> = ({
  loading,
  children,
  className = "",
  onClick,
  disabled = false,
  type = "button",
}) => {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      className={`relative inline-flex items-center justify-center gap-2 ${
        disabled || loading ? "opacity-60 cursor-not-allowed" : ""
      } ${className}`}
    >
      {loading && (
        <Spinner size="sm" className="absolute left-4" />
      )}
      <span className={loading ? "ml-6" : ""}>{children}</span>
    </button>
  );
};
