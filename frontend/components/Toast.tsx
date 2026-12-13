"use client";

import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";

/**
 :: Toast Notification Component
 *
 :: To show ad hoc notifications of success, errors, warnings, information, etc.
 */

export type ToastType = "success" | "error" | "warning" | "info";

export interface ToastMessage {
  id: string;
  type: ToastType;
  title?: string;
  message: string;
  duration?: number;
}

interface ToastProps {
  toast: ToastMessage;
  onClose: (id: string) => void;
}

const Toast: React.FC<ToastProps> = ({ toast, onClose }) => {
  const [isExiting, setIsExiting] = useState(false);

  useEffect(() => {
    const duration = toast.duration ?? 5000;
    if (duration > 0) {
      const timer = setTimeout(() => {
        handleClose();
      }, duration);
      return () => clearTimeout(timer);
    }
  }, [toast.duration]);

  const handleClose = () => {
    setIsExiting(true);
    setTimeout(() => {
      onClose(toast.id);
    }, 300); // Match animation duration
  };

  const typeStyles = {
    success: {
      bg: "bg-green-50",
      border: "border-green-500",
      text: "text-green-800",
      icon: "✓",
      iconBg: "bg-green-500",
    },
    error: {
      bg: "bg-red-50",
      border: "border-red-500",
      text: "text-red-800",
      icon: "✕",
      iconBg: "bg-red-500",
    },
    warning: {
      bg: "bg-yellow-50",
      border: "border-yellow-500",
      text: "text-yellow-800",
      icon: "⚠",
      iconBg: "bg-yellow-500",
    },
    info: {
      bg: "bg-blue-50",
      border: "border-blue-500",
      text: "text-blue-800",
      icon: "ℹ",
      iconBg: "bg-blue-500",
    },
  };

  const style = typeStyles[toast.type];

  return (
    <div
      className={`${
        isExiting ? "animate-slide-out-right" : "animate-slide-in-right"
      } flex items-start gap-3 p-4 rounded-lg shadow-lg border-l-4 ${
        style.bg
      } ${style.border} max-w-md w-full`}
      role="alert"
    >
      {/* Icon */}
      <div
        className={`flex-shrink-0 w-6 h-6 rounded-full ${style.iconBg} text-white flex items-center justify-center text-sm font-bold`}
      >
        {style.icon}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        {toast.title && (
          <h4 className={`font-semibold ${style.text} mb-1`}>{toast.title}</h4>
        )}
        <p className={`text-sm ${style.text}`}>{toast.message}</p>
      </div>

      {/* Close Button */}
      <button
        onClick={handleClose}
        className={`flex-shrink-0 ${style.text} hover:opacity-70 transition-opacity`}
        aria-label="Close Notification"
      >
        <svg
          className="w-5 h-5"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth="2"
          viewBox="0 0 24 24"
          stroke="currentColor"
        >
          <path d="M6 18L18 6M6 6l12 12" />
        </svg>
      </button>
    </div>
  );
};

/**
 :: Toast container component
 */
interface ToastContainerProps {
  toasts: ToastMessage[];
  onClose: (id: string) => void;
  position?:
    | "top-right"
    | "top-left"
    | "bottom-right"
    | "bottom-left"
    | "top-center"
    | "bottom-center";
}

export const ToastContainer: React.FC<ToastContainerProps> = ({
  toasts,
  onClose,
  position = "top-right",
}) => {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  const positionClasses = {
    "top-right": "top-4 right-4",
    "top-left": "top-4 left-4",
    "bottom-right": "bottom-4 right-4",
    "bottom-left": "bottom-4 left-4",
    "top-center": "top-4 left-1/2 -translate-x-1/2",
    "bottom-center": "bottom-4 left-1/2 -translate-x-1/2",
  };

  if (!mounted) return null;

  return createPortal(
    <div
      className={`fixed ${positionClasses[position]} z-50 flex flex-col gap-2 pointer-events-none`}
    >
      <div className="pointer-events-auto space-y-2">
        {toasts.map((toast) => (
          <Toast key={toast.id} toast={toast} onClose={onClose} />
        ))}
      </div>
    </div>,
    document.body
  );
};

/**
 * Toast Hook - for managing Toost in components
 */
export const useToast = () => {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const showToast = (
    type: ToastType,
    message: string,
    title?: string,
    duration?: number
  ) => {
    const id = `toast-${Date.now()}-${Math.random()}`;
    const toast: ToastMessage = {
      id,
      type,
      message,
      title,
      duration,
    };
    setToasts((prev) => [...prev, toast]);
  };

  const closeToast = (id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  };

  return {
    toasts,
    showToast,
    closeToast,
    // Easy way.
    success: (message: string, title?: string, duration?: number) =>
      showToast("success", message, title, duration),
    error: (message: string, title?: string, duration?: number) =>
      showToast("error", message, title, duration),
    warning: (message: string, title?: string, duration?: number) =>
      showToast("warning", message, title, duration),
    info: (message: string, title?: string, duration?: number) =>
      showToast("info", message, title, duration),
  };
};
