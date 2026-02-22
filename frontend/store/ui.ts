import { create } from "zustand";

interface UIStore {
  sidebarOpen: boolean;
  desktopSidebarVisible: boolean;
  selectedThreadId: string | null;
  setSidebarOpen: (open: boolean) => void;
  toggleDesktopSidebar: () => void;
  setSelectedThread: (id: string | null) => void;
}

export const useUIStore = create<UIStore>((set) => ({
  sidebarOpen: false,
  desktopSidebarVisible: true,
  selectedThreadId: null,
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  toggleDesktopSidebar: () =>
    set((s) => ({ desktopSidebarVisible: !s.desktopSidebarVisible })),
  setSelectedThread: (id) => set({ selectedThreadId: id }),
}));
