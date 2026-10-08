export interface ProjectFocus {
  focus: "colombian_fixed_income";
  freeze_legacy: boolean;
  started_on: string;
  review_on: string;
  disclaimer: string;
  automatic_unfreeze: false;
  monitor_status: string;
  postmaker_status: string;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}
const legacy = ["company", "quant", "lab", "phase4", "world", "economic-brain"];
const tes = ["monitor", "curva", "bono", "inflacion", "eventos", "catalogo", "publicar", "jobs", "library"];
// Congelado: solo páginas TES. Quant y Fase 4 conservan vistas históricas de solo lectura, pero no son visibles
// (sin atajos ni alias): se llega por el enlace «Historial heredado» de Trabajos.
export const visiblePageIds = (frozen: boolean): string[] => frozen ? [...tes] : [...tes, ...legacy];
export const frozenPage = (page: string, frozen: boolean): boolean => frozen && ["company", "lab", "world", "economic-brain"].includes(page);
