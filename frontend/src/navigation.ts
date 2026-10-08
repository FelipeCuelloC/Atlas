export type PageId =
  | "monitor" | "curva" | "bono" | "inflacion" | "eventos" | "catalogo" | "publicar" | "jobs" | "library"
  | "company" | "quant" | "lab" | "phase4" | "world" | "economic-brain";
export interface PageSpec {id: PageId; label: string; aliases: string[]; shortcut: string; group: string; description: string}
// Las páginas heredadas no tienen tecla: solo se abren por alias o desde el menú cuando el congelamiento está desactivado.
export const PAGES: PageSpec[] = [
  {id:"monitor",label:"Monitor",aliases:["mon","monitor","inicio"],shortcut:"1",group:"Mercado",description:"¿Qué se movió en la curva TES y qué requiere atención?"},
  {id:"curva",label:"Curva",aliases:["curva","crv","tes"],shortcut:"2",group:"Mercado",description:"Curva cero cupón COP y UVR, series, forwards y componentes principales."},
  {id:"bono",label:"Bono",aliases:["bono","bond"],shortcut:"3",group:"Mercado",description:"Precio, rendimiento y riesgo de un bono; el cálculo lo hace el servidor."},
  {id:"inflacion",label:"Inflación",aliases:["inflacion","inflación","bei","infl"],shortcut:"4",group:"Mercado",description:"Compensación por inflación implícita y tasa real de política."},
  {id:"eventos",label:"Eventos",aliases:["eventos","ev","calendario"],shortcut:"5",group:"Mercado",description:"Calendario oficial y reacción de la curva a los cambios de tasa."},
  {id:"catalogo",label:"Catálogo",aliases:["catalogo","catálogo","cat"],shortcut:"6",group:"Producto",description:"Productos sellados, sus instancias, insumos y huellas."},
  {id:"publicar",label:"Publicar",aliases:["publicar","pub","linkedin"],shortcut:"7",group:"Producto",description:"Compuerta de revisión, vista previa del monitor y pronósticos."},
  {id:"jobs",label:"Trabajos",aliases:["job","jobs","trabajos","trab"],shortcut:"8",group:"Operación",description:"Ejecuciones locales, progreso y errores accionables."},
  {id:"library",label:"Biblioteca",aliases:["biblioteca","papers","lib"],shortcut:"9",group:"Conocimiento",description:"Papers, PDFs locales y fundamentos de los métodos de Atlas."},
  {id:"company",label:"Empresa",aliases:["emp","empresa","eq"],shortcut:"",group:"Investigación",description:"Estados, escenarios y evidencia de cada empresa."},
  {id:"quant",label:"Quant",aliases:["qnt","quant"],shortcut:"",group:"Investigación",description:"Estrategias, referencias y límites de la evidencia."},
  {id:"lab",label:"Laboratorio",aliases:["lab","laboratorio"],shortcut:"",group:"Investigación",description:"Experimentos y propuestas; resultados positivos y negativos."},
  {id:"world",label:"Mundo",aliases:["mundo","wld","world"],shortcut:"",group:"Investigación",description:"Eventos, relaciones y caminos de exposición temporal."},
  {id:"economic-brain",label:"Economic Brain",aliases:["brain","economia"],shortcut:"",group:"Investigación",description:"Eventos macro y horizontes 6, 12, 24 y 48 meses; estimación pendiente."},
  {id:"phase4",label:"Fase 4",aliases:["f4","fase4","fase","paper"],shortcut:"",group:"Operación",description:"Continuidad, riesgo y evidencia prospectiva de la cartera sombra."},
];
export const NAV_GROUPS = ["Mercado", "Producto", "Investigación", "Conocimiento", "Operación"];

/** Página que corresponde a un alias, número o tecla, buscando SOLO entre las páginas visibles. */
export function resolvePage(text: string, visible: readonly string[]): PageSpec | undefined {
  const needle = text.trim().toLowerCase();
  if (!needle) return undefined;
  return PAGES.find((page) => visible.includes(page.id) && (page.aliases.includes(needle) || (page.shortcut !== "" && page.shortcut === needle)));
}
export const resolveShortcut = (key: string, visible: readonly string[]): PageSpec | undefined =>
  key.length === 1 ? PAGES.find((page) => visible.includes(page.id) && page.shortcut !== "" && page.shortcut === key) : undefined;

export interface Route {
  page: PageId; ticker?: string; paperId?: string; versionHash?: string; pdfPage: number; moduleFilter: string;
  product?: string; instance?: string;
}
export function readRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const parts = path.split("/");
  const known = PAGES.find((item) => item.id === parts[0]);
  const page = known?.id ?? "monitor";
  const route: Route = { page, pdfPage: 1, moduleFilter: new URLSearchParams(query).get("module") ?? "" };
  if (page === "company" && /^[A-Za-z0-9.-]{1,10}$/.test(parts[1] ?? "")) route.ticker = parts[1].toUpperCase();
  if (page === "catalogo" && /^[a-z0-9][a-z0-9-]{0,63}$/.test(parts[1] ?? "") && /^[A-Za-z0-9._-]{1,80}$/.test(parts[2] ?? "")) {
    route.product = parts[1];
    route.instance = parts[2];
  }
  if (page === "library") {
    if (/^[a-z0-9][a-z0-9-]{0,79}$/.test(parts[1] ?? "")) route.paperId = parts[1];
    if (/^[a-f0-9]{64}$/.test(parts[2] ?? "")) route.versionHash = parts[2];
    const number = Number(parts[3]);
    if (Number.isSafeInteger(number) && number > 0) route.pdfPage = number;
  }
  return route;
}
