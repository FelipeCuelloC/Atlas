import { useState } from "react";
import type { ReactNode } from "react";
import { atlasApi } from "../api";
import { ExactTag } from "../components/TesParts";
import { day, isNumber, num, stamp } from "../format";
import { useApi } from "../hooks";
import type { TesCatalogProduct, TesEnvelope } from "../tesTypes";
import { Facts, Loadable, Panel } from "../ui";

const short = (hash: string | null | undefined) => (hash ? hash.slice(0, 10) : "—");
const productKey = (product: TesCatalogProduct) => product.product_id ?? product.id ?? "";

function scalar(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : num(value, 4);
  if (typeof value === "boolean") return value ? "sí" : "no";
  return String(value);
}

const isScalar = (value: unknown) => value === null || ["string", "number", "boolean"].includes(typeof value);
const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const ROW_LIMIT = 60;

/** Vista genérica y compacta de un bloque JSON: clave/valor, tablas para listas de objetos planos. */
export function DataView({ value, depth = 0 }: { value: unknown; depth?: number }): ReactNode {
  if (isScalar(value)) return <span className="mono">{scalar(value)}</span>;
  if (depth > 5) return <span className="dim">…</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="dim">vacío</span>;
    if (value.every(isScalar)) {
      return <span className="mono">{value.slice(0, 24).map(scalar).join(", ")}{value.length > 24 ? ` … (${value.length})` : ""}</span>;
    }
    if (value.every((item) => isRecord(item) && Object.values(item).every((cell) => isScalar(cell) || (Array.isArray(cell) && cell.every(isScalar))))) {
      const rows = value as Record<string, unknown>[];
      const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
      return <div className="table-wrap"><table className="data tes-table">
        <thead><tr>{columns.map((column) => <th key={column} className="num">{column}</th>)}</tr></thead>
        <tbody>{rows.slice(0, ROW_LIMIT).map((row, index) => <tr key={index}>{columns.map((column) => (
          <td key={column} className="num">{Array.isArray(row[column]) ? (row[column] as unknown[]).map(scalar).join(", ") : scalar(row[column])}</td>
        ))}</tr>)}</tbody>
      </table>{rows.length > ROW_LIMIT ? <p className="note">Mostrando {ROW_LIMIT} de {rows.length} filas.</p> : null}</div>;
    }
    return <div>{value.slice(0, ROW_LIMIT).map((item, index) => <details key={index}><summary>[{index}]</summary><DataView value={item} depth={depth + 1} /></details>)}</div>;
  }
  if (isRecord(value)) {
    const entries = Object.entries(value);
    if (!entries.length) return <span className="dim">vacío</span>;
    return <dl className="kv">{entries.map(([key, item]) => (
      <div key={key} style={{ display: "contents" }}>
        <dt>{key}</dt>
        <dd>{isScalar(item) ? scalar(item) : depth >= 1 ? <details><summary>{Array.isArray(item) ? `${item.length} elementos` : `${Object.keys(item as object).length} campos`}</summary><DataView value={item} depth={depth + 1} /></details> : <DataView value={item} depth={depth + 1} />}</dd>
      </div>
    ))}</dl>;
  }
  return <span className="mono">{String(value)}</span>;
}

function Envelope({ envelope }: { envelope: TesEnvelope }) {
  return <>
    <Panel title={`${envelope.product_id} · ${day(envelope.as_of)}`} aside={<a href="#/catalogo">volver al catálogo</a>}>
      <Facts rows={[
        ["Instancia", <span className="mono">{envelope.instance_id}</span>],
        ["Datos al", day(envelope.as_of)],
        ["Construido", stamp(envelope.built_at)],
        ["Versión de código", <span className="mono">{envelope.code_version}</span>],
        ["Build del análisis", <span className="mono">{short(envelope.analytics_build_id)}</span>],
        ["Vintage", envelope.vintage],
        ["Huella SHA-256", <span className="mono" title={envelope.sha256}>{short(envelope.sha256)}</span>],
        ["Reemplaza a", envelope.supersedes ? <span className="mono">{envelope.supersedes}</span> : "—"],
      ]} />
    </Panel>
    <Panel title="Insumos">
      {envelope.inputs.length ? <table className="data tes-table"><thead><tr><th className="text">Serie</th><th className="text">Fuente</th><th className="num">Último dato</th><th className="num">Filas</th><th className="num">Huella</th></tr></thead>
        <tbody>{envelope.inputs.map((input, index) => (
          <tr key={`${input.series}:${index}`}>
            <td className="text">{input.series ?? "—"}</td>
            <td className="text">{input.source_url ? <a href={input.source_url} target="_blank" rel="noreferrer">{input.source_id ?? "fuente"} ↗</a> : input.source_id ?? "—"}</td>
            <td className="num">{day(input.last_observed_on)}</td><td className="num">{isNumber(input.rows) ? input.rows.toLocaleString("es-CO") : "—"}</td>
            <td className="num" title={input.raw_sha256}>{short(input.raw_sha256)}</td>
          </tr>
        ))}</tbody></table> : <div className="empty">Este producto no declara insumos.</div>}
    </Panel>
    <div className="grid two-grid">
      <Panel title="Exactitud y convenciones"><DataView value={{ exactness: envelope.exactness, conventions: envelope.conventions }} /></Panel>
      <Panel title="Avisos y atribución">
        {envelope.flags.length ? <ul className="plain">{envelope.flags.map((flag) => <li key={flag}>{flag.replaceAll("_", " ")}</li>)}</ul> : <div className="empty">Sin avisos.</div>}
        <ul className="plain">{envelope.attribution.map((text) => <li key={text} className="dim">{text}</li>)}</ul>
        <p className="note">{envelope.disclaimer}</p>
      </Panel>
    </div>
    <Panel title="Datos"><DataView value={envelope.data} /></Panel>
  </>;
}

function InstanceDetail({ product, instance }: { product: string; instance: string }) {
  const state = useApi((signal) => atlasApi.tesCatalogInstance(product, instance, signal), `${product}/${instance}`);
  return <Loadable state={state}>{(envelope) => <Envelope envelope={envelope} />}</Loadable>;
}

export function CatalogScreen({ product, instance }: { product?: string; instance?: string }) {
  const state = useApi(atlasApi.tesCatalog, "tes-catalog");
  const [open, setOpen] = useState<string | null>(null);
  if (product && instance) return <div className="stack"><InstanceDetail product={product} instance={instance} /></div>;
  return <div className="stack">
    <Panel title="Productos sellados">
      <Loadable state={state}>{(data) => data.products.length ? <>
        <table className="data tes-table clickable">
          <thead><tr><th className="text">Producto</th><th className="text">Pregunta que responde</th><th className="text">Cadencia</th><th className="text">Tipo</th><th className="num">Instancias</th><th className="num">Última</th></tr></thead>
          <tbody>{data.products.map((row) => {
            const key = productKey(row);
            const latest = [...row.instances].sort((a, b) => b.as_of.localeCompare(a.as_of) || b.built_at.localeCompare(a.built_at))[0];
            return <tr key={key} className={open === key ? "selected" : ""} onClick={() => setOpen(open === key ? null : key)}>
              <td className="text"><b>{row.title ?? key}</b><div className="sci">{key}</div></td>
              <td className="text">{row.question ?? "—"}</td><td className="text">{row.cadence ?? "—"}</td><td className="text"><ExactTag value={row.exactness} /></td>
              <td className="num">{row.instances.length}</td><td className="num">{latest ? day(latest.as_of) : "—"}</td>
            </tr>;
          })}</tbody>
        </table>
        <p className="note">Clic en un producto para ver sus instancias. Cada instancia es un archivo sellado con huella; reconstruir con los mismos insumos no crea otra.</p>
      </> : <div className="empty">El catálogo no tiene productos: ejecuta «run analitica» y luego construye el catálogo.</div>}</Loadable>
    </Panel>
    {open ? <Loadable state={state}>{(data) => {
      const row = data.products.find((item) => productKey(item) === open);
      if (!row) return null;
      const instances = [...row.instances].sort((a, b) => b.as_of.localeCompare(a.as_of) || b.built_at.localeCompare(a.built_at));
      return <Panel title={`Instancias · ${row.title ?? open}`}>
        {instances.length ? <table className="data tes-table"><thead><tr><th className="text">Datos al</th><th className="num">Construida</th><th className="num">SHA</th><th className="text">Estado</th><th className="text" /></tr></thead>
          <tbody>{instances.map((item) => (
            <tr key={item.instance_id}>
              <td className="text mono">{day(item.as_of)}</td><td className="num">{stamp(item.built_at)}</td>
              <td className="num" title={item.sha256}>{short(item.sha256)}</td>
              <td className="text">{item.superseded_by ? <span className="dim">reemplazada por {short(item.superseded_by)}</span> : "vigente"}</td>
              <td className="text"><a href={`#/catalogo/${encodeURIComponent(open)}/${encodeURIComponent(item.instance_id)}`}>abrir</a></td>
            </tr>
          ))}</tbody></table> : <div className="empty">Sin instancias construidas.</div>}
      </Panel>;
    }}</Loadable> : null}
  </div>;
}
