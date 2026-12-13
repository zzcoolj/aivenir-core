import axios from "axios";
import { API_CONFIG, API_TIMEOUTS } from "@/lib/config";
import type { Brief, Draft } from "./types";
const client = axios.create({ baseURL: API_CONFIG.BASE_URL, headers: { "Content-Type": "application/json" } });
export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
  }
  return error instanceof Error ? error.message : String(error);
}
const inputAPI = {
  async initialize(brief: Brief, background: string): Promise<Draft> {
    return (await client.post("/inputs/linear/initialize", { brief, background }, { timeout: API_TIMEOUTS.RUN_SIMULATION })).data;
  },
  async save(draft: Draft): Promise<{ id: string }> {
    return (await client.post("/inputs/linear/projects", draft)).data;
  },
};

export default inputAPI;
