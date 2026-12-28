import useSWRInfinite from "swr/infinite";
import { useCallback, useEffect, useState } from "react";
import { ApiError, get } from "@/lib/api";

const PER = 24;

/** A long list a page at a time. ask: what is wanted, in words the server knows; a change starts at the top again, and the old list stays until the new one is
 * here. Coming back to a list shows it at once, as far as it was, and looks behind the scenes whether it is still right. */
export function usePages<P extends { next: number | null }>(name: string, ask: Record<string, string>) {
  const words = new URLSearchParams(Object.entries(ask).filter(([, v]) => v)).toString();
  const { data, error, size, setSize, mutate, isLoading } = useSWRInfinite<P, ApiError>((i) => `${name}?${words ? `${words}&` : ""}skip=${i * PER}&n=${PER}`, get, { parallel: true, revalidateFirstPage: false, revalidateOnMount: true, revalidateOnFocus: false, keepPreviousData: true });
  const n = data?.length ?? 0, load = useCallback(() => void setSize(n + 1), [n, setSize]);
  return { pages: data, error, mutate, old: isLoading && n > 0, more: { more: data?.at(-1)?.next != null, busy: isLoading || (size > n && !error), failed: !!error, load } };
}

/** Things that moved from one page to the next between two answers come once. */
export const once = <T extends { id: string }>(l: T[]) => [...new Map(l.map((x) => [x.id, x])).values()];

/** What somebody types, once they stop for a moment. */
export function useSettled(value: string, ms = 250) {
  const [now, set] = useState(value);
  useEffect(() => { const wait = setTimeout(() => set(value), ms); return () => clearTimeout(wait); }, [value, ms]);
  return now;
}
