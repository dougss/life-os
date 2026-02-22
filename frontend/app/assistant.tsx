"use client";

import { useMemo, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  AssistantRuntimeProvider,
  useLocalRuntime,
  ExportedMessageRepository,
} from "@assistant-ui/react";
import type {
  ChatModelAdapter,
  ChatModelRunResult,
  ThreadHistoryAdapter,
  ToolCallMessagePart,
} from "@assistant-ui/react";
import { fetchMessages, streamChat, resumeChat } from "@/lib/chatApi";
import type { SSEEvent, ThreadMessage } from "@/lib/chatApi";
import { Thread } from "@/components/assistant-ui/thread";
import { useInterruptStore, type InterruptDecision } from "@/store/interrupt";

function waitForDecision(
  threadId: string,
  interrupt: SSEEvent,
): Promise<InterruptDecision> {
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
}

interface ProcessResult {
  fullText: string;
  toolCalls: ToolCallMessagePart[];
  interrupt: SSEEvent | null;
}

async function* processStream(
  stream: AsyncGenerator<SSEEvent>,
  initialText: string,
  initialToolCalls: ToolCallMessagePart[],
  abortSignal?: AbortSignal,
): AsyncGenerator<ChatModelRunResult, ProcessResult> {
  let fullText = initialText;
  const toolCalls = [...initialToolCalls];
  let interrupt: SSEEvent | null = null;

  for await (const event of stream) {
    if (abortSignal?.aborted) break;

    switch (event.type) {
      case "message_chunk":
        fullText += event.content || "";
        yield {
          content: [{ type: "text" as const, text: fullText }, ...toolCalls],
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
          content: [{ type: "text" as const, text: fullText }, ...toolCalls],
        };
        break;

      case "tool_result": {
        const idx = toolCalls.findIndex((t) => t.toolCallId === event.call_id);
        if (idx !== -1) {
          toolCalls[idx] = { ...toolCalls[idx], result: event.content };
        }
        yield {
          content: [{ type: "text" as const, text: fullText }, ...toolCalls],
        };
        break;
      }

      case "interrupt_request":
        interrupt = event;
        break;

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

  return { fullText, toolCalls, interrupt };
}

function createAdapter(
  threadId: string,
  onComplete?: () => void,
): ChatModelAdapter {
  return {
    async *run({ messages, abortSignal }): AsyncGenerator<ChatModelRunResult> {
      const lastMessage = messages[messages.length - 1];
      if (!lastMessage || lastMessage.role !== "user") return;

      const textParts = lastMessage.content.filter(
        (p): p is { type: "text"; text: string } => p.type === "text",
      );
      const userText = textParts.map((p) => p.text).join("\n");
      if (!userText) return;

      const gen = processStream(
        streamChat(userText, threadId),
        "",
        [],
        abortSignal,
      );

      let result = await gen.next();
      while (!result.done) {
        yield result.value;
        result = await gen.next();
      }

      let { fullText, toolCalls, interrupt } = result.value;

      while (interrupt) {
        const decision = await waitForDecision(threadId, interrupt);

        const resumeGen = processStream(
          resumeChat(threadId, decision.decision, decision.editedArgs),
          fullText,
          toolCalls,
          abortSignal,
        );

        let resumeResult = await resumeGen.next();
        while (!resumeResult.done) {
          yield resumeResult.value;
          resumeResult = await resumeGen.next();
        }

        fullText = resumeResult.value.fullText;
        toolCalls = resumeResult.value.toolCalls;
        interrupt = resumeResult.value.interrupt;
      }

      onComplete?.();

      return {
        content: [{ type: "text" as const, text: fullText }, ...toolCalls],
      };
    },
  };
}

function convertToThreadMessage(msg: ThreadMessage) {
  if (msg.role === "tool") return null;
  return {
    role: msg.role as "user" | "assistant",
    content: [{ type: "text" as const, text: msg.content }],
    id: msg.id,
    createdAt: new Date(msg.created_at),
  };
}

interface AssistantProps {
  threadId: string;
}

export function Assistant({ threadId }: AssistantProps) {
  const queryClient = useQueryClient();
  const queryClientRef = useRef(queryClient);
  queryClientRef.current = queryClient;

  const adapter = useMemo(
    () =>
      createAdapter(threadId, () => {
        queryClientRef.current.invalidateQueries({ queryKey: ["threads"] });
      }),
    [threadId],
  );

  const historyAdapter = useMemo<ThreadHistoryAdapter>(
    () => ({
      async load() {
        const messages = await fetchMessages(threadId);
        const converted = messages
          .map(convertToThreadMessage)
          .filter(Boolean) as Array<{
          role: "user" | "assistant";
          content: Array<{ type: "text"; text: string }>;
          id: string;
          createdAt: Date;
        }>;
        return ExportedMessageRepository.fromArray(converted);
      },
      async append() {
        // Messages are persisted server-side via dual-write
      },
    }),
    [threadId],
  );

  const runtime = useLocalRuntime(adapter, {
    adapters: { history: historyAdapter },
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Thread />
    </AssistantRuntimeProvider>
  );
}
