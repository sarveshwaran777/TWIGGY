import { redirect } from "next/navigation";

export default async function GenieSessionPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  await params;
  redirect("/twiggy");
}
