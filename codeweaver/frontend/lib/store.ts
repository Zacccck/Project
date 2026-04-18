import { create } from "zustand";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface AgentLog {
  status: string;
  agent: string;
  message: string;
  timestamp: string;
  data?: Record<string, unknown>;
}

export interface GeneratedCode {
  frontend: Record<string, string>;
  backend: Record<string, string>;
}

interface CodeWeaverState {
  // Prompt
  prompt: string;
  setPrompt: (p: string) => void;

  // Project
  projectId: string;
  setProjectId: (id: string) => void;

  // Loading & connection
  isLoading: boolean;
  setIsLoading: (v: boolean) => void;
  connectionState: "idle" | "connecting" | "connected" | "error";
  setConnectionState: (s: CodeWeaverState["connectionState"]) => void;
  errorMessage: string;
  setErrorMessage: (m: string) => void;

  // Logs
  logs: AgentLog[];
  addLog: (log: AgentLog) => void;
  clearLogs: () => void;

  // Generated code
  generatedCode: GeneratedCode;
  setGeneratedCode: (code: GeneratedCode) => void;
  showCode: boolean;
  setShowCode: (v: boolean) => void;

  // Selected file in code viewer
  selectedFile: string | null;
  selectedCode: string;
  selectFile: (fileKey: string, code: string) => void;

  // Plan review (HITL)
  pendingPlan: Record<string, unknown> | null;
  showPlanReview: boolean;
  setPendingPlan: (plan: Record<string, unknown>) => void;
  dismissPlanReview: () => void;

  // Reset for new generation
  resetForNewGeneration: () => void;
}

// ---------------------------------------------------------------------------
// Store
// ---------------------------------------------------------------------------

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8080";
const AI_ENGINE_BASE =
  process.env.NEXT_PUBLIC_AI_ENGINE_BASE || "http://localhost:8000";

export { API_BASE, AI_ENGINE_BASE };

export const useStore = create<CodeWeaverState>((set) => ({
  prompt: "",
  setPrompt: (prompt) => set({ prompt }),

  projectId: "",
  setProjectId: (projectId) => set({ projectId }),

  isLoading: false,
  setIsLoading: (isLoading) => set({ isLoading }),

  connectionState: "idle",
  setConnectionState: (connectionState) => set({ connectionState }),

  errorMessage: "",
  setErrorMessage: (errorMessage) => set({ errorMessage }),

  logs: [],
  addLog: (log) => set((s) => ({ logs: [...s.logs, log] })),
  clearLogs: () => set({ logs: [] }),

  generatedCode: { frontend: {}, backend: {} },
  setGeneratedCode: (generatedCode) => set({ generatedCode }),

  showCode: false,
  setShowCode: (showCode) => set({ showCode }),

  selectedFile: null,
  selectedCode: "",
  selectFile: (selectedFile, selectedCode) =>
    set({ selectedFile, selectedCode }),

  pendingPlan: null,
  showPlanReview: false,
  setPendingPlan: (pendingPlan) => set({ pendingPlan, showPlanReview: true }),
  dismissPlanReview: () => set({ pendingPlan: null, showPlanReview: false }),

  resetForNewGeneration: () =>
    set({
      logs: [],
      projectId: "",
      errorMessage: "",
      generatedCode: { frontend: {}, backend: {} },
      showCode: false,
      selectedFile: null,
      selectedCode: "",
      pendingPlan: null,
      showPlanReview: false,
    }),
}));
