export type PageId = "monitor" | "company" | "quant" | "lab" | "phase4" | "world" | "jobs" | "library" | "economic-brain" | "postmaker";
export const PAGES: {id: PageId; label: string; aliases: string[]; shortcut: string; group: string; description: string}[] = [
  {id:"monitor",label:"Monitor",aliases:["mon","monitor","inicio"],shortcut:"1",group:"Inicio",description:"Salud de datos, empresas y actividad de investigación."},
  {id:"company",label:"Empresa",aliases:["emp","empresa","eq"],shortcut:"2",group:"Investigación",description:"Estados, escenarios y evidencia de cada empresa."},
  {id:"quant",label:"Quant",aliases:["qnt","quant"],shortcut:"3",group:"Investigación",description:"Estrategias, referencias y límites de la evidencia."},
  {id:"lab",label:"Laboratorio",aliases:["lab","laboratorio"],shortcut:"4",group:"Investigación",description:"Experimentos y propuestas; resultados positivos y negativos."},
  {id:"world",label:"Mundo",aliases:["mundo","wld","world"],shortcut:"6",group:"Investigación",description:"Eventos, relaciones y caminos de exposición temporal."},
  {id:"economic-brain",label:"Economic Brain",aliases:["brain","economia"],shortcut:"9",group:"Investigación",description:"Eventos macro y horizontes 6, 12, 24 y 48 meses; estimación pendiente."},
  {id:"library",label:"Biblioteca",aliases:["biblioteca","papers","lib"],shortcut:"8",group:"Conocimiento",description:"Papers, PDFs locales y fundamentos de los métodos de Atlas."},
  {id:"phase4",label:"Fase 4",aliases:["f4","fase4","fase","paper"],shortcut:"5",group:"Operación",description:"Continuidad, riesgo y evidencia prospectiva de la cartera sombra."},
  {id:"postmaker",label:"Postmaker",aliases:["postmaker","linkedin"],shortcut:"0",group:"Publicación",description:"Imagen para LinkedIn basada en el monitor semanal; pendiente del Hito 2."},
  {id:"jobs",label:"Trabajos",aliases:["job","jobs","trabajos","trab"],shortcut:"7",group:"Operación",description:"Ejecuciones locales, progreso y errores accionables."},
];
export interface Route {
  page: PageId; ticker?: string; paperId?: string; versionHash?: string; pdfPage: number; moduleFilter: string;
}
export function readRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const parts = path.split("/");
  const known = PAGES.find((item) => item.id === parts[0]);
  const page = known?.id ?? "monitor";
  const route: Route = { page, pdfPage: 1, moduleFilter: new URLSearchParams(query).get("module") ?? "" };
  if (page === "company" && /^[A-Za-z0-9.-]{1,10}$/.test(parts[1] ?? "")) route.ticker = parts[1].toUpperCase();
  if (page === "library") {
    if (/^[a-z0-9][a-z0-9-]{0,79}$/.test(parts[1] ?? "")) route.paperId = parts[1];
    if (/^[a-f0-9]{64}$/.test(parts[2] ?? "")) route.versionHash = parts[2];
    const number = Number(parts[3]);
    if (Number.isSafeInteger(number) && number > 0) route.pdfPage = number;
  }
  return route;
}
