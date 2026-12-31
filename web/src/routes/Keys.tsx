import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, LogOut } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import type { ApiKey, ApiKeys, BrowserSessions, KeyCreated } from "../api/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  Button,
  Card,
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  EmptyState,
  ErrorState,
  Loading,
} from "../components/ui";
import { browserName, dateTime, relativeTime } from "../lib/format";

/**
 * Everything that can act as this person: agents, keys and browsers.
 *
 * Separate from the password on purpose: a key can be revoked without locking
 * anyone out of the dashboard, and a stolen key never yields a password.
 */
export function Keys() {
  const client = useQueryClient();
  const keys = useQuery({
    queryKey: ["api-keys"],
    queryFn: () => api<ApiKeys>("/v1/api-keys"),
  });
  const [minted, setMinted] = useState<{ name: string; secret: string } | null>(null);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);

  const create = useMutation({
    mutationFn: (name: string) =>
      api<KeyCreated>("/v1/api-keys", {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    onSuccess: (created) => {
      setMinted(created);
      void client.invalidateQueries({ queryKey: ["api-keys"] });
    },
    onError: (error: unknown) =>
      toast.error(error instanceof Error ? error.message : "Could not create a key"),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/v1/api-keys/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Key revoked");
      void client.invalidateQueries({ queryKey: ["api-keys"] });
    },
  });

  const now = Date.now();
  const live =
    keys.data?.items.filter(
      (key) => !key.revoked_at && !(key.expires_at && Date.parse(key.expires_at) < now),
    ) ?? [];
  return (
    <>
      <div className="page-header">
        <div>
          <span className="eyebrow">YOUR AGENTS</span>
          <h1>Devices</h1>
          <p>
            Run <code>memos login</code> on a machine and approve it here. It then
            reaches everything you can, in every workspace.
          </p>
        </div>
        <Button
          variant="secondary"
          disabled={create.isPending}
          onClick={() => create.mutate(`key ${live.length + 1}`)}
        >
          <KeyRound size={15} /> New API key
        </Button>
      </div>
      <Card>
        {keys.isLoading ? (
          <Loading />
        ) : keys.error ? (
          <ErrorState error={keys.error} />
        ) : !live.length ? (
          <EmptyState
            title="No devices yet"
            body="Run memos login on a machine whose agents should use your memory. For one without a browser, create an API key."
          />
        ) : (
          <table className="data-table compact-table devices-table">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Prefix</th>
                <th scope="col">Created</th>
                <th scope="col">Last used</th>
                <th scope="col">Expires</th>
                <th scope="col" />
              </tr>
            </thead>
            <tbody>
              {live.map((key) => (
                <tr key={key.id}>
                  <td>{key.name}</td>
                  <td className="mono">{key.key_prefix}</td>
                  <td className="numeric">{relativeTime(key.created_at)}</td>
                  <td className="numeric">
                    {key.last_used_at ? relativeTime(key.last_used_at) : "never"}
                  </td>
                  <td className="subtle" title={key.expires_at ? dateTime(key.expires_at) : undefined}>
                    {key.idle_days ? `after ${key.idle_days} days unused` : "never"}
                  </td>
                  <td>
                    <Button variant="ghost" size="sm" onClick={() => setRevoking(key)}>
                      Revoke
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      <Browsers />

      {minted ? (
        <Dialog open onOpenChange={(open) => !open && setMinted(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Copy this key now</DialogTitle>
            </DialogHeader>
            <p>
              This is the only time it is shown. Only a hash is stored, so it cannot be
              retrieved later.
            </p>
            <pre className="secret">{minted.secret}</pre>
            <div className="row-actions">
              <Button
                onClick={async () => {
                  await navigator.clipboard.writeText(minted.secret);
                  toast.success("Copied");
                }}
              >
                <Copy size={15} /> Copy
              </Button>
              <Button variant="secondary" onClick={() => setMinted(null)}>
                Done
              </Button>
            </div>
          </DialogContent>
        </Dialog>
      ) : null}

      <AlertDialog open={Boolean(revoking)} onOpenChange={(open) => !open && setRevoking(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Revoke “{revoking?.name}”?</AlertDialogTitle>
            <AlertDialogDescription>
              Any agent using this key stops working immediately. Nothing it already
              stored is affected.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (revoking) revoke.mutate(revoking.id);
                setRevoking(null);
              }}
            >
              Revoke
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function Browsers() {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const sessions = useQuery({
    queryKey: ["browser-sessions"],
    queryFn: () => api<BrowserSessions>("/v1/auth/sessions"),
  });
  const settle = (done: string) => ({
    onSuccess: () => {
      toast.success(done);
      void client.invalidateQueries({ queryKey: ["browser-sessions"] });
      void client.invalidateQueries({ queryKey: ["api-keys"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const end = useMutation({
    mutationFn: (id: string) => api(`/v1/auth/sessions/${id}`, { method: "DELETE" }),
    ...settle("Signed out there"),
  });
  const endOthers = useMutation({
    mutationFn: () =>
      api("/v1/auth/sign-out-others", { method: "POST", body: JSON.stringify({ devices: true }) }),
    ...settle("Signed out everywhere else"),
  });
  return (
    <section aria-labelledby="browsers-title">
      <div className="page-header page-header-sub">
        <div>
          <h2 id="browsers-title">Browsers</h2>
          <p>Where you are signed in to this dashboard.</p>
        </div>
        <Button variant="secondary" disabled={endOthers.isPending} onClick={() => setConfirming(true)}>
          <LogOut size={15} /> Sign out everywhere else
        </Button>
      </div>
      <Card>
        {sessions.isLoading ? (
          <Loading />
        ) : sessions.error ? (
          <ErrorState error={sessions.error} />
        ) : (
          <table className="data-table compact-table devices-table">
            <thead>
              <tr>
                <th scope="col">Browser</th>
                <th scope="col">Address</th>
                <th scope="col">Signed in</th>
                <th scope="col">Last seen</th>
                <th scope="col" />
              </tr>
            </thead>
            <tbody>
              {sessions.data?.items.map((one) => (
                <tr key={one.id}>
                  <td title={one.user_agent ?? undefined}>{browserName(one.user_agent)}</td>
                  <td className="mono">{one.address ?? "—"}</td>
                  <td className="numeric">{relativeTime(one.created_at)}</td>
                  <td className="numeric">{relativeTime(one.last_seen_at)}</td>
                  <td>
                    {one.current ? (
                      <span className="subtle">This browser</span>
                    ) : (
                      <Button variant="ghost" size="sm" disabled={end.isPending} onClick={() => end.mutate(one.id)}>
                        Sign out
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Sign out everywhere else?</AlertDialogTitle>
            <AlertDialogDescription>
              Every other browser and every device you approved with memos login stops working
              at once. API keys you created by hand keep working; revoke those above.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => endOthers.mutate()}>Sign out everywhere else</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
