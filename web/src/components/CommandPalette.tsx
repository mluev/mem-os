/** One box that finds a memory, a person, a project, a screen or a workspace. */

import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { Boxes, Brain, Search, UserRound } from "lucide-react";
import { api, queryString } from "../api/client";
import type { Entities, Entity, MemoryPage, Workspace } from "../api/types";
import { matchesName, workspaceLabel, workspacePath } from "../lib/workspaces";
import { screensFor } from "./navigation";
import { useSession, useSwitchWorkspace, useWorkspace } from "./session-context";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  Dialog,
  DialogContent,
  DialogTitle,
} from "./ui";
import { WorkspaceIcon } from "./WorkspaceSwitcher";

const EVERYWHERE = "memkit.find-everywhere";
const PEOPLE: readonly Entity["kind"][] = ["user", "person"];

/** What was typed, once typing pauses. */
function useSettled(value: string, delay = 150): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

export function CommandPalette({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const me = useSession();
  const current = useWorkspace();
  const switchTo = useSwitchWorkspace();
  const [typed, setTyped] = useState("");
  const [everywhere, setEverywhere] = useState(() => sessionStorage.getItem(EVERYWHERE) === "1");
  const text = typed.trim();
  const settled = useSettled(text);
  const reach = everywhere ? "everywhere" : "here";

  const entities = useQuery({
    queryKey: ["entities", "find", reach],
    queryFn: () => api<Entities>("/v1/entities", { everyWorkspace: everywhere }),
    staleTime: 60_000,
  });
  const memories = useQuery({
    queryKey: ["memories", "find", reach, settled],
    queryFn: ({ signal }) =>
      api<MemoryPage>(`/v1/memories${queryString({ q: settled, limit: 7 })}`, {
        everyWorkspace: everywhere,
        signal,
      }),
    enabled: settled.length > 1,
    placeholderData: keepPreviousData,
  });

  const workspaceOf = (id: string | undefined): Workspace =>
    me.workspaces.find((one) => one.id === id) ?? current;
  const others = me.workspaces.filter(
    (one) => one.id !== current.id && (!text || matchesName(text, [workspaceLabel(one), one.slug])),
  );
  const named = text
    ? (entities.data?.items ?? [])
        .filter((one) => !one.archived_at && !others.some((workspace) => workspace.id === one.id))
        .filter((one) => matchesName(text, [one.name, one.slug, ...one.aliases]))
        .slice(0, 6)
    : [];
  const found = settled.length > 1 && text ? (memories.data?.items ?? []) : [];
  const screens = screensFor(me, current).filter((one) => !text || matchesName(text, [one.label]));
  const searching = text !== settled || memories.isFetching;

  // Results arrive in their own time; Enter must still open the one on top.
  const top = [
    ...named.map((one) => `entity ${one.id}`),
    ...screens.map((one) => `screen ${one.section}`),
    ...others.map((one) => `workspace ${one.id}`),
    ...found.map((one) => `memory ${one.id}`),
  ][0] ?? "search meaning";
  const [lastTop, setLastTop] = useState(top);
  const [picked, setPicked] = useState(top);
  if (top !== lastTop) {
    setLastTop(top);
    setPicked(top);
  }

  function go(action: () => unknown): () => void {
    return () => {
      void action();
      close();
    };
  }
  function toggleReach() {
    const next = !everywhere;
    setEverywhere(next);
    sessionStorage.setItem(EVERYWHERE, next ? "1" : "0");
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open) close(); }}>
      <DialogContent className="command-palette" hideClose aria-describedby={undefined}>
        <DialogTitle className="sr-only">Find anything</DialogTitle>
        <Command shouldFilter={false} label="Find anything" value={picked} onValueChange={setPicked}>
          <CommandInput
            autoFocus
            value={typed}
            onValueChange={setTyped}
            placeholder="Find a memory, person, project or screen…"
          />
          <CommandList>
            <CommandEmpty>{searching && text ? "Looking…" : "Nothing found."}</CommandEmpty>
            {named.length ? (
              <CommandGroup heading="People and projects">
                {named.map((one) => {
                  const home = workspaceOf(one.workspace_id);
                  return (
                    <CommandItem
                      key={one.id}
                      value={`entity ${one.id}`}
                      onSelect={go(() =>
                        navigate({
                          to: "/w/$workspace/entities/$slug",
                          params: { workspace: workspacePath(home), slug: one.slug },
                        }),
                      )}
                    >
                      {PEOPLE.includes(one.kind) ? <UserRound size={17} /> : <Boxes size={17} />}
                      <span className="find-text">{one.name}</span>
                      <span>{everywhere ? workspaceLabel(home) : one.kind}</span>
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            ) : null}
            {screens.length ? (
              <CommandGroup heading={workspaceLabel(current)}>
                {screens.map((screen) => (
                  <CommandItem
                    key={screen.section}
                    value={`screen ${screen.section}`}
                    onSelect={go(() =>
                      navigate({ to: screen.to, params: { workspace: workspacePath(current) } }),
                    )}
                  >
                    <screen.icon size={17} />{screen.label}<span>↵</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
            {others.length ? (
              <CommandGroup heading="Switch workspace">
                {others.map((one) => (
                  <CommandItem key={one.id} value={`workspace ${one.id}`} onSelect={go(() => switchTo(one))}>
                    <WorkspaceIcon workspace={one} size={17} />{workspaceLabel(one)}<span>↵</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
            {found.length ? (
              <CommandGroup heading="Memories">
                {found.map((one) => {
                  const home = workspaceOf(one.workspace_id);
                  return (
                    <CommandItem
                      key={one.id}
                      value={`memory ${one.id}`}
                      onSelect={go(() =>
                        navigate({
                          to: "/w/$workspace/memories",
                          params: { workspace: workspacePath(home) },
                          search: { q: text, memory: one.id },
                        }),
                      )}
                    >
                      <Brain size={17} />
                      <span className="find-text">{one.text}</span>
                      <span>{everywhere ? workspaceLabel(home) : (one.subject ?? one.scope ?? one.kind)}</span>
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            ) : null}
            {text ? (
              <CommandGroup heading="Search">
                {(memories.data?.total ?? 0) > found.length && !everywhere && found.length ? (
                  <CommandItem
                    value="search all"
                    onSelect={go(() =>
                      navigate({
                        to: "/w/$workspace/memories",
                        params: { workspace: workspacePath(current) },
                        search: { q: text },
                      }),
                    )}
                  >
                    <Brain size={17} />
                    <span className="find-text">See all {memories.data?.total} memories</span>
                    <span>↵</span>
                  </CommandItem>
                ) : null}
                <CommandItem
                  value="search meaning"
                  onSelect={go(() =>
                    navigate({
                      to: "/w/$workspace/search",
                      params: { workspace: workspacePath(current) },
                      search: { q: text },
                    }),
                  )}
                >
                  <Search size={17} />
                  <span className="find-text">Search {workspaceLabel(current)} by meaning for “{text}”</span>
                  <span>↵</span>
                </CommandItem>
              </CommandGroup>
            ) : null}
          </CommandList>
          {me.workspaces.length > 1 ? (
            <button type="button" className="find-reach" aria-pressed={everywhere} onClick={toggleReach}>
              <span>Looking in <strong>{everywhere ? "all my workspaces" : workspaceLabel(current)}</strong></span>
              <span>{everywhere ? `Only ${workspaceLabel(current)}` : "Look everywhere"}</span>
            </button>
          ) : null}
        </Command>
      </DialogContent>
    </Dialog>
  );
}
