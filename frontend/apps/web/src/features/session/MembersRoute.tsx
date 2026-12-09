import { useNavigate } from "@tanstack/react-router";

import { MembersScreen } from "../members/MembersScreen";
import { findMembership } from "./activeOrganization";
import { useSession } from "./SessionProvider";

export function MembersRoute() {
  const { me, activeOrganizationId } = useSession();
  const navigate = useNavigate();
  const membership = me.data && findMembership(me.data, activeOrganizationId);
  if (membership === undefined) return null;
  return (
    <MembersScreen
      organization={membership.organization}
      onBack={() => void navigate({ to: "/" })}
    />
  );
}
