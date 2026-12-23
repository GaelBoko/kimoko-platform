import { useNavigate } from "@tanstack/react-router";

import { PoliciesScreen } from "../policies/PoliciesScreen";
import { findMembership } from "./activeOrganization";
import { useSession } from "./SessionProvider";

export function PoliciesRoute() {
  const { me, activeOrganizationId } = useSession();
  const navigate = useNavigate();
  const membership = me.data && findMembership(me.data, activeOrganizationId);
  if (membership === undefined) return null;
  return <PoliciesScreen onBack={() => void navigate({ to: "/" })} />;
}
