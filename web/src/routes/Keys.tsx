import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import type { ApiKeys, KeyCreated, ApiKey } from "../api/types";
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
import { relativeTime } from "../lib/format";

/**
 * Credentials for this person's agents.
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

  const live = keys.data?.items.filter((key) => !key.revoked_at) ?? [];
  return (
    <>
      <div className="page-header">
        <div>
          <span className="eyebrow">YOUR AGENTS</span>
          <h1>API keys</h1>
          <p>
            One key per machine or agent. A key reaches everything you can, in every
            workspace. Revoking one never signs you out here.
          </p>
        </div>
        <Button
          variant="secondary"
          disabled={create.isPending}
          onClick={() => create.mutate(`key ${live.length + 1}`)}
        >
          <KeyRound size={15} /> New key
        </Button>
      </div>
      <Card>
        {keys.isLoading ? (
          <Loading />
        ) : keys.error ? (
          <ErrorState error={keys.error} />
        ) : !live.length ? (
          <EmptyState
            title="No keys yet"
            body="Create one for each machine whose agents should use your memory."
          />
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Prefix</th>
                <th scope="col">Created</th>
                <th scope="col">Last used</th>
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
