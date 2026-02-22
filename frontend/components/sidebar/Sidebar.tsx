"use client";

import {
  useThreads,
  useCreateThread,
  useDeleteThread,
} from "@/hooks/useThreads";
import { useUIStore } from "@/store/ui";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useRouter } from "next/navigation";
import { MessageCircleIcon, Trash2Icon } from "lucide-react";

export function Sidebar() {
  const { data: threads, isLoading } = useThreads();
  const createThread = useCreateThread();
  const deleteThread = useDeleteThread();
  const { selectedThreadId, setSelectedThread, setSidebarOpen } = useUIStore();
  const router = useRouter();

  const handleNewChat = async () => {
    const result = await createThread.mutateAsync();
    setSelectedThread(result.thread_id);
    setSidebarOpen(false);
    router.push(`/chat/${result.thread_id}`);
  };

  const handleSelectThread = (threadId: string) => {
    setSelectedThread(threadId);
    setSidebarOpen(false);
    router.push(`/chat/${threadId}`);
  };

  const handleDeleteThread = async (e: React.MouseEvent, threadId: string) => {
    e.stopPropagation();
    await deleteThread.mutateAsync(threadId);
    if (selectedThreadId === threadId) {
      handleNewChat();
    }
  };

  return (
    <div className="flex h-full flex-col bg-background">
      <div className="border-b p-4">
        <h1 className="text-lg font-semibold">Life OS</h1>
        <Button onClick={handleNewChat} className="mt-2 w-full" size="sm">
          + Nova conversa
        </Button>
      </div>

      <ScrollArea className="flex-1">
        <div className="space-y-1 p-2">
          {isLoading &&
            Array.from({ length: 4 }).map((_, i) => (
              <div
                key={i}
                className="h-9 animate-pulse rounded-md bg-muted"
                style={{ animationDelay: `${i * 100}ms` }}
              />
            ))}
          {!isLoading && threads?.length === 0 && (
            <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
              <MessageCircleIcon className="size-8 text-muted-foreground/50" />
              <p className="text-sm text-muted-foreground">
                Nenhuma conversa ainda.
              </p>
              <p className="text-xs text-muted-foreground/70">
                Comece uma nova conversa!
              </p>
            </div>
          )}
          {threads?.map((thread) => (
            <button
              key={thread.thread_id}
              onClick={() => handleSelectThread(thread.thread_id)}
              className={`group flex w-full items-center gap-2 truncate rounded-md px-3 py-2 text-left text-sm ${
                selectedThreadId === thread.thread_id
                  ? "bg-accent text-accent-foreground"
                  : "hover:bg-accent/50"
              }`}
            >
              <span className="flex-1 truncate">
                {thread.title ||
                  thread.first_message?.slice(0, 40) ||
                  "Nova conversa"}
              </span>
              {thread.message_count > 0 && (
                <span className="shrink-0 text-xs text-muted-foreground">
                  {thread.message_count}
                </span>
              )}
              <span
                role="button"
                tabIndex={0}
                onClick={(e) => handleDeleteThread(e, thread.thread_id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter")
                    handleDeleteThread(
                      e as unknown as React.MouseEvent,
                      thread.thread_id,
                    );
                }}
                className="shrink-0 opacity-0 transition-opacity group-hover:opacity-100"
              >
                <Trash2Icon className="size-3.5 text-muted-foreground hover:text-destructive" />
              </span>
            </button>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}
