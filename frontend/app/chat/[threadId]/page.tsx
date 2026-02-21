import { Assistant } from "@/app/assistant";
import { Sidebar } from "@/components/sidebar/Sidebar";

interface ChatPageProps {
  params: Promise<{ threadId: string }>;
}

export default async function ChatPage({ params }: ChatPageProps) {
  const { threadId } = await params;

  return (
    <>
      <Sidebar />
      <main className="flex-1">
        <Assistant threadId={threadId} />
      </main>
    </>
  );
}
