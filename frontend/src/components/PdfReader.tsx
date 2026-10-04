import { useEffect, useRef, useState } from "react";
import { getDocument, GlobalWorkerOptions, TextLayer } from "pdfjs-dist/legacy/build/pdf.mjs";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import "pdfjs-dist/web/pdf_viewer.css";

GlobalWorkerOptions.workerSrc = workerUrl;

export function PdfReader({ url, initialPage = 1, onPageChange }: {
  url: string; initialPage?: number; onPageChange: (page: number) => void;
}) {
  const [document, setDocument] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [zoom, setZoom] = useState(0);
  const canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const page = Math.max(1, Math.min(initialPage, document?.numPages ?? initialPage));

  useEffect(() => {
    let disposed = false;
    setDocument(null); setError(null); setLoading(true); setZoom(0);
    const assets = new URL("./pdf-assets/", window.location.href.split("#")[0]).href;
    const options = { url, isEvalSupported: false, enableXfa: false,
      cMapUrl: `${assets}cmaps/`, cMapPacked: true, standardFontDataUrl: `${assets}standard_fonts/`,
      wasmUrl: `${assets}wasm/`, useWasm: false };
    const task = getDocument(options);
    task.onPassword = () => { if (!disposed) { setError("PDF cifrado: importe una copia legible que tenga permiso de consultar."); setLoading(false); } void task.destroy(); };
    void task.promise.then((pdf) => { if (!disposed) setDocument(pdf); })
      .catch((reason: unknown) => { if (!disposed) { setLoading(false); setError(`No se pudo leer el PDF: ${reason instanceof Error ? reason.message : String(reason)}`); } });
    return () => { disposed = true; void task.destroy(); };
  }, [url]);

  useEffect(() => {
    if (!document || !canvas.current || !layer.current) return;
    let disposed = false;
    let rendering: RenderTask | null = null;
    let text: TextLayer | null = null;
    const target = canvas.current;
    const textTarget = layer.current;
    setLoading(true); setError(null); textTarget.replaceChildren();
    void (async () => {
      const pdfPage = await document.getPage(page);
      if (disposed) return;
      const base = pdfPage.getViewport({ scale: 1 });
      const scale = zoom || Math.min(1.5, Math.max(0.25, ((frame.current?.clientWidth ?? 650)-32)/base.width));
      const viewport = pdfPage.getViewport({ scale });
      const ratio = window.devicePixelRatio || 1;
      target.width = Math.floor(viewport.width * ratio); target.height = Math.floor(viewport.height * ratio);
      target.style.width = `${viewport.width}px`; target.style.height = `${viewport.height}px`;
      textTarget.style.width = `${viewport.width}px`; textTarget.style.height = `${viewport.height}px`;
      textTarget.style.setProperty("--scale-factor", String(scale));
      textTarget.style.setProperty("--total-scale-factor", String(scale));
      rendering = pdfPage.render({ canvas: target, viewport, transform: [ratio, 0, 0, ratio, 0, 0] });
      await rendering.promise;
      if (disposed) return;
      const content = await pdfPage.getTextContent();
      if (disposed) return;
      text = new TextLayer({ textContentSource: content, container: textTarget, viewport });
      await text.render();
      if (!disposed) setLoading(false);
    })().catch((reason: unknown) => {
      if (!disposed) { setLoading(false); setError(`No se pudo mostrar esta página: ${reason instanceof Error ? reason.message : String(reason)}`); }
    });
    return () => { disposed = true; rendering?.cancel(); text?.cancel(); };
  }, [document, page, zoom]);

  return <section className="pdf-reader" aria-label="Lector PDF">
    <div className="pdf-controls">
      <button disabled={!document || page <= 1} onClick={() => onPageChange(page-1)} aria-label="Página anterior">←</button>
      <label>Página <input type="number" min={1} max={document?.numPages ?? 1} value={page} disabled={!document}
        onChange={(event) => { const value = Number(event.target.value); if (Number.isInteger(value) && value >= 1 && value <= (document?.numPages ?? 1)) onPageChange(value); }} /></label>
      <span>de {document?.numPages ?? "…"}</span>
      <button disabled={!document || page >= document.numPages} onClick={() => onPageChange(page+1)} aria-label="Página siguiente">→</button>
      <label>Zoom <select value={zoom} onChange={(event) => setZoom(Number(event.target.value))}>
        <option value={0}>Ajustar al ancho</option><option value={0.75}>75 %</option><option value={1}>100 %</option><option value={1.25}>125 %</option><option value={1.5}>150 %</option>
      </select></label>
      <a href={url} download>Guardar copia</a>
    </div>
    {loading ? <p className="note" role="status">Cargando página…</p> : null}
    {error ? <p className="empty error" role="alert">{error}</p> : null}
    <div className="pdf-frame" ref={frame}><div className="pdf-page"><canvas ref={canvas} aria-label={`Página ${page} del documento`} /><div className="textLayer" ref={layer} /></div></div>
    <p className="note">Página del archivo PDF · texto original · lectura local · sin ejecutar acciones del documento.</p>
  </section>;
}
