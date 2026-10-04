import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { atlasApi } from "../api";
import { academicLabel } from "../academicTypes";
import { useApi } from "../hooks";
import { Loadable, Panel } from "../ui";
const PdfReader = lazy(() => import("../components/PdfReader").then((module) => ({default: module.PdfReader})));

export function LibraryScreen({ paperId, versionHash, page = 1, moduleFilter = "", onNavigate }: {
  paperId?: string; versionHash?: string; page?: number; moduleFilter?: string;
  onNavigate: (paper: string, hash?: string, page?: number) => void;
}) {
  const [refresh, setRefresh] = useState(0);
  const library = useApi(atlasApi.library, refresh);
  const [search, setSearch] = useState("");
  const [module, setModule] = useState(moduleFilter);
  const [pdfFilter, setPdfFilter] = useState("all");
  const [publication, setPublication] = useState("all");
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState("");
  const [source, setSource] = useState("Archivo local seleccionado por el usuario");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  useEffect(() => { setFile(null); setRights(""); setFeedback(null); }, [paperId]);
  useEffect(() => { if (moduleFilter) setModule(moduleFilter); }, [moduleFilter]);
  const selected = library.data?.papers.find((paper) => paper.paper_id === paperId);
  const version = versionHash ? selected?.versions.find((item) => item.sha256 === versionHash) : selected?.versions[0];
  const verifiedVersion = selected?.verified_versions?.find((item) => item.sha256 === version?.sha256);
  const visible = useMemo(() => library.data?.papers.filter((paper) => {
    const text = `${paper.title} ${paper.authors.join(" ")} ${paper.year}`.toLocaleLowerCase();
    return text.includes(search.toLocaleLowerCase()) && (!module || paper.methods.some((method) => method.module === module))
      && (pdfFilter === "all" || (pdfFilter === "local") === (paper.versions.length > 0))
      && (publication === "all" || paper.publication_type === publication);
  }) ?? [], [library.data, search, module, pdfFilter, publication]);
  const changePage = useCallback((next: number) => { if (selected && version) onNavigate(selected.paper_id, version.sha256, next); }, [selected, version, onNavigate]);
  const importPdf = async () => {
    if (!selected || !file || !rights.trim()) return;
    if (file.size > 32*1024*1024) { setFeedback("El PDF supera el límite de 32 MiB."); return; }
    setBusy(true); setFeedback(null);
    try {
      const result = await atlasApi.importPdf(selected.paper_id, file, source, rights);
      setRefresh((value) => value+1); setFile(null);
      setFeedback("PDF importado. Repetir el mismo archivo conserva la versión existente.");
      onNavigate(selected.paper_id, result.version.sha256, 1);
    } catch (error) { setFeedback(error instanceof Error ? error.message : "No se pudo importar."); }
    finally { setBusy(false); }
  };
  return <>
    <details className="academic-policy"><summary>Criterios para seleccionar y usar papers</summary>
      <p>Reconocimiento, método, reproducibilidad, evidencia independiente, robustez y aplicabilidad se evalúan por separado. Las citas y el prestigio no sustituyen la revisión del contenido.</p>
      <p>Las fichas iniciales son propuestas del asistente; evaluación integral y estado editorial pendientes. Paper catalogado no significa modelo replicado ni inversión validada. Se conservan límites y resultados contrarios.</p>
      <p>Los documentos se guardan localmente para lectura privada, fuera de Git. Acceso público no equivale a permiso de redistribución. Nunca se evita un paywall.</p>
      <p><a href="https://sfdora.org/read/" target="_blank" rel="noreferrer">DORA</a> · <a href="https://www.aeaweb.org/journals/data/data-code-policy" target="_blank" rel="noreferrer">AEA: datos y código</a> · <a href="https://www.crossref.org/documentation/crossmark/" target="_blank" rel="noreferrer">Actualizaciones editoriales</a></p>
    </details>
    <div className={`library-layout ${selected ? "has-selection" : ""}`}>
      <Panel title="Catálogo académico" aside={<span>{visible.length} papers</span>}>
        <div className="library-filters">
          <input aria-label="Buscar papers" placeholder="Título, autor o año" value={search} onChange={(event) => setSearch(event.target.value)} />
          <select aria-label="Área" value={module} onChange={(event) => setModule(event.target.value)}><option value="">Todas las áreas</option>
            {[['monitor','Datos'],['company','Empresas'],['quant','Quant'],['lab','Laboratorio'],['world','Mundo'],['economic-brain','Economic Brain'],['phase4','Fase 4'],['jobs','Operación']].map(([value,label]) => <option key={value} value={value}>{label}</option>)}</select>
          <select aria-label="Disponibilidad PDF" value={pdfFilter} onChange={(event) => setPdfFilter(event.target.value)}><option value="all">Todos los documentos</option><option value="local">PDF local</option><option value="missing">Sin PDF local</option></select>
          <select aria-label="Tipo editorial" value={publication} onChange={(event) => setPublication(event.target.value)}><option value="all">Todos los tipos</option><option value="peer_reviewed">Artículo publicado</option><option value="working_paper">Documento de trabajo</option></select>
        </div>
        <Loadable state={library}>{() => <ul className="paper-list">{visible.map((paper) => <li key={paper.paper_id}><button className={paper.paper_id === paperId ? "selected" : ""} onClick={() => { setFeedback(null); onNavigate(paper.paper_id); }}>
          <strong>{paper.title}</strong><span>{paper.authors.join(" · ")} · {paper.year}</span>
          <span className={paper.versions.length ? "up" : "dim"}>{paper.versions.length ? `${paper.versions.length} PDF local` : "PDF pendiente"} · evaluación pendiente</span>
        </button></li>)}{!visible.length ? <li className="empty">No hay papers con estos filtros.</li> : null}</ul>}</Loadable>
      </Panel>
      {selected ? <div className="stack library-detail">
        <Panel title="Ficha académica" aside={<a href={selected.source_url} target="_blank" rel="noreferrer">Fuente original ↗</a>}>
          <div className="paper-details"><h2>{selected.title}</h2><p>{selected.authors.join(" · ")} · {selected.year}</p><p className="dim">{selected.identifier}</p>
            <p>{academicLabel(selected.publication_type)} · Estado editorial: {academicLabel(selected.editorial_status)}</p>
            <details><summary>Evaluación, supuestos y uso en Atlas</summary>
            <p><strong>Anotación de Atlas:</strong> {selected.summary}</p><p className="warn">{selected.limits.join(" ")}</p>
            <dl className="evaluation-grid">{Object.entries(selected.evaluation).map(([key,value]) => <div key={key}><dt>{academicLabel(key)}</dt><dd>{academicLabel(value)}</dd></div>)}</dl>
            <p className="note">Ficha propuesta por el asistente; revisión humana y lectura integral no registradas.</p>
            <h3>Uso en Atlas</h3>{selected.methods.map((method) => <div key={method.method_id} className="paper-method"><strong>{method.name}</strong><p>{academicLabel(method.implementation_status)} · {academicLabel(method.validation_status)}</p><p className="dim">{method.limits.join(" ")}</p></div>)}
            </details>
          </div>
        </Panel>
        <Panel title="Documento local" aside={selected.versions.length ? <select aria-label="Versión PDF" value={version?.sha256 ?? ""} onChange={(event) => onNavigate(selected.paper_id, event.target.value, 1)}>{selected.versions.map((item) => <option key={item.sha256} value={item.sha256}>{item.sha256.slice(0,12)} · {item.imported_at.slice(0,10)}</option>)}</select> : undefined}>
          {version ? <><p className="note">Versión: {verifiedVersion?.version_label ?? "Edición editorial sin verificar para este archivo"} · acceso: {version.rights_basis} · fuente: {version.source}</p><Suspense fallback={<p className="empty">Cargando lector local…</p>}><PdfReader key={version.sha256} url={atlasApi.pdfUrl(selected.paper_id, version.sha256)} initialPage={page} onPageChange={changePage} /></Suspense></> : <p className="empty">{versionHash ? "Versión solicitada no disponible; elija una versión registrada." : selected.pdf_reason}</p>}
          <details className="import-form"><summary>Importar PDF para este paper</summary>
            {library.data?.library_actions_enabled ? <div>
              <label>Archivo PDF (máximo 32 MiB)<input type="file" accept="application/pdf,.pdf" onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label>
              <label>Origen<input value={source} maxLength={2048} onChange={(event) => setSource(event.target.value)} /></label>
              <label>Base de acceso para lectura privada<input value={rights} maxLength={2048} placeholder="Ej.: copia facilitada por el autor para consulta" onChange={(event) => setRights(event.target.value)} /></label>
              <button className="primary" disabled={busy || !file || !rights.trim() || !source.trim()} onClick={() => void importPdf()}>{busy ? "Importando…" : "Importar PDF"}</button>
            </div> : <p className="note">Este servidor es de solo lectura. Abra Atlas de escritorio o habilite la importación local.</p>}
            {feedback ? <p role="status">{feedback}</p> : null}
          </details>
        </Panel>
      </div> : <Panel title="Lectura y evidencia"><div className="empty">Seleccione un paper para revisar sus supuestos, métodos asociados y PDF. Las referencias se conectan con todo Atlas; un documento no certifica sus resultados.</div>{paperId && library.data ? <p className="empty error">Paper no encontrado en este catálogo.</p> : null}</Panel>}
    </div>
  </>;
}
