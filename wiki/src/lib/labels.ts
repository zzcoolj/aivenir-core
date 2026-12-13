import labels from "./labels.json";

export function t(key: string, values: Record<string, string | number> = {}): string {
  let value: unknown = labels;
  for (const part of key.split(".")) value = (value as Record<string, unknown>)[part];
  if (typeof value !== "string") throw new Error(`Missing Wiki label: ${key}`);
  return value.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? `{${name}}`));
}
