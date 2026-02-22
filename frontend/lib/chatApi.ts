const API_URL = process.env["NEXT_PUBLIC_API_URL"] || "";

export interface ChatMessage {
  role: "user" | "assistant" | "tool";
  content: string;
  toolCalls?: Array<{
    callId: string;
    toolName: string;
    toolInput: unknown;
  }>;
}

export interface SSEEvent {
  type: string;
  content?: string;
  thread_id?: string;
  call_id?: string;
  tool_name?: string;
  tool_input?: unknown;
  tool_args?: Record<string, unknown>;
  interrupt_id?: string;
  description?: string;
  error?: string;
  message?: string;
}

async function* parseSSEStream(response: Response): AsyncGenerator<SSEEvent> {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        try {
          const data = JSON.parse(line.slice(6));
          yield data as SSEEvent;
        } catch {
          // skip malformed JSON
        }
      }
    }
  }
}

export async function* streamChat(
  message: string,
  threadId: string,
): AsyncGenerator<SSEEvent> {
  const response = await fetch(`${API_URL}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, thread_id: threadId }),
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`);
  }

  yield* parseSSEStream(response);
}

export async function* resumeChat(
  threadId: string,
  decision: string,
  editedArgs?: Record<string, unknown>,
): AsyncGenerator<SSEEvent> {
  const response = await fetch(`${API_URL}/api/chat/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      thread_id: threadId,
      decision,
      edited_args: editedArgs,
    }),
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`);
  }

  yield* parseSSEStream(response);
}

export interface Thread {
  thread_id: string;
  title: string | null;
  message_count: number;
  first_message: string | null;
  created_at: string;
  last_message_at: string | null;
}

export interface ThreadMessage {
  id: string;
  role: "user" | "assistant" | "tool" | "system";
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export async function fetchThreads(): Promise<Thread[]> {
  const res = await fetch(`${API_URL}/api/threads`);
  if (!res.ok) return [];
  const body = await res.json();
  const threads = Array.isArray(body) ? body : (body.data ?? []);
  return threads.map((t: Record<string, unknown>) => ({
    thread_id: (t.thread_id ?? t.id ?? "") as string,
    title: (t.title ?? null) as string | null,
    message_count: (t.message_count ?? 0) as number,
    first_message: (t.first_message ?? null) as string | null,
    created_at: (t.created_at ?? "") as string,
    last_message_at: (t.last_message_at ?? null) as string | null,
  }));
}

export async function fetchMessages(
  threadId: string,
): Promise<ThreadMessage[]> {
  const res = await fetch(`${API_URL}/api/threads/${threadId}/messages`);
  if (!res.ok) return [];
  const body = await res.json();
  const messages = Array.isArray(body) ? body : (body.data ?? []);
  return messages as ThreadMessage[];
}

export async function createThread(): Promise<{ thread_id: string }> {
  const res = await fetch(`${API_URL}/api/threads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (!res.ok) {
    return { thread_id: crypto.randomUUID() };
  }
  return res.json();
}

export async function deleteThread(threadId: string): Promise<void> {
  await fetch(`${API_URL}/api/threads/${threadId}`, { method: "DELETE" });
}

export async function renameThread(
  threadId: string,
  title: string,
): Promise<void> {
  await fetch(`${API_URL}/api/threads/${threadId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
}
