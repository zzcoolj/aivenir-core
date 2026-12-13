/**
 * Deletes the item confirmation dialogue box
 * A deletion confirmation method similar to GitHub; you need to enter the project name to confirm the deletion.
 */

"use client";

import { useState, useEffect } from "react";
import { useTranslations } from "next-intl";

export interface DeleteProjectDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
  projectName: string;
}

export default function DeleteProjectDialog({
  isOpen,
  onClose,
  onConfirm,
  projectName,
}: DeleteProjectDialogProps) {
  const t = useTranslations();
  const [inputValue, setInputValue] = useState("");
  const [isDeleting, setIsDeleting] = useState(false);

  // Reset Input Box
  useEffect(() => {
    if (isOpen) {
      setInputValue("");
      setIsDeleting(false);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const isConfirmEnabled = inputValue === projectName;

  const handleConfirm = async () => {
    if (!isConfirmEnabled || isDeleting) return;

    setIsDeleting(true);
    try {
      await onConfirm();
    } catch (error) {
      setIsDeleting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && isConfirmEnabled && !isDeleting) {
      handleConfirm();
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-xl max-w-lg w-full mx-4">
        {/* Header */}
        <div className="p-6 pb-4">
          <div className="flex items-start gap-4">
            <div className="w-10 h-10 rounded-full bg-red-100 dark:bg-red-900/30 flex items-center justify-center flex-shrink-0">
              <svg
                className="w-5 h-5 text-red-600 dark:text-red-400"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
                />
              </svg>
            </div>
            <div className="flex-1 min-w-0">
              <h2 className="text-xl font-semibold text-slate-900 dark:text-white">
                {t("deleteProject.title")}
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                {t("deleteProject.description")}
              </p>
            </div>
          </div>
        </div>

        {/* Content */}
        <div className="px-6 pb-4">
          {/* Warning box */}
          <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 mb-4">
            <div className="flex gap-3">
              <svg
                className="w-5 h-5 text-red-600 dark:text-red-400 flex-shrink-0 mt-0.5"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                />
              </svg>
              <div className="text-sm text-red-800 dark:text-red-200">
                <p className="font-medium">{t("deleteProject.warningTitle")}</p>
                <ul className="mt-1 list-disc list-inside text-red-700 dark:text-red-300">
                  <li>{t("deleteProject.warning1")}</li>
                  <li>{t("deleteProject.warning2")}</li>
                  <li>{t("deleteProject.warning3")}</li>
                </ul>
              </div>
            </div>
          </div>

          {/* Confirmation input */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("deleteProject.confirmLabel", { projectName })}
            </label>
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={projectName}
              disabled={isDeleting}
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg bg-white dark:bg-slate-700 text-slate-900 dark:text-white placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-red-500 focus:border-transparent disabled:opacity-50"
              autoFocus
            />
          </div>
        </div>

        {/* Footer */}
        <div className="border-t border-slate-200 dark:border-slate-700 p-6 flex items-center justify-end gap-3">
          <button
            onClick={onClose}
            disabled={isDeleting}
            className="px-4 py-2 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white transition-colors disabled:opacity-50"
          >
            {t("common.cancel")}
          </button>
          <button
            onClick={handleConfirm}
            disabled={!isConfirmEnabled || isDeleting}
            className="px-6 py-2 bg-red-600 text-white rounded-lg transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed hover:bg-red-700"
          >
            {isDeleting ? t("deleteProject.deleting") : t("deleteProject.confirmButton")}
          </button>
        </div>
      </div>
    </div>
  );
}
