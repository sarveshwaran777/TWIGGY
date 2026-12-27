import { GenieWorkspace } from "@/components/GenieWorkspace";

export default async function GenieSessionPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = await params;
  return <GenieWorkspace initialSessionId={sessionId} />;
}
