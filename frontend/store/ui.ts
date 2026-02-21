import { create } from "zustand";

interface UIStore {
  sidebarOpen: boolean;
  selectedThreadId: string | null;
  setSidebarOpen: (open: boolean) => void;
  setSelectedThread: (id: string | null) => void;
}

export const useUIStore = create<UIStore>((set) => ({
  sidebarOpen: true,
  selectedThreadId: null,
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  setSelectedThread: (id) => set({ selectedThreadId: id }),
}));
