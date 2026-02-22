"use client";

import { Sidebar } from "@/components/sidebar/Sidebar";
import { Assistant } from "@/app/assistant";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { useUIStore } from "@/store/ui";
import { MenuIcon, PanelLeftCloseIcon, PanelLeftIcon } from "lucide-react";

interface ChatLayoutProps {
  threadId: string;
}

export function ChatLayout({ threadId }: ChatLayoutProps) {
  const {
    sidebarOpen,
    setSidebarOpen,
    desktopSidebarVisible,
    toggleDesktopSidebar,
  } = useUIStore();

  return (
    <>
      {/* Desktop sidebar */}
      {desktopSidebarVisible && (
        <div className="hidden w-64 shrink-0 flex-col border-r bg-background md:flex">
          <Sidebar />
          <div className="border-t p-2">
            <Button
              variant="ghost"
              size="icon"
              className="size-8 text-muted-foreground"
              onClick={toggleDesktopSidebar}
            >
              <PanelLeftCloseIcon className="size-4" />
            </Button>
          </div>
        </div>
      )}

      {/* Mobile sidebar (Sheet) */}
      <Sheet open={sidebarOpen} onOpenChange={setSidebarOpen}>
        <SheetContent side="left" className="w-64 p-0" showCloseButton={false}>
          <SheetTitle className="sr-only">Menu</SheetTitle>
          <Sidebar />
        </SheetContent>
      </Sheet>

      <main className="flex flex-1 flex-col overflow-hidden">
        {/* Mobile header */}
        <div className="flex items-center gap-2 border-b p-3 md:hidden">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setSidebarOpen(true)}
          >
            <MenuIcon className="size-5" />
          </Button>
          <span className="font-semibold">Life OS</span>
        </div>

        {/* Desktop header (when sidebar collapsed) */}
        {!desktopSidebarVisible && (
          <div className="hidden items-center gap-2 border-b p-3 md:flex">
            <Button variant="ghost" size="icon" onClick={toggleDesktopSidebar}>
              <PanelLeftIcon className="size-5" />
            </Button>
            <span className="text-sm font-semibold text-muted-foreground">
              Life OS
            </span>
          </div>
        )}

        <div className="flex-1 overflow-hidden">
          <Assistant threadId={threadId} />
        </div>
      </main>
    </>
  );
}
