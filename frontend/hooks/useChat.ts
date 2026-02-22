"use client";

import { useState, useCallback } from "react";
import {
  streamChat,
  resumeChat,
  type ChatMessage,
  type SSEEvent,
} from "@/lib/chatApi";
import { useInterruptStore, type InterruptDecision } from "@/store/interrupt";

export function useChat(threadId: string) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const appendChunk = useCallback((content: string) => {
    setMessages((prev) => {
      const updated = [...prev];
      const last = updated[updated.length - 1];
      if (last?.role === "assistant") {
        updated[updated.length - 1] = {
          ...last,
          content: last.content + content,
        };
      }
      return updated;
    });
  }, []);

  const processEvents = useCallback(
    async (
      stream: AsyncGenerator<SSEEvent>,
    ): Promise<SSEEvent | null> => {
      let interrupt: SSEEvent | null = null;

      for await (const event of stream) {
        switch (event.type) {
          case "message_chunk":
            appendChunk(event.content || "");
            break;

          case "interrupt_request":
            interrupt = event;
            break;

          case "error":
            setError(event.message || "Unknown error");
            break;

          case "done":
            break;
        }
      }

      return interrupt;
    },
    [appendChunk],
  );

  const waitForDecision = useCallback(
    (interrupt: SSEEvent): Promise<InterruptDecision> => {
      return new Promise<InterruptDecision>((resolve) => {
        useInterruptStore.getState().setPending(
          {
            threadId,
            interruptId: interrupt.interrupt_id || "",
            toolName: interrupt.tool_name || "unknown",
            toolArgs: (interrupt.tool_args || {}) as Record<string, unknown>,
            description: interrupt.description || "",
          },
          resolve,
        );
      });
    },
    [threadId],
  );

  const sendMessage = useCallback(
    async (content: string) => {
      setError(null);
      setIsStreaming(true);

      setMessages((prev) => [...prev, { role: "user", content }]);
      setMessages((prev) => [...prev, { role: "assistant", content: "" }]);

      try {
        let interrupt = await processEvents(streamChat(content, threadId));

        while (interrupt) {
          const decision = await waitForDecision(interrupt);
          setMessages((prev) => [...prev, { role: "assistant", content: "" }]);
          interrupt = await processEvents(
            resumeChat(threadId, decision.decision, decision.editedArgs),
          );
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Connection error");
      } finally {
        setIsStreaming(false);
      }
    },
    [threadId, processEvents, waitForDecision],
  );

  return { messages, isStreaming, error, sendMessage };
}
