import { useCallback } from "react";
import { atlasApi } from "../api";
import { academicLabel } from "../academicTypes";
import { useApi } from "../hooks";
import { Loadable } from "../ui";

export function MethodReferences({ module }: { module: string }) {
  const fetch = useCallback((signal?: AbortSignal) => atlasApi.academicMethods(module, signal), [module]);
  const methods = useApi(fetch, module);
  return <details className="method-references"><summary>Métodos y fundamentos académicos</summary>
    <p className="note">Una cita fundamenta una afirmación; la validación de Atlas se evalúa por separado.</p>
    <Loadable state={methods}>{(data) => data.methods.map((method) => <article key={method.method_id}>
      <h3>{method.name}</h3><p>{method.claim}</p>
      <p className="method-status">{academicLabel(method.implementation_status)} · {academicLabel(method.validation_status)}</p>
      <p className="dim">Supuestos: {method.assumptions.join(" ")}</p>
      <p className="warn">{method.limits.join(" ")}</p>
      {method.references.length ? method.references.map((reference) => <a className="reference-link" key={`${reference.paper_id}-${reference.claim_id}`}
        href={`#/library/${reference.paper_id}${reference.version_hash && reference.page ? `/${reference.version_hash}/${reference.page}` : ""}`}>
        {academicLabel(reference.relation)} · {reference.paper_id} · {reference.page ? `página ${reference.page}` : "ubicación pendiente"}
      </a>) : <p className="dim">Cobertura bibliográfica pendiente o fundamento de ingeniería.</p>}
    </article>)}</Loadable>
    <a className="reference-link" href={`#/library?module=${encodeURIComponent(module)}`}>Explorar Biblioteca</a>
  </details>;
}
