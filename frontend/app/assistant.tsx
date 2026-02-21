"use client";

import { useMemo } from "react";
import { AssistantRuntimeProvider, useLocalRuntime } from "@assistant-ui/react";
import type {
  ChatModelAdapter,
  ChatModelRunResult,
  ToolCallMessagePart,
} from "@assistant-ui/react";
import { streamChat } from "@/lib/chatApi";
import { Thread } from "@/components/assistant-ui/thread";

function createAdapter(threadId: string): ChatModelAdapter {
  return {
    async *run({ messages, abortSignal }): AsyncGenerator<ChatModelRunResult> {
      const lastMessage = messages[messages.length - 1];
      if (!lastMessage || lastMessage.role !== "user") return;

      const textParts = lastMessage.content.filter(
        (p): p is { type: "text"; text: string } => p.type === "text",
      );
      const userText = textParts.map((p) => p.text).join("\n");
      if (!userText) return;

      let fullText = "";
      const toolCalls: ToolCallMessagePart[] = [];

      for await (const event of streamChat(userText, threadId)) {
        if (abortSignal?.aborted) break;

        switch (event.type) {
          case "message_chunk":
            fullText += event.content || "";
            yield {
              content: [
                { type: "text" as const, text: fullText },
                ...toolCalls,
              ],
            };
            break;

          case "tool_call":
            toolCalls.push({
              type: "tool-call" as const,
              toolCallId: event.call_id || crypto.randomUUID(),
              toolName: event.tool_name || "unknown",
              args: (typeof event.tool_input === "object" &&
              event.tool_input !== null
                ? event.tool_input
                : {}) as ToolCallMessagePart["args"],
              argsText: JSON.stringify(event.tool_input || {}),
            });
            yield {
              content: [
                { type: "text" as const, text: fullText },
                ...toolCalls,
              ],
            };
            break;

          case "tool_result": {
            const idx = toolCalls.findIndex(
              (t) => t.toolCallId === event.call_id,
            );
            if (idx !== -1) {
              toolCalls[idx] = { ...toolCalls[idx], result: event.content };
            }
            yield {
              content: [
                { type: "text" as const, text: fullText },
                ...toolCalls,
              ],
            };
            break;
          }

          case "error":
            yield {
              content: [
                {
                  type: "text" as const,
                  text:
                    fullText +
                    `\n\n**Erro:** ${event.message || "Erro desconhecido"}`,
                },
                ...toolCalls,
              ],
              status: {
                type: "incomplete" as const,
                reason: "error" as const,
              },
            };
            break;

          case "done":
            break;
        }
      }

      return {
        content: [{ type: "text" as const, text: fullText }, ...toolCalls],
      };
    },
  };
}

interface AssistantProps {
  threadId: string;
}

export function Assistant({ threadId }: AssistantProps) {
  const adapter = useMemo(() => createAdapter(threadId), [threadId]);
  const runtime = useLocalRuntime(adapter);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Thread />
    </AssistantRuntimeProvider>
  );
}
