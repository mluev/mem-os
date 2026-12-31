/**
 * The vocabularies the memories screen needs in its pickers: who the caller
 * is, which spaces they can read and write, which entities a fact can be
 * about, and which kinds actually occur in this store.
 *
 * Kinds and tags are free-form, so the service lists the ones in use. Whatever
 * the current URL and the loaded page mention is added, so a shared link
 * filtering on a rare kind still shows that kind as selected instead of
 * silently falling back to "any".
 */

import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Entity, Entities, Me, MemoryFacets, Scope } from "../api/types";

export interface Option {
  value: string;
  label: string;
}

/** Entity pickers key on the slug, because that is what the API accepts. */
export function entityOptions(entities: readonly Entity[]): Option[] {
  return entities.map((entity) => ({
    value: entity.slug,
    label: `${entity.name} · ${entity.kind}`,
  }));
}

export function scopeOptions(scopes: readonly Scope[]): Option[] {
  return scopes.map((scope) => ({ value: scope.slug, label: `${scope.name} · ${scope.kind}` }));
}

export function plainOptions(values: readonly string[]): Option[] {
  return values.map((value) => ({ value, label: value.replace(/_/g, " ") }));
}

export interface MemoryOptions {
  me: Me | undefined;
  /** Every space the caller can read, which is the scope filter's vocabulary. */
  scopes: Scope[];
  /** The subset a write may target. */
  writableScopes: Scope[];
  /** The caller's own private space, where what they save is confirmed. */
  ownScope: Scope | undefined;
  /** The workspace on screen: the default for a memory they add. */
  homeScope: Scope | undefined;
  /** Everything a fact can be *about*, including teammates. */
  entities: Entity[];
  kinds: string[];
  /** Tags in use, the most used first. */
  tags: string[];
  isLoading: boolean;
}

export function useMemoryOptions(extraKinds: readonly string[] = []): MemoryOptions {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/v1/auth/me") });
  const entities = useQuery({
    queryKey: ["entities", "all"],
    queryFn: () => api<Entities>("/v1/entities"),
    staleTime: 60_000,
  });
  // Under "memories", so adding or retagging one refreshes the filters too.
  const facets = useQuery({
    queryKey: ["memories", "facets"],
    queryFn: () => api<MemoryFacets>("/v1/memories/facets"),
    staleTime: 60_000,
  });

  const scopes = me.data?.scopes ?? [];
  const observed = (facets.data?.kinds ?? []).map((kind) => kind.value);
  return {
    me: me.data,
    scopes,
    writableScopes: scopes.filter((scope) => scope.writable),
    ownScope: scopes.find((scope) => scope.id === me.data?.own_entity_id),
    homeScope: scopes.find(
      (scope) => scope.id === (me.data?.workspace_id ?? me.data?.own_entity_id),
    ),
    entities: (entities.data?.items ?? []).filter((entity) => !entity.archived_at),
    kinds: [...new Set([...observed, ...extraKinds].filter(Boolean))].sort((left, right) =>
      left.localeCompare(right),
    ),
    tags: (facets.data?.tags ?? []).map((tag) => tag.value),
    isLoading: me.isLoading || entities.isLoading,
  };
}
