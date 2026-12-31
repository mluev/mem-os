import { useState, type FormEvent } from "react";
import { useNavigate } from "@tanstack/react-router";
import { Building2, Check, ChevronsUpDown, Plus, UserRound } from "lucide-react";
import { api } from "../api/client";
import { refreshMe } from "../api/session";
import type { Workspace } from "../api/types";
import { workspaceLabel, workspacePath } from "../lib/workspaces";
import { useSession, useSwitchWorkspace, useWorkspace } from "./session-context";
import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Input,
} from "./ui";

export function WorkspaceIcon({ workspace, size = 16 }: { workspace: Workspace; size?: number }) {
  return workspace.kind === "personal" ? <UserRound size={size} /> : <Building2 size={size} />;
}

export function WorkspaceSwitcher() {
  const me = useSession();
  const current = useWorkspace();
  const switchTo = useSwitchWorkspace();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger className="workspace-switcher" aria-label={`Workspace: ${workspaceLabel(current)}`}>
          <span className="brand-mark"><WorkspaceIcon workspace={current} /></span>
          <span className="workspace-switcher-name">
            <strong>{workspaceLabel(current)}</strong>
            <small>{current.kind === "personal" ? "Only you" : `Organization · ${current.role}`}</small>
          </span>
          <ChevronsUpDown size={14} aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="workspace-menu">
          <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
          {me.workspaces.map((one) => (
            <DropdownMenuItem
              key={one.id}
              onSelect={() => switchTo(one)}
              aria-current={one.id === current.id ? "true" : undefined}
            >
              <WorkspaceIcon workspace={one} size={15} />
              <span className="workspace-menu-name">{workspaceLabel(one)}</span>
              {one.id === current.id ? <Check size={14} className="workspace-menu-check" /> : null}
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setCreating(true)}>
            <Plus size={15} /> Create organization
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {creating ? <CreateOrganization close={() => setCreating(false)} /> : null}
    </>
  );
}

function CreateOrganization({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api<Workspace>("/v1/organizations", {
        method: "POST",
        body: JSON.stringify({ name: name.trim() }),
      });
      await refreshMe();
      close();
      void navigate({
        to: "/w/$workspace/members",
        params: { workspace: workspacePath(created) },
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the organization");
      setBusy(false);
    }
  }
  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Create an organization</DialogTitle>
          <DialogDescription>
            You will own it. Everyone you invite can read what is saved in it. Your personal
            memory stays yours.
          </DialogDescription>
        </DialogHeader>
        <form className="stack" onSubmit={submit}>
          <label>
            Name
            <Input
              autoFocus
              maxLength={200}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Acme Studio"
            />
          </label>
          {error ? <p className="form-error" role="alert">{error}</p> : null}
          <div className="row-actions">
            <Button type="submit" disabled={busy || !name.trim()}>
              {busy ? "Creating…" : "Create organization"}
            </Button>
            <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
