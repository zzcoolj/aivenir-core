"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import apiClient, { ParameterDefinition } from "@/lib/api";

type Definitions = {
  fields: Record<string, ParameterDefinition>;
  brief: { step_scale: string; as_of: string; horizon: string };
};

export default function LinearRuntimeSettings({ projectId, onSaved }: {
  projectId: string;
  onSaved: () => void;
}) {
  const t = useTranslations("linear.runtimeSettings");
  const [definition, setDefinition] = useState<Definitions | null>(null);
  const [values, setValues] = useState<Record<string, number>>({});
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiClient.getLinearParameterDefinitions(projectId),
      apiClient.getLinearStatus(projectId),
    ]).then(([schema, status]) => {
      if (!schema.fields || !schema.brief) throw new Error(t("error"));
      if (!active) return;
      setDefinition(schema);
      const config = status.config;
      setValues(Object.fromEntries(Object.entries(schema.fields).map(([key, spec]) => [
        key, Number(config?.[key as keyof typeof config] ?? spec.default),
      ])));
    }).catch(error => {
      if (active) setMessage(error.message);
    });
    return () => { active = false; };
  }, [projectId, t]);

  return <details className="mt-4 border-t pt-3">
    <summary className="cursor-pointer font-medium">{t("title")}</summary>
    <p className="text-xs text-slate-500 my-2">{t("help")}</p>
    {definition && <>
      <p className="text-sm mb-2">
        {t("interval")}: {definition.brief.step_scale} · {definition.brief.as_of} → {definition.brief.horizon}
      </p>
      <form className="space-y-3" onSubmit={async event => {
        event.preventDefault();
        setSaving(true);
        setMessage("");
        try {
          await apiClient.updateLinearConfig(projectId, values);
          setMessage(t("saved"));
          onSaved();
        } catch (error) {
          setMessage(error instanceof Error ? error.message : t("error"));
        } finally {
          setSaving(false);
        }
      }}>
        {Object.entries(definition.fields).map(([key, spec]) => <label key={key} className="block text-sm">
          <span>{t(key)}</span>
          <code className="block text-xs">{key}</code>
          <input className="w-full rounded border bg-transparent p-2" type="number" required
            min={spec.minimum} max={spec.maximum} value={values[key] ?? spec.default}
            onChange={event => setValues({ ...values, [key]: Number(event.target.value) })} />
        </label>)}
        <button className="px-3 py-2 rounded bg-blue-600 text-white" disabled={saving}>
          {saving ? t("saving") : t("save")}
        </button>
      </form>
    </>}
    <p role="status" className="text-sm mt-2">{message}</p>
  </details>;
}
