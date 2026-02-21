import { redirect } from "next/navigation";

export default function Home() {
  const threadId = crypto.randomUUID();
  redirect(`/chat/${threadId}`);
}
