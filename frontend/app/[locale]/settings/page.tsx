"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import AppHeader from "@/components/AppHeader";
import apiClient, {
  JudgmentMode,
  RuntimeSettingsResponse,
  RuntimeSettingsUpdate,
} from "@/lib/api";

const EMPTY_FORM: RuntimeSettingsUpdate = {
  generation_model: "",
  judgment_model: "",
  jev_model: "",
  judgment_mode: "llm",
};

function toForm(settings: RuntimeSettingsResponse): RuntimeSettingsUpdate {
  return {
    linear: settings.linear.values,
    search_provider: settings.search.provider,
    generation_model: settings.models.generation_model,
    judgment_model: settings.models.judgment_model,
    jev_model: settings.models.jev_model,
    judgment_mode: settings.models.judgment_mode,
  };
}

export default function SettingsPage() {
  const t = useTranslations("settings");
  const [settings, setSettings] = useState<RuntimeSettingsResponse | null>(null);
  const [form, setForm] = useState<RuntimeSettingsUpdate>(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const loadSettings = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await apiClient.getRuntimeSettings();
      setSettings(data);
      setForm(toForm(data));
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : t("errors.load"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const updateField = <K extends keyof RuntimeSettingsUpdate>(key: K, value: RuntimeSettingsUpdate[K]) => {
    setSaved(false);
    setForm((current) => ({ ...current, [key]: value }));
  };

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!settings?.write_access) return;
    try {
      setSaving(true);
      setError(null);
      const data = await apiClient.updateRuntimeSettings(form);
      setSettings(data);
      setForm(toForm(data));
      setSaved(true);
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : t("errors.save"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="app-page">
      <AppHeader />
      <main className="app-shell app-main settings-page">
        <div className="page-heading settings-page__heading">
          <div>
            <p className="eyebrow">{t("eyebrow")}</p>
            <h1 className="page-heading__title">{t("title")}</h1>
            <p className="settings-page__intro">{t("intro")}</p>
          </div>
          <span className="settings-scope">{t("localScope")}</span>
        </div>

        {loading ? (
          <div className="settings-loading">{t("loading")}</div>
        ) : error && !settings ? (
          <section className="settings-error" aria-live="polite">
            <p>{error}</p>
            <button type="button" className="button" onClick={loadSettings}>{t("retry")}</button>
          </section>
        ) : settings ? (
          <form onSubmit={save} className="settings-grid">
            <section className="settings-card settings-card--connection">
              <div className="settings-card__header">
                <div>
                  <p className="settings-card__kicker">{t("connection.kicker")}</p>
                  <h2>{t("connection.title")}</h2>
                </div>
                <span className={settings.connection.api_key_configured ? "status-pill is-ready" : "status-pill is-warning"}>
                  {settings.connection.api_key_configured ? t("connection.ready") : t("connection.missingKey")}
                </span>
              </div>
              <p className="settings-card__body">{t("connection.description")}</p>
              <div className="settings-note">
                <span aria-hidden="true">⌘</span>
                <span>{t("connection.keyNote")}</span>
              </div>
            </section>

            <section className="settings-card settings-card--models">
              <div className="settings-card__header">
                <div>
                  <p className="settings-card__kicker">{t("models.kicker")}</p>
                  <h2>{t("models.title")}</h2>
                </div>
              </div>
              <p className="settings-card__body">{t("models.description")}</p>

              <label className="settings-field">
                <span>{t("models.generation.label")}</span>
                <input
                  value={form.generation_model}
                  onChange={(event) => updateField("generation_model", event.target.value)}
                  placeholder={t("models.generation.placeholder")}
                  disabled={!settings.write_access}
                  autoComplete="off"
                />
                <small>{t("models.generation.help")}</small>
              </label>

              <label className="settings-field">
                <span>{t("models.judgment.label")}</span>
                <input
                  value={form.judgment_model}
                  onChange={(event) => updateField("judgment_model", event.target.value)}
                  placeholder={t("models.judgment.placeholder")}
                  disabled={!settings.write_access}
                  autoComplete="off"
                />
                <small>{t("models.judgment.help")}</small>
              </label>
            </section>

            <section className="settings-card settings-card--judgment">
              <div className="settings-card__header">
                <div>
                  <p className="settings-card__kicker">{t("judgment.kicker")}</p>
                  <h2>{t("judgment.title")}</h2>
                </div>
              </div>
              <fieldset className="mode-list" disabled={!settings.write_access}>
                {(["llm", "jev", "compare"] as JudgmentMode[]).map((mode) => (
                  <label key={mode} className={form.judgment_mode === mode ? "mode-option is-selected" : "mode-option"}>
                    <input
                      type="radio"
                      name="judgment-mode"
                      value={mode}
                      checked={form.judgment_mode === mode}
                      onChange={() => updateField("judgment_mode", mode)}
                    />
                    <span>
                      <strong>{t(`judgment.modes.${mode}.title`)}</strong>
                      <small>{t(`judgment.modes.${mode}.description`)}</small>
                    </span>
                  </label>
                ))}
              </fieldset>
              <label className="settings-field">
                <span>{t("judgment.jev.label")}</span>
                <input
                  value={form.jev_model}
                  onChange={(event) => updateField("jev_model", event.target.value)}
                  placeholder={t("judgment.jev.placeholder")}
                  disabled={!settings.write_access}
                  autoComplete="off"
                />
                <small>{t("judgment.jev.help")}</small>
              </label>
              {(
                <p className="settings-callout">{t("judgment.notActive")}</p>
              )}
            </section>

            <section className="settings-card">
              <h2>{t("linearParameters.title")}</h2>
              <label className="settings-field"><span>{t("linearParameters.searchProvider")}</span>
                <select value={form.search_provider} disabled={!settings.write_access}
                  onChange={event=>updateField("search_provider", event.target.value as "tavily" | "exa")}>
                  {settings.search.choices.map(provider=><option key={provider} value={provider}>{provider}</option>)}
                </select><small>{t("linearParameters.searchProviderHelp")}</small>
              </label>
              <p className="settings-card__body">{t("linearParameters.help")}</p>
              {Object.entries(settings.linear.definitions).map(([key, definition]) => <label className="settings-field" key={key}>
                <span>{t(`linearParameters.${key}`)}</span>
                <code>{key}</code>
                <input type="number" min={definition.minimum} max={definition.maximum}
                  step={definition.type === "integer" ? 1 : "any"} required disabled={!settings.write_access}
                  value={form.linear?.[key] ?? settings.linear.values[key]}
                  onChange={event => updateField("linear", {...form.linear, [key]: Number(event.target.value)})} />
                <small>{t("linearParameters.range", {min:definition.minimum, max:definition.maximum, default:definition.default})}</small>
              </label>)}
            </section>

            <section className="settings-card settings-card--safeguards">
              <div className="settings-card__header">
                <div>
                  <p className="settings-card__kicker">{t("safeguards.kicker")}</p>
                  <h2>{t("safeguards.title")}</h2>
                </div>
              </div>
              <dl className="safeguard-list">
                <div><dt>{t("safeguards.requests")}</dt><dd>{settings.safeguards.max_requests_per_process}</dd></div>
                <div><dt>{t("safeguards.cost")}</dt><dd>${settings.safeguards.max_reported_cost_usd_per_process.toFixed(2)}</dd></div>
                <div><dt>{t("safeguards.concurrency")}</dt><dd>{settings.safeguards.max_concurrency}</dd></div>
                <div><dt>{t("safeguards.retries")}</dt><dd>{settings.safeguards.transient_retry_attempts}</dd></div>
                <div><dt>{t("linearParameters.maxInput")}</dt><dd>{settings.safeguards.max_input_chars}</dd></div>
                <div><dt>{t("linearParameters.maxOutput")}</dt><dd>{settings.safeguards.max_output_tokens}</dd></div>
                <div><dt>{t("linearParameters.retryDelay")}</dt><dd>{settings.safeguards.transient_retry_delay_seconds}s</dd></div>
                <div><dt>{t("linearParameters.uncertainCharge")}</dt><dd>{settings.safeguards.max_uncertain_charge_events_per_process}</dd></div>
              </dl>
              <p className="settings-card__body">{t("safeguards.note")}</p>
            </section>

            <div className="settings-actions">
              <div aria-live="polite">
                {error && <span className="settings-actions__error">{error}</span>}
                {saved && <span className="settings-actions__saved">{t("saved")}</span>}
                {!settings.write_access && <span className="settings-actions__error">{t("remoteReadOnly")}</span>}
              </div>
              <button className="button button--primary" disabled={saving || !settings.write_access}>
                {saving ? t("saving") : t("save")}
              </button>
            </div>
          </form>
        ) : null}
      </main>
    </div>
  );
}
