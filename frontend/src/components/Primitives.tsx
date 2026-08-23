import type { HTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "./Icons";

export function Card({ className = "", children, ...props }: HTMLAttributes<HTMLElement>) {
  return (
    <section className={`card ${className}`} {...props}>
      {children}
    </section>
  );
}

export function CardHeader({
  eyebrow,
  title,
  aside,
}: {
  eyebrow?: string;
  title: string;
  aside?: ReactNode;
}) {
  return (
    <header className="card-header">
      <div>
        {eyebrow ? <span className="eyebrow">{eyebrow}</span> : null}
        <h2>{title}</h2>
      </div>
      {aside ? <div className="card-aside">{aside}</div> : null}
    </header>
  );
}

export function Pill({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "good" | "warn" | "danger" | "blue" | "purple";
}) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function StatusDot({ active = true }: { active?: boolean }) {
  return <span className={`status-dot ${active ? "is-active" : ""}`} aria-hidden="true" />;
}

export function EmptyState({
  icon = "evidence",
  title,
  detail,
}: {
  icon?: IconName;
  title: string;
  detail: string;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon"><Icon name={icon} /></span>
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  );
}

export function Metric({
  label,
  value,
  detail,
  tone = "mint",
}: {
  label: string;
  value: string;
  detail?: string;
  tone?: "mint" | "blue" | "amber" | "purple" | "red";
}) {
  return (
    <div className={`metric metric-${tone}`}>
      <span className="metric-label">{label}</span>
      <strong>{value}</strong>
      {detail ? <small>{detail}</small> : null}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <span className={`skeleton ${className}`} aria-hidden="true" />;
}
