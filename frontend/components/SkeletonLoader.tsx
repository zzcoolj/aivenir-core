"use client";

import React from "react";

/**
 :: Skeleton Load Component
 *
 * To display placeholders when loading content to enhance user experience
 */

interface SkeletonProps {
  className?: string;
  variant?: "text" | "rectangular" | "circular";
  width?: string | number;
  height?: string | number;
  animation?: "pulse" | "wave" | "none";
}

export const Skeleton: React.FC<SkeletonProps> = ({
  className = "",
  variant = "text",
  width,
  height,
  animation = "pulse",
}) => {
  const baseClasses = "bg-gray-200";

  const animationClasses = {
    pulse: "animate-pulse",
    wave: "animate-wave",
    none: "",
  };

  const variantClasses = {
    text: "rounded",
    rectangular: "rounded",
    circular: "rounded-full",
  };

  const style: React.CSSProperties = {
    width: width ? (typeof width === "number" ? `${width}px` : width) : "100%",
    height: height
      ? typeof height === "number"
        ? `${height}px`
        : height
      : variant === "text"
      ? "1rem"
      : "auto",
  };

  return (
    <div
      className={`${baseClasses} ${animationClasses[animation]} ${variantClasses[variant]} ${className}`}
      style={style}
      aria-hidden="true"
    />
  );
};

/**
 :: Project card Skeleton
 */
export const ProjectCardSkeleton: React.FC = () => {
  return (
    <div className="bg-white rounded-lg shadow p-6 space-y-4">
      <Skeleton variant="text" height={24} width="60%" />
      <Skeleton variant="text" height={16} width="100%" />
      <Skeleton variant="text" height={16} width="90%" />
      <div className="flex gap-2 mt-4">
        <Skeleton variant="rectangular" height={32} width={80} />
        <Skeleton variant="rectangular" height={32} width={80} />
      </div>
    </div>
  );
};

/**
 * Table Line Skeleton
 */
export const TableRowSkeleton: React.FC<{ columns: number }> = ({
  columns,
}) => {
  return (
    <tr>
      {Array.from({ length: columns }).map((_, i) => (
        <td key={i} className="px-6 py-4">
          <Skeleton variant="text" height={16} />
        </td>
      ))}
    </tr>
  );
};

/**
 :: Decision tree node, Skeleton
 */
export const DecisionNodeSkeleton: React.FC = () => {
  return (
    <div className="bg-gray-100 rounded-lg p-4 space-y-2 w-48">
      <Skeleton variant="circular" height={48} width={48} className="mx-auto" />
      <Skeleton variant="text" height={20} width="80%" className="mx-auto" />
      <Skeleton variant="text" height={16} width="60%" className="mx-auto" />
    </div>
  );
};

/**
 :: Final dashboard, Skeleton
 */
export const EndStateDashboardSkeleton: React.FC = () => {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      {Array.from({ length: 6 }).map((_, i) => (
        <div key={i} className="bg-white rounded-lg shadow p-6 space-y-3">
          <div className="flex items-center justify-between">
            <Skeleton variant="text" height={24} width="40%" />
            <Skeleton variant="rectangular" height={28} width={60} />
          </div>
          <Skeleton variant="text" height={16} width="100%" />
          <Skeleton variant="text" height={16} width="90%" />
          <div className="pt-2 border-t">
            <Skeleton variant="text" height={14} width="70%" />
          </div>
        </div>
      ))}
    </div>
  );
};

/**
 * Common List Skeleton
 */
interface ListSkeletonProps {
  items?: number;
  itemHeight?: number;
}

export const ListSkeleton: React.FC<ListSkeletonProps> = ({
  items = 5,
  itemHeight = 60,
}) => {
  return (
    <div className="space-y-3">
      {Array.from({ length: items }).map((_, i) => (
        <div
          key={i}
          className="bg-white rounded-lg shadow p-4 flex items-center gap-4"
        >
          <Skeleton variant="circular" height={40} width={40} />
          <div className="flex-1 space-y-2">
            <Skeleton variant="text" height={16} width="30%" />
            <Skeleton variant="text" height={14} width="60%" />
          </div>
          <Skeleton variant="rectangular" height={32} width={80} />
        </div>
      ))}
    </div>
  );
};

/**
 * Page Content Skeleton
 */
export const PageSkeleton: React.FC = () => {
  return (
    <div className="space-y-6 p-6">
      {/* Header */}
      <div className="space-y-2">
        <Skeleton variant="text" height={32} width="40%" />
        <Skeleton variant="text" height={20} width="60%" />
      </div>

      {/* Stats */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {Array.from({ length: 3 }).map((_, i) => (
          <div key={i} className="bg-white rounded-lg shadow p-6">
            <Skeleton variant="text" height={16} width="50%" />
            <Skeleton variant="text" height={32} width="30%" className="mt-2" />
          </div>
        ))}
      </div>

      {/* Main Content */}
      <div className="bg-white rounded-lg shadow p-6 space-y-4">
        <Skeleton variant="text" height={24} width="30%" />
        <ListSkeleton items={4} />
      </div>
    </div>
  );
};
