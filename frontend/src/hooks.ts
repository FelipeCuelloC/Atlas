import { useEffect, useState } from "react";
import type { DataMode } from "./types";

interface RemoteState<T> {
  data: T;
  mode: DataMode;
  loading: boolean;
  error: string | null;
}

export function useRemoteData<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  fallback: T,
  dependencyKey = "default",
  enabled = true,
): RemoteState<T> {
  const [state, setState] = useState<RemoteState<T>>({
    data: fallback,
    mode: "demo",
    loading: true,
    error: null,
  });

  useEffect(() => {
    const controller = new AbortController();
    if (!enabled) {
      setState({ data: fallback, mode: "demo", loading: false, error: null });
      return () => controller.abort();
    }
    setState((current) => ({ ...current, loading: true, error: null }));
    loader(controller.signal)
      .then((data) => setState({ data, mode: "live", loading: false, error: null }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({
          data: fallback,
          mode: "demo",
          loading: false,
          error: error instanceof Error ? error.message : "No fue posible consultar Atlas.",
        });
      });
    return () => controller.abort();
  }, [dependencyKey, enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  return state;
}
