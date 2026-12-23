import { createContext, useContext } from "react";
import {
  useMutation,
  useQueryClient,
  useSuspenseQuery,
} from "@tanstack/react-query";
import type { components } from "./schema";
export type S = components["schemas"];
export type Role = S["OwnRole"]["role"];
export type Contract = S["ContractOut"];
export type Org = S["OrganizationOut"];
export type Params = Record<string, string | number | undefined>;
export const canManage = (role: Role) => role === "OWNER" || role === "ADMIN";
export const canEditVendor = (role: Role) => role !== "VIEWER";
export function params(values: Params) {
  const search = new URLSearchParams();
  for (const [key, val] of Object.entries(values))
    if (val !== undefined && val !== "") search.set(key, String(val));
  return search.toString();
}
export const messages: Record<number, string> = {
  401: "Your session expired. Sign in again.",
  403: "Your role does not permit this action.",
  404: "Record unavailable in this organization.",
  409: "This change conflicts with the current record.",
  422: "Check the entered values.",
  503: "Service unavailable. Try again shortly.",
};
export class ApiError extends Error {
  constructor(
    public status: number,
    detail: unknown,
  ) {
    super(
      status === 422 && Array.isArray(detail)
        ? detail.map((d) => d.loc.slice(1).join(" ") + ": " + d.msg).join(". ")
        : [409, 422].includes(status) && typeof detail === "string"
          ? detail
          : messages[status] ||
            "Unable to load data. Check the connection and retry.",
    );
  }
}
export function client(token = "", expire = () => {}) {
  return async function request<T>(
    path: string,
    method = "GET",
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    const res = await fetch("/api/v1" + path, {
      method,
      signal,
      cache: "no-store",
      headers: {
        ...(token ? { Authorization: "Bearer " + token } : {}),
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    }).catch((e) => {
      if (signal?.aborted) throw e;
      throw new ApiError(0, null);
    });
    if (!res.ok) {
      if (res.status === 401 && token) expire();
      throw new ApiError(
        res.status,
        (await res.json().catch(() => ({}))).detail,
      );
    }
    return res.status === 204 ? (undefined as T) : await res.json();
  };
}
type Session = { request: ReturnType<typeof client>; logout: () => void };
export const Auth = createContext<Session>(null!);
export const Workspace = createContext<{
  org: Org;
  role: Role;
  day: string;
  reference: string;
  setReference: (date: string) => void;
  code: string;
  setCode: (code: string) => void;
  days: number;
  setDays: (n: number) => void;
  notify: (message: string) => void;
}>(null!);
export const useWorkspace = () => useContext(Workspace);
export async function all<T>(
  request: Session["request"],
  path: string,
  query: Params = {},
  signal?: AbortSignal,
) {
  const rows: T[] = [];
  for (;;) {
    const part = await request<T[]>(
      path + "?" + params({ ...query, limit: 100, offset: rows.length }),
      "GET",
      undefined,
      signal,
    );
    rows.push(...part);
    if (part.length < 100) return rows;
  }
}
export function useData<T>(path: string, query: Params = {}, collect = false) {
  const { org } = useWorkspace();
  const { request } = useContext(Auth);
  const url = "/organizations/" + org.id + path;
  return useSuspenseQuery({
    queryKey: [org.id, path, query, collect],
    queryFn: ({ signal }) =>
      collect
        ? (all(request, url, query, signal) as Promise<T>)
        : request<T>(url + "?" + params(query), "GET", undefined, signal),
  }).data;
}
export function useList<K extends keyof S>(path: string, query: Params = {}) {
  return useData<S[K][]>(path, query, true);
}
export function useWrite(done?: () => void) {
  const { request } = useContext(Auth);
  const cache = useQueryClient();
  const { org, notify } = useWorkspace();
  return useMutation({
    mutationFn: ({
      path,
      body,
      method = "POST",
    }: {
      path: string;
      body?: unknown;
      method?: string;
    }) => request("/organizations/" + org.id + path, method, body),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: [org.id] });
      if (!done) await cache.invalidateQueries({ queryKey: ["identity"] });
      notify("Changes saved");
      done?.();
    },
  });
}
