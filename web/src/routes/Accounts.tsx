import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import type { Users, User } from "../api/types";
import { useSession } from "../components/session-context";
import {
  Badge,
  Button,
  Card,
  Dialog,
  DialogContent,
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
import { relativeTime } from "../lib/format";

/**
 * Every account on the instance, for whoever runs it.
 *
 * Most people arrive by invitation. This is for the first ones, and for closing
 * an account.
 */
export function Accounts() {
  const me = useSession();
  const people = useQuery({
    queryKey: ["accounts"],
    queryFn: () => api<Users>("/v1/users", { everyWorkspace: true }),
    enabled: me.role === "admin",
  });
  const [inviting, setInviting] = useState(false);
  const isAdmin = me.role === "admin";
  if (!isAdmin) {
    return <EmptyState title="For administrators" body="Accounts are managed by whoever runs this instance." />;
  }

  return (
    <>
      <div className="page-header">
        <div>
          <span className="eyebrow">THIS INSTANCE</span>
          <h1>Accounts</h1>
          <p>
            Everyone who can sign in, whichever organizations they are in. Being an
            administrator does not open anyone else's memory.
          </p>
        </div>
        {isAdmin ? (
          <Button onClick={() => setInviting(true)}>
            <UserPlus size={15} /> Add account
          </Button>
        ) : null}
      </div>

      <Card>
        {people.isLoading ? (
          <Loading />
        ) : people.error ? (
          <ErrorState error={people.error} retry={() => void people.refetch()} />
        ) : !people.data?.items.length ? (
          <EmptyState title="No one yet" body="Add the first account to get started." />
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Person</th>
                <th scope="col">Role</th>
                <th scope="col">Agent key last used</th>
                <th scope="col">Status</th>
                {isAdmin ? <th scope="col">Change</th> : null}
              </tr>
            </thead>
            <tbody>
              {people.data.items.map((person) => (
                <PersonRow
                  key={person.id}
                  person={person}
                  isAdmin={isAdmin}
                  isSelf={person.id === me.id}
                />
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {inviting ? <InviteDialog close={() => setInviting(false)} /> : null}
    </>
  );
}

function PersonRow({
  person,
  isAdmin,
  isSelf,
}: {
  person: User;
  isAdmin: boolean;
  isSelf: boolean;
}) {
  const client = useQueryClient();
  const patch = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(`/v1/users/${person.id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      toast.success(`Updated ${person.handle}`);
      void client.invalidateQueries({ queryKey: ["accounts"] });
    },
    onError: (error: unknown) =>
      toast.error(error instanceof Error ? error.message : "Could not update"),
  });
  return (
    <tr>
      <td>
        <span className="list-primary">
          <strong>
            {person.display_name}
            {isSelf ? <Badge className="ml">you</Badge> : null}
          </strong>
          <span>{person.handle}</span>
        </span>
      </td>
      <td>
        {person.role === "admin" ? (
          <Badge>
            <ShieldCheck size={12} /> admin
          </Badge>
        ) : (
          <Badge>member</Badge>
        )}
      </td>
      <td className="numeric">
        {person.key_last_used_at ? relativeTime(person.key_last_used_at) : "never"}
      </td>
      <td>{person.disabled_at ? <Badge>disabled</Badge> : <Badge>active</Badge>}</td>
      {isAdmin ? (
        <td>
          <div className="row-actions">
            <Button
              variant="secondary"
              size="sm"
              disabled={patch.isPending}
              onClick={() => patch.mutate({ role: person.role === "admin" ? "member" : "admin" })}
            >
              Make {person.role === "admin" ? "member" : "admin"}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={patch.isPending}
              onClick={() => patch.mutate({ disabled: !person.disabled_at })}
            >
              {person.disabled_at ? "Re-enable" : "Disable"}
            </Button>
          </div>
        </td>
      ) : null}
    </tr>
  );
}

function InviteDialog({ close }: { close: () => void }) {
  const client = useQueryClient();
  const [handle, setHandle] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("member");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/v1/users", {
        method: "POST",
        body: JSON.stringify({
          handle: handle.trim(),
          display_name: name.trim() || handle.trim(),
          password,
          role,
        }),
      });
      toast.success(`${handle} can sign in now`, {
        description: "Ask them to change this password on first sign-in.",
      });
      void client.invalidateQueries({ queryKey: ["accounts"] });
      close();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add this person");
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add an account</DialogTitle>
        </DialogHeader>
        <form className="stack" onSubmit={submit}>
          <label>
            Handle
            <Input
              autoFocus
              value={handle}
              onChange={(event) => setHandle(event.target.value)}
              placeholder="alex"
            />
          </label>
          <label>
            Display name
            <Input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Alex Petrov"
            />
          </label>
          <label>
            Role
            <Select value={role} onValueChange={setRole}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="member">Member</SelectItem>
                <SelectItem value="admin">Administrator</SelectItem>
              </SelectContent>
            </Select>
          </label>
          <label>
            First password
            <Input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="at least 12 characters"
            />
          </label>
          {error ? <p className="form-error">{error}</p> : null}
          <div className="row-actions">
            <Button type="submit" disabled={!handle.trim() || password.length < 12}>
              Add
            </Button>
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
