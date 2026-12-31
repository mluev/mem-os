import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useRouterState } from "@tanstack/react-router";
import { CircleCheck, CircleX, MonitorSmartphone } from "lucide-react";
import { api } from "../api/client";
import { sessionClient } from "../api/session";
import type { DeviceRequest } from "../api/types";
import { useSession } from "../components/session-context";
import { Button, Input } from "../components/ui";
import { relativeTime } from "../lib/format";

const send = <T,>(verb: string, code: string) =>
  api<T>(`/v1/auth/device/${verb}`, { method: "POST", body: JSON.stringify({ code }) });

/**
 * Where a machine asking to be let in sends its person.
 *
 * Approving is never one click from the link. Whoever starts a login can send
 * its link to somebody else, so the person first sees which machine it is and
 * the code to compare with their own screen.
 */
export function Device() {
  const me = useSession();
  const linked = useRouterState({ select: (state) => state.location.hash });
  const [code, setCode] = useState(linked);
  const [submitted, setSubmitted] = useState(linked);
  const lookup = useQuery(
    {
      queryKey: ["device-login", submitted],
      queryFn: () => send<DeviceRequest>("lookup", submitted),
      enabled: Boolean(submitted),
      staleTime: Infinity,
      gcTime: 0,
      retry: false,
    },
    sessionClient,
  );
  const answer = useMutation(
    { mutationFn: ({ verb, value }: { verb: "approve" | "deny"; value: string }) => send(verb, value) },
    sessionClient,
  );
  const asked = lookup.data;

  if (answer.isSuccess) {
    const approved = answer.variables.verb === "approve";
    return (
      <Shell icon={approved ? <CircleCheck size={18} /> : <CircleX size={18} />} title={approved ? "You're logged in there" : "Login refused"}>
        <p role="status">
          {approved
            ? `${asked?.name} can now use your memory. You can close this page.`
            : `${asked?.name} was not let in. If you did not start this, somebody else did, and they got nothing.`}
        </p>
        <Link className="button button-secondary" to="/">Open Mem OS</Link>
      </Shell>
    );
  }

  if (!asked) {
    return (
      <Shell icon={<MonitorSmartphone size={18} />} title="Log in a device">
        <p>Enter the code your terminal or agent is showing.</p>
        <form
          className="stack"
          onSubmit={(event: FormEvent) => { event.preventDefault();
            if (code.trim() === submitted) void lookup.refetch();
            else setSubmitted(code.trim());
          }}
        >
          <label>
            Code
            <Input
              autoFocus
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              className="mono"
              maxLength={12}
              placeholder="BCDF-GHJK"
              value={code}
              onChange={(event) => setCode(event.target.value.toUpperCase())}
            />
          </label>
          {lookup.error ? <p className="form-error" role="alert">{lookup.error.message}</p> : null}
          <Button type="submit" disabled={lookup.isFetching || !code.trim()}>
            {lookup.isFetching ? "Checking…" : "Continue"}
          </Button>
        </form>
      </Shell>
    );
  }

  return (
    <Shell icon={<MonitorSmartphone size={18} />} title="Let this device in?">
      <p>Check that your terminal or agent shows this same code:</p>
      <p className="device-code mono">{asked.user_code}</p>
      <dl className="device-facts">
        <dt>Device</dt><dd>{asked.name}</dd>
        <dt>Asked</dt><dd>{relativeTime(asked.created_at)}{asked.address ? ` from ${asked.address}` : ""}</dd>
        <dt>Signs in as</dt><dd>{me.display_name} ({me.handle})</dd>
      </dl>
      <p>
        It will reach everything you can, in every workspace, until you sign it out or it
        goes unused for 90 days. <strong>Refuse if you did not start this yourself.</strong>
      </p>
      {answer.error ? <p className="form-error" role="alert">{answer.error.message}</p> : null}
      <div className="row-actions">
        <Button disabled={answer.isPending} onClick={() => answer.mutate({ verb: "approve", value: asked.user_code })}>
          The code matches, let it in
        </Button>
        <Button variant="secondary" disabled={answer.isPending} onClick={() => answer.mutate({ verb: "deny", value: asked.user_code })}>
          Refuse
        </Button>
      </div>
    </Shell>
  );
}

function Shell({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <main className="key-gate">
      <div className="key-card">
        <div className="brand-mark">{icon}</div>
        <div>
          <span className="eyebrow">MEM OS</span>
          <h1>{title}</h1>
        </div>
        {children}
      </div>
    </main>
  );
}
