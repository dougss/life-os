"use client";

import { useState, useCallback } from "react";
import { streamChat, type ChatMessage } from "@/lib/chatApi";

export function useChat(threadId: string) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sendMessage = useCallback(
    async (content: string) => {
      setError(null);
      setIsStreaming(true);

      setMessages((prev) => [...prev, { role: "user", content }]);
      setMessages((prev) => [...prev, { role: "assistant", content: "" }]);

      try {
        for await (const event of streamChat(content, threadId)) {
          switch (event.type) {
            case "message_chunk":
              setMessages((prev) => {
                const updated = [...prev];
                const last = updated[updated.length - 1];
                if (last.role === "assistant") {
                  updated[updated.length - 1] = {
                    ...last,
                    content: last.content + (event.content || ""),
                  };
                }
                return updated;
              });
              break;

            case "error":
              setError(event.message || "Unknown error");
              break;

            case "done":
              break;
          }
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Connection error");
      } finally {
        setIsStreaming(false);
      }
    },
    [threadId],
  );

  return { messages, isStreaming, error, sendMessage };
}
