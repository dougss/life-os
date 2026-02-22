import { ChatLayout } from "@/components/chat/ChatLayout";

interface ChatPageProps {
  params: Promise<{ threadId: string }>;
}

export default async function ChatPage({ params }: ChatPageProps) {
  const { threadId } = await params;

  return <ChatLayout threadId={threadId} />;
}
