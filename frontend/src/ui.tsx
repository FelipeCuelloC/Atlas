import type { ReactNode } from "react";
import type { ApiState } from "./hooks";

/** A titled block. `aside` holds its controls; nothing decorative. */
export function Panel({ title, aside, children, className = "" }: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <header><h2>{title}</h2>{aside ? <div className="panel-aside">{aside}</div> : null}</header>
      {children}
    </section>
  );
}

/** Loading and failure states for one resource, so a panel never shows invented numbers. */
export function Loadable<T>({ state, children, empty }: {
  state: ApiState<T>;
  children: (data: T) => ReactNode;
  empty?: string;
}) {
  if (state.data !== null) return <>{children(state.data)}</>;
  if (state.loading) return <div className="empty">Cargando…</div>;
  return <div className="empty error">{state.error ?? empty ?? "Sin datos."}</div>;
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="facts">
      {rows.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}

export function Flag({ ok, yes = "OK", no = "NO" }: { ok: boolean; yes?: string; no?: string }) {
  return <span className={ok ? "up" : "down"}>{ok ? yes : no}</span>;
}
