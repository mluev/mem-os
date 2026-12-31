import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Pencil, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import { refreshMe } from "../api/session";
import type {
  InviteCreated,
  Invites,
  OrganizationMember,
  OrganizationMembers,
  Workspace,
} from "../api/types";
import { useSession, useWorkspace } from "../components/session-context";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  Badge,
  Button,
  Card,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  EmptyState,
  ErrorState,
  Input,
  Loading,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui";
import { dateTime, relativeTime } from "../lib/format";
import { inviteLink } from "../lib/workspaces";

type Role = OrganizationMember["role"];

const ROLES: Record<Role, string> = {
  owner: "Owner",
  member: "Member",
  viewer: "Viewer",
};

function message(error: unknown, otherwise: string): string {
  return error instanceof Error ? error.message : otherwise;
}

/** Who shares this organization, and the links that let somebody else in. */
export function Members() {
  const workspace = useWorkspace();
  if (workspace.kind === "personal") {
    return (
      <EmptyState
        title="Only you can open this workspace"
        body="To share memory, create an organization from the switcher at the top left and invite people to it."
      />
    );
  }
  return <Organization organization={workspace} />;
}

function Organization({ organization }: { organization: Workspace }) {
  const me = useSession();
  const client = useQueryClient();
  const path = `/v1/organizations/${organization.id}`;
  const isOwner = organization.role === "owner";
  const members = useQuery({
    queryKey: ["members"],
    queryFn: () => api<OrganizationMembers>(`${path}/members`),
  });
  const [inviting, setInviting] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [removing, setRemoving] = useState<OrganizationMember | null>(null);

  const changeRole = useMutation({
    mutationFn: ({ member, role }: { member: OrganizationMember; role: Role }) =>
      api(`${path}/members/${member.user_id}`, { method: "PATCH", body: JSON.stringify({ role }) }),
    onSuccess: async (_, { member, role }) => {
      toast.success(`${member.display_name} is now ${ROLES[role].toLowerCase()}`);
      if (member.user_id === me.id) await refreshMe();
    },
    onError: (error) => toast.error(message(error, "Could not change the role")),
    onSettled: () => client.invalidateQueries({ queryKey: ["members"] }),
  });
  const remove = useMutation({
    mutationFn: (member: OrganizationMember) =>
      api(`${path}/members/${member.user_id}`, { method: "DELETE" }),
    onSuccess: async (_, member) => {
      if (member.user_id === me.id) {
        toast.success(`You left ${organization.name}`);
        await refreshMe();
        return;
      }
      toast.success(`${member.display_name} was removed`);
      await client.invalidateQueries({ queryKey: ["members"] });
    },
    onError: (error) => toast.error(message(error, "Could not remove this person")),
  });
  const leaving = removing?.user_id === me.id;

  return (
    <>
      <div className="page-header">
        <div>
          <span className="eyebrow">MEMBERS</span>
          <h1>{organization.name}</h1>
          <p>
            Everyone here can read what is saved in this organization, whoever saved it.
            Nobody can see anyone's personal workspace.
          </p>
        </div>
        {isOwner ? (
          <div className="page-actions">
            <Button variant="secondary" onClick={() => setRenaming(true)}>
              <Pencil size={14} /> Rename
            </Button>
            <Button onClick={() => setInviting(true)}>
              <UserPlus size={15} /> Invite
            </Button>
          </div>
        ) : null}
      </div>

      <Card className="table-card">
        {members.isLoading ? (
          <Loading />
        ) : members.error ? (
          <ErrorState error={members.error} retry={() => void members.refetch()} />
        ) : (
          <table className="data-table compact-table members-table">
            <thead>
              <tr>
                <th scope="col">Person</th>
                <th scope="col">Role</th>
                <th scope="col">Joined</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {(members.data?.items ?? []).map((member) => {
                const isSelf = member.user_id === me.id;
                return (
                  <tr key={member.user_id}>
                    <td>
                      <span className="list-primary">
                        <strong>
                          {member.display_name}
                          {isSelf ? <Badge className="ml">you</Badge> : null}
                          {member.disabled ? <Badge className="ml">disabled</Badge> : null}
                        </strong>
                        <span>{member.handle}</span>
                      </span>
                    </td>
                    <td>
                      {isOwner ? (
                        <Select
                          value={member.role}
                          disabled={changeRole.isPending}
                          onValueChange={(role) => changeRole.mutate({ member, role: role as Role })}
                        >
                          <SelectTrigger aria-label={`Role of ${member.display_name}`}>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {(Object.keys(ROLES) as Role[]).map((role) => (
                              <SelectItem key={role} value={role}>{ROLES[role]}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      ) : (
                        <Badge>{ROLES[member.role]}</Badge>
                      )}
                    </td>
                    <td className="numeric">
                      {member.joined_at ? relativeTime(member.joined_at) : "—"}
                    </td>
                    <td>
                      {isOwner || isSelf ? (
                        <Button variant="ghost" size="sm" onClick={() => setRemoving(member)}>
                          {isSelf ? "Leave" : "Remove"}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>

      {isOwner ? <OpenInvites path={path} /> : null}
      {inviting ? (
        <InviteDialog organization={organization} path={path} close={() => setInviting(false)} />
      ) : null}
      {renaming ? (
        <RenameDialog organization={organization} close={() => setRenaming(false)} />
      ) : null}

      <AlertDialog open={Boolean(removing)} onOpenChange={(open) => !open && setRemoving(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {leaving ? `Leave ${organization.name}?` : `Remove ${removing?.display_name}?`}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {leaving
                ? "You and your agents lose access at once. What you saved here stays with the organization. To come back you need a new invitation."
                : "They and their agents lose access at once. What they saved here stays with the organization."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (removing) remove.mutate(removing);
                setRemoving(null);
              }}
            >
              {leaving ? "Leave" : "Remove"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function OpenInvites({ path }: { path: string }) {
  const client = useQueryClient();
  const invites = useQuery({
    queryKey: ["invites"],
    queryFn: () => api<Invites>(`${path}/invites`),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`${path}/invites/${id}`, { method: "DELETE" }),
    onSuccess: () => toast.success("The link no longer works"),
    onError: (error) => toast.error(message(error, "Could not revoke the link")),
    onSettled: () => client.invalidateQueries({ queryKey: ["invites"] }),
  });
  if (invites.isLoading) return null;
  if (invites.error) {
    return (
      <Card className="section-card">
        <ErrorState error={invites.error} retry={() => void invites.refetch()} />
      </Card>
    );
  }
  if (!invites.data?.items.length) return null;
  return (
    <Card className="section-card">
      <div className="card-header">
        <div>
          <h2>Open invitations</h2>
          <p>Each link lets one person in, once. A link cannot be shown again; make a new one instead.</p>
        </div>
      </div>
      {invites.data.items.map((invite) => (
        <div className="list-row" key={invite.id}>
          <span className="list-primary">
            <strong>{invite.label || "No name given"}</strong>
            <span>
              {ROLES[invite.role]} · from {invite.invited_by} · until {dateTime(invite.expires_at)}
            </span>
          </span>
          <Button
            variant="ghost"
            size="sm"
            disabled={revoke.isPending}
            aria-label={`Revoke the invitation for ${invite.label || "an unnamed person"}`}
            onClick={() => revoke.mutate(invite.id)}
          >
            Revoke
          </Button>
        </div>
      ))}
    </Card>
  );
}

function InviteDialog({
  organization,
  path,
  close,
}: {
  organization: Workspace;
  path: string;
  close: () => void;
}) {
  const client = useQueryClient();
  const [label, setLabel] = useState("");
  const [role, setRole] = useState<InviteCreated["role"]>("member");
  const create = useMutation({
    mutationFn: () =>
      api<InviteCreated>(`${path}/invites`, {
        method: "POST",
        body: JSON.stringify({ role, label: label.trim() }),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["invites"] }),
  });
  const link = create.data ? inviteLink(window.location.origin, create.data.token) : "";
  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {create.data ? "Send them this link" : `Invite to ${organization.name}`}
          </DialogTitle>
          <DialogDescription>
            {create.data
              ? `It works once, until ${dateTime(create.data.expires_at)}. Whoever opens it first gets in, so send it privately. It is not shown again.`
              : "You get a link to send yourself. It lets one person in."}
          </DialogDescription>
        </DialogHeader>
        {create.data ? (
          <>
            <pre className="secret">{link}</pre>
            <div className="row-actions">
              <Button
                autoFocus
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(link);
                    toast.success("Link copied");
                  } catch {
                    toast.error("Could not copy. Select the link and copy it by hand.");
                  }
                }}
              >
                <Copy size={15} /> Copy link
              </Button>
              <Button variant="secondary" onClick={close}>Done</Button>
            </div>
          </>
        ) : (
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault();
              create.mutate();
            }}
          >
            <label>
              Who is it for?
              <Input
                autoFocus
                maxLength={200}
                value={label}
                onChange={(event) => setLabel(event.target.value)}
                placeholder="Optional, for example Alex from design"
              />
            </label>
            <label>
              They can
              <Select value={role} onValueChange={(next) => setRole(next as typeof role)}>
                <SelectTrigger aria-label="What they can do"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="member">Read and add (Member)</SelectItem>
                  <SelectItem value="viewer">Read only (Viewer)</SelectItem>
                </SelectContent>
              </Select>
            </label>
            {create.error ? (
              <p className="form-error" role="alert">{message(create.error, "Could not create the link")}</p>
            ) : null}
            <div className="row-actions">
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? "Creating…" : "Create link"}
              </Button>
              <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function RenameDialog({ organization, close }: { organization: Workspace; close: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(organization.name);
  const rename = useMutation({
    mutationFn: () =>
      api(`/v1/entities/${organization.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: name.trim() }),
      }),
    onSuccess: async () => {
      await refreshMe();
      void client.invalidateQueries();
      close();
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    rename.mutate();
  }
  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Rename this organization</DialogTitle>
          <DialogDescription>Its address stays /w/{organization.slug}, so links keep working.</DialogDescription>
        </DialogHeader>
        <form className="stack" onSubmit={submit}>
          <label>
            Name
            <Input autoFocus maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          {rename.error ? (
            <p className="form-error" role="alert">{message(rename.error, "Could not rename it")}</p>
          ) : null}
          <div className="row-actions">
            <Button type="submit" disabled={rename.isPending || !name.trim() || name.trim() === organization.name}>
              Save name
            </Button>
            <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
