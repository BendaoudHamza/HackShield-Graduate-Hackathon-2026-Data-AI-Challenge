import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';

export interface Fetched<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/** GET a JSON resource; refetches when `path` changes. `path = null` skips the request. */
export function useFetch<T>(path: string | null): Fetched<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(path !== null);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);

  useEffect(() => {
    if (path === null) {
      setLoading(false);
      return;
    }
    const id = ++latest.current;
    setLoading(true);
    setError(null);
    api
      .get<T>(path)
      .then((d) => {
        if (id === latest.current) setData(d);
      })
      .catch((e: Error) => {
        if (id === latest.current) setError(e.message);
      })
      .finally(() => {
        if (id === latest.current) setLoading(false);
      });
  }, [path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

/** Moves keyboard focus to the page heading after a route change (screen-reader friendly). */
export function useFocusHeading(dep: unknown): React.RefObject<HTMLHeadingElement | null> {
  const ref = useRef<HTMLHeadingElement | null>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: false });
  }, [dep]);
  return ref;
}

/** Closes a dialog on Escape (keyboard users), in addition to the Carbon close button. */
export function useEscape(open: boolean, close: () => void): void {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    document.addEventListener('keydown', onKey, true); // capture: Carbon stops propagation inside the modal
    return () => document.removeEventListener('keydown', onKey, true);
  }, [open, close]);
}

/** Phone layout (below Carbon's md breakpoint, 672 px), kept in sync with the CSS media queries. */
export const PHONE_QUERY = '(max-width: 41.98rem)';

export function usePhone(): boolean {
  const [phone, setPhone] = useState(() => typeof window !== 'undefined' && window.matchMedia(PHONE_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(PHONE_QUERY);
    const on = () => setPhone(mq.matches);
    on();
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return phone;
}
