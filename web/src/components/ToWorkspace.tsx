import { useEffect, useState } from "react";
import { useNavigate, useRouter } from "@tanstack/react-router";
import { homeWorkspace, legacySection } from "../lib/workspaces";
import { useSession } from "./session-context";

/**
 * An address without a workspace opens the one they used last.
 *
 * The address is read once. This stays on screen until the next screen has
 * loaded, and by then the address is already the new one: reading it again
 * would redirect the redirect.
 */
export function ToWorkspace() {
  const me = useSession();
  const router = useRouter();
  const navigate = useNavigate();
  const [target] = useState(() => {
    const { pathname, search } = router.state.location;
    const section = legacySection(pathname === "/" ? "" : pathname);
    return { to: `/w/${homeWorkspace(me.workspaces)}${section}` as string, search: search as never };
  });
  useEffect(() => void navigate({ ...target, replace: true }), [navigate, target]);
  return null;
}
