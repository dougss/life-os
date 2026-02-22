import { create } from "zustand";

export interface InterruptData {
  threadId: string;
  interruptId: string;
  toolName: string;
  toolArgs: Record<string, unknown>;
  description: string;
}

export interface InterruptDecision {
  decision: "approve" | "reject" | "edit";
  editedArgs?: Record<string, unknown>;
}

interface InterruptStore {
  pending: InterruptData | null;
  resolve: ((decision: InterruptDecision) => void) | null;
  setPending: (
    data: InterruptData,
    resolve: (decision: InterruptDecision) => void,
  ) => void;
  clear: () => void;
}

export const useInterruptStore = create<InterruptStore>((set) => ({
  pending: null,
  resolve: null,
  setPending: (data, resolve) => set({ pending: data, resolve }),
  clear: () => set({ pending: null, resolve: null }),
}));
