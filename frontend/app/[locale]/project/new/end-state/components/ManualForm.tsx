/**
 :: Manual input of form components
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { ProjectFormData, StakeholderFormData } from "../types";

interface ManualFormProps {
  formData: ProjectFormData;
  setFormData: React.Dispatch<React.SetStateAction<ProjectFormData>>;
  onSubmit: (e: React.FormEvent) => Promise<void>;
  submitting: boolean;
  error: string | null;
  onCancel: () => void;
}

export default function ManualForm({
  formData,
  setFormData,
  onSubmit,
  submitting,
  error,
  onCancel,
}: ManualFormProps) {
  const t = useTranslations();

  const addStakeholder = () => {
    setFormData((prev) => ({
      ...prev,
      stakeholders: [
        ...prev.stakeholders,
        {
          name: "",
          leverage: 5,
          resistance: 5,
          relationship: 5,
          hidden_agenda: "",
        },
      ],
    }));
  };

  const removeStakeholder = (index: number) => {
    setFormData((prev) => ({
      ...prev,
      stakeholders: prev.stakeholders.filter((_, i) => i !== index),
    }));
  };

  const updateStakeholder = (
    index: number,
    field: keyof StakeholderFormData,
    value: string | number
  ) => {
    setFormData((prev) => {
      const updated = [...prev.stakeholders];
      // Clear AI explanation (if the user has modified the corresponding number)
      if (field === "leverage" || field === "resistance" || field === "relationship") {
        const explanationKey = `_${field}Explanation` as keyof StakeholderFormData;
        updated[index] = { ...updated[index], [field]: value, [explanationKey]: undefined };
      } else {
        updated[index] = { ...updated[index], [field]: value };
      }
      return { ...prev, stakeholders: updated };
    });
  };

  return (
    <div className="max-w-4xl mx-auto">
      <form
        onSubmit={onSubmit}
        className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-6 space-y-6"
      >
        {/* Error Message */}
        {error && (
          <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4">
            <p className="text-red-800 dark:text-red-200">{error}</p>
          </div>
        )}

        {/* Project name */}
        <div>
          <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
            {t("endStateInput.newProject.nameLabel")} *
          </label>
          <input
            type="text"
            value={formData.name}
            onChange={(e) => setFormData((prev) => ({ ...prev, name: e.target.value }))}
            required
            placeholder={t("endStateInput.newProject.namePlaceholder")}
            className="w-full px-4 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
          />
        </div>

        {/* Project background */}
        <div>
          <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
            {t("endStateInput.newProject.contextLabel")} *
          </label>
          <textarea
            value={formData.context}
            onChange={(e) => setFormData((prev) => ({ ...prev, context: e.target.value }))}
            required
            rows={6}
            placeholder={t("endStateInput.newProject.contextPlaceholder")}
            className="w-full px-4 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
          />
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {t("endStateInput.newProject.contextHelp")}
          </p>
        </div>

        {/* Stakeholders */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-medium text-slate-700 dark:text-slate-300">
                {t("endStateInput.newProject.stakeholdersLabel")} *
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                {t("endStateInput.newProject.stakeholdersHelp")}
              </p>
            </div>
            <button
              type="button"
              onClick={addStakeholder}
              className="px-3 py-1 text-sm bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors"
            >
              + {t("endStateInput.newProject.addStakeholder")}
            </button>
          </div>

          <div className="space-y-4">
            {formData.stakeholders.map((stakeholder, index) => (
              <StakeholderFormCard
                key={index}
                index={index}
                stakeholder={stakeholder}
                onUpdate={updateStakeholder}
                onRemove={removeStakeholder}
                canRemove={formData.stakeholders.length > 1}
              />
            ))}
          </div>
        </div>

        {/* Submit button */}
        <div className="flex items-center justify-end gap-3 pt-6 border-t border-slate-200 dark:border-slate-700">
          <button
            type="button"
            onClick={onCancel}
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
            {submitting ? t("endStateInput.newProject.creating") : t("endStateInput.newProject.createProject")}
          </button>
        </div>
      </form>
    </div>
  );
}

// ============================================================================
// Subcomponent
// ============================================================================

interface StakeholderFormCardProps {
  index: number;
  stakeholder: StakeholderFormData;
  onUpdate: (index: number, field: keyof StakeholderFormData, value: string | number) => void;
  onRemove: (index: number) => void;
  canRemove: boolean;
}

function StakeholderFormCard({
  index,
  stakeholder,
  onUpdate,
  onRemove,
  canRemove,
}: StakeholderFormCardProps) {
  const t = useTranslations("endStateInput.newProject");
  const tCommon = useTranslations("common");

  return (
    <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-4">
      <div className="flex items-start justify-between mb-3">
        <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
          {t("stakeholderNumber", { number: index + 1 })}
        </h4>
        {canRemove && (
          <button
            type="button"
            onClick={() => onRemove(index)}
            className="text-red-600 hover:text-red-700 text-sm"
          >
            {tCommon("delete")}
          </button>
        )}
      </div>

      <div className="space-y-3">
        {/* Name */}
        <div>
          <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
            {t("nameOrOrg")} *
          </label>
          <input
            type="text"
            value={stakeholder.name}
            onChange={(e) => onUpdate(index, "name", e.target.value)}
            placeholder={t("nameOrOrgPlaceholder")}
            className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
          />
        </div>

        <div className="grid grid-cols-3 gap-3">
          {/* Leverage */}
          <NumericInput
            label={t("leverage")}
            value={stakeholder.leverage}
            explanation={stakeholder._leverageExplanation}
            onChange={(v) => onUpdate(index, "leverage", v)}
          />

          {/* Resistance */}
          <NumericInput
            label={t("resistance")}
            value={stakeholder.resistance}
            explanation={stakeholder._resistanceExplanation}
            onChange={(v) => onUpdate(index, "resistance", v)}
          />

          {/* Relationship */}
          <NumericInput
            label={t("relationship")}
            value={stakeholder.relationship}
            explanation={stakeholder._relationshipExplanation}
            onChange={(v) => onUpdate(index, "relationship", v)}
          />
        </div>

        {/* Hidden Agenda */}
        <div>
          <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1">
            {t("hiddenAgenda")}
          </label>
          <input
            type="text"
            value={stakeholder.hidden_agenda || ""}
            onChange={(e) => onUpdate(index, "hidden_agenda", e.target.value)}
            placeholder={t("hiddenAgendaPlaceholder")}
            className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
          />
        </div>
      </div>
    </div>
  );
}

interface NumericInputProps {
  label: string;
  value: number;
  explanation?: string;
  onChange: (value: number) => void;
}

function NumericInput({ label, value, explanation, onChange }: NumericInputProps) {
  const [showTooltip, setShowTooltip] = useState(false);

  return (
    <div className="relative">
      <label className="block text-xs text-slate-600 dark:text-slate-400 mb-1 flex items-center gap-1">
        {label}
        {explanation && (
          <button
            type="button"
            onMouseEnter={() => setShowTooltip(true)}
            onMouseLeave={() => setShowTooltip(false)}
            onClick={() => setShowTooltip(!showTooltip)}
            className="text-blue-500 hover:text-blue-600"
          >
            <InfoIcon className="w-3.5 h-3.5" />
          </button>
        )}
      </label>
      <input
        type="number"
        min="0"
        max="10"
        value={value}
        onChange={(e) => {
          const v = e.target.value === "" ? 0 : parseFloat(e.target.value);
          onChange(v);
        }}
        className="w-full px-3 py-2 text-sm border border-slate-300 dark:border-slate-600 rounded-md focus:ring-2 focus:ring-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
      />

      {/* Tooltip */}
      {showTooltip && explanation && (
        <div className="absolute z-10 left-0 mt-1 w-64 p-3 bg-slate-800 text-white text-xs rounded-lg shadow-lg">
          <div className="font-medium mb-1">AI Explanation:</div>
          <div className="text-slate-300">{explanation}</div>
          <div className="absolute -top-1.5 left-4 w-3 h-3 bg-slate-800 rotate-45" />
        </div>
      )}
    </div>
  );
}

function InfoIcon({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      fill="none"
      viewBox="0 0 24 24"
      strokeWidth={1.5}
      stroke="currentColor"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="m11.25 11.25.041-.02a.75.75 0 0 1 1.063.852l-.708 2.836a.75.75 0 0 0 1.063.853l.041-.021M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-3.75h.008v.008H12V8.25Z"
      />
    </svg>
  );
}
