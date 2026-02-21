"use client";

import { useThreads, useCreateThread } from "@/hooks/useThreads";
import { useUIStore } from "@/store/ui";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useRouter } from "next/navigation";

export function Sidebar() {
  const { data: threads, isLoading } = useThreads();
  const createThread = useCreateThread();
  const { selectedThreadId, setSelectedThread } = useUIStore();
  const router = useRouter();

  const handleNewChat = async () => {
    const result = await createThread.mutateAsync();
    setSelectedThread(result.thread_id);
    router.push(`/chat/${result.thread_id}`);
  };

  const handleSelectThread = (threadId: string) => {
    setSelectedThread(threadId);
    router.push(`/chat/${threadId}`);
  };

  return (
    <div className="flex w-64 flex-col border-r bg-background">
      <div className="border-b p-4">
        <h1 className="text-lg font-semibold">Life OS</h1>
        <Button onClick={handleNewChat} className="mt-2 w-full" size="sm">
          + Nova conversa
        </Button>
      </div>

      <ScrollArea className="flex-1">
        <div className="space-y-1 p-2">
          {isLoading && (
            <p className="p-2 text-sm text-muted-foreground">Carregando...</p>
          )}
          {threads?.map((thread) => (
            <button
              key={thread.thread_id}
              onClick={() => handleSelectThread(thread.thread_id)}
              className={`w-full truncate rounded-md px-3 py-2 text-left text-sm ${
                selectedThreadId === thread.thread_id
                  ? "bg-accent text-accent-foreground"
                  : "hover:bg-accent/50"
              }`}
            >
              {thread.title || "Nova conversa"}
            </button>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}
