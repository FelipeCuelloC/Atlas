import { useEffect, useRef, useState } from "react";

export interface ApiState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/**
 * Load one API resource. There is no demo fallback: when Atlas cannot answer, the screen says so.
 * `key` reloads on change; `refreshMs` polls; a poll that fails keeps the last good data.
 */
export function useApi<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  key: string | number = "",
  refreshMs = 0,
  enabled = true,
): ApiState<T> {
  const [state, setState] = useState<ApiState<T>>({ data: null, loading: enabled, error: null });
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    if (!enabled) {
      setState({ data: null, loading: false, error: null });
      return;
    }
    const controller = new AbortController();
    let timer: number | undefined;
    setState((current) => ({ data: null, loading: true, error: current.error }));
    const load = () => {
      loaderRef.current(controller.signal)
        .then((data) => setState({ data, loading: false, error: null }))
        .catch((error: unknown) => {
          if (error instanceof DOMException && error.name === "AbortError") return;
          const message = error instanceof Error ? error.message : "No fue posible consultar Atlas.";
          setState((current) => ({ data: current.data, loading: false, error: message }));
        })
        .finally(() => {
          if (refreshMs > 0 && !controller.signal.aborted) timer = window.setTimeout(load, refreshMs);
        });
    };
    load();
    return () => {
      controller.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [key, refreshMs, enabled]);

  return state;
}
