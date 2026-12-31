import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { Building2 } from "lucide-react";
import { ApiError, api } from "../api/client";
import { ME, refreshMe, sessionClient } from "../api/session";
import type { InvitePreview, Me, Session, Workspace } from "../api/types";
import { SignInForm } from "../components/Session";
import { signOut, useMaybeSession } from "../components/session-context";
import {
  Button,
  Input,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "../components/ui";
import { workspacePath } from "../lib/workspaces";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong";
}

/**
 * Where an invitation link leads.
 *
 * The secret is in the part of the address after `#`, which browsers do not
 * send, and goes to the service only in request bodies.
 */
export function Invite() {
  const token = useRouterState({ select: (state) => state.location.hash });
  const me = useMaybeSession();
  const preview = useQuery({
    queryKey: ["invite", token],
    queryFn: () =>
      api<InvitePreview>("/v1/invites/preview", {
        method: "POST",
        body: JSON.stringify({ token }),
      }),
    enabled: Boolean(token),
    staleTime: Infinity,
  });
  if (token && (preview.isLoading || me.isLoading)) {
    return <main className="key-gate" aria-busy="true" />;
  }
  if (!preview.data) {
    return (
      <main className="key-gate">
        <div className="key-card">
          <div className="brand-mark"><Building2 size={18} /></div>
          <div>
            <span className="eyebrow">INVITATION</span>
            <h1>This link does not work</h1>
            <p>
              {preview.error && !(preview.error instanceof ApiError && preview.error.status === 404)
                ? message(preview.error)
                : "It was used already, has expired, or was withdrawn. Ask whoever sent it for a new one."}
            </p>
          </div>
          <Link className="button button-secondary" to="/">Open Mem OS</Link>
        </div>
      </main>
    );
  }
  const { organization, invited_by: sender, role } = preview.data;
  return (
    <main className="key-gate">
      <div className="key-card">
        <div className="brand-mark"><Building2 size={18} /></div>
        <div>
          <span className="eyebrow">INVITATION</span>
          <h1>Join {organization}</h1>
          <p>
            {sender} invited you. You will be able to{" "}
            {role === "viewer" ? "read" : "read and add to"} everything saved in this
            organization. Its members cannot see your personal memory.
          </p>
        </div>
        {me.data ? (
          <Accept token={token} me={me.data} organization={organization} />
        ) : (
          <Tabs defaultValue="new">
            <TabsList aria-label="Do you have an account?">
              <TabsTrigger value="new">I'm new here</TabsTrigger>
              <TabsTrigger value="known">I have an account</TabsTrigger>
            </TabsList>
            <TabsContent value="new"><Register token={token} organization={organization} /></TabsContent>
            <TabsContent value="known"><SignInForm submitLabel="Sign in" /></TabsContent>
          </Tabs>
        )}
      </div>
    </main>
  );
}

function Accept({ token, me, organization }: { token: string; me: Me; organization: string }) {
  const navigate = useNavigate();
  const accept = useMutation({
    mutationFn: async () => {
      const joined = await api<Workspace>("/v1/invites/accept", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
      await refreshMe();
      return joined;
    },
    onSuccess: (joined) =>
      navigate({ to: "/w/$workspace", params: { workspace: workspacePath(joined) }, replace: true }),
  });
  const alreadyIn = accept.error instanceof ApiError && accept.error.status === 409;
  return (
    <div className="stack">
      <p>Signed in as <strong>{me.display_name}</strong> ({me.handle}).</p>
      {accept.error ? (
        <p className="form-error" role="alert">
          {alreadyIn ? "You are already in this organization. The link still works for somebody else." : message(accept.error)}
        </p>
      ) : null}
      {alreadyIn ? (
        <Link className="button button-default" to="/">Open Mem OS</Link>
      ) : (
        <Button disabled={accept.isPending} onClick={() => accept.mutate()}>
          {accept.isPending ? "Joining…" : `Join ${organization}`}
        </Button>
      )}
      <Button variant="ghost" onClick={() => void signOut()}>Use another account</Button>
    </div>
  );
}

const HANDLE = /^[a-z0-9][a-z0-9_.-]{1,62}$/;

function Register({ token, organization }: { token: string; organization: string }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [handle, setHandle] = useState("");
  const [password, setPassword] = useState("");
  const register = useMutation({
    mutationFn: () =>
      api<Session>("/v1/invites/register", {
        method: "POST",
        body: JSON.stringify({ token, handle, display_name: name.trim(), password }),
      }),
    onSuccess: async (session) => {
      const joined = session.user.workspaces.find((one) => one.kind === "organization");
      await navigate({
        to: "/w/$workspace",
        params: { workspace: joined ? workspacePath(joined) : "personal" },
        replace: true,
      });
      sessionClient.setQueryData(ME, session.user);
    },
  });
  const badHandle = handle.length > 1 && !HANDLE.test(handle);
  function submit(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }
  return (
    <form className="stack" onSubmit={submit}>
      <label>
        Your name
        <Input
          autoFocus
          autoComplete="name"
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Alex Petrov"
        />
      </label>
      <label>
        Handle
        <Input
          autoComplete="username"
          autoCapitalize="none"
          maxLength={63}
          value={handle}
          aria-invalid={badHandle}
          onChange={(event) => setHandle(event.target.value.toLowerCase().trim())}
          placeholder="alex"
        />
        <small>{badHandle ? "Use letters a–z, digits, dots, dashes or underscores." : "You sign in with this."}</small>
      </label>
      <label>
        Password
        <Input
          type="password"
          autoComplete="new-password"
          maxLength={200}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <small>At least 12 characters.</small>
      </label>
      {register.error ? <p className="form-error" role="alert">{message(register.error)}</p> : null}
      <Button
        type="submit"
        disabled={register.isPending || !name.trim() || !HANDLE.test(handle) || password.length < 12}
      >
        {register.isPending ? "Creating your account…" : `Create account and join ${organization}`}
      </Button>
    </form>
  );
}
