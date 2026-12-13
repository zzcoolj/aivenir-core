import axios from "axios";
import { API_CONFIG, API_TIMEOUTS } from "@/lib/config";
import type { ChatRequest, ChatResponse, ExtractRequest, ExtractResponse, ProjectFormData } from "./types";
const client = axios.create({ baseURL: API_CONFIG.BASE_URL, headers: { "Content-Type": "application/json" }, timeout: API_CONFIG.DEFAULT_TIMEOUT });
const inputAPI = {
  async chatWithAIGuide(data: ChatRequest): Promise<ChatResponse> {
    return (await client.post("/inputs/end-state/chat", data, { timeout: API_TIMEOUTS.AI_GUIDE })).data;
  },
  async extractProjectData(data: ExtractRequest): Promise<ExtractResponse> {
    return (await client.post("/inputs/end-state/extract", data, { timeout: API_TIMEOUTS.AI_GUIDE })).data;
  },
  async createProject(data: ProjectFormData): Promise<{ id: string }> {
    return (await client.post("/projects", data)).data;
  },
};
export default inputAPI;
