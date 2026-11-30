// Liveness probe of the portal container (DEPLOYMENT.md §5). No version or configuration exposed.
export const dynamic = "force-dynamic";

export function GET(): Response {
  return Response.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
