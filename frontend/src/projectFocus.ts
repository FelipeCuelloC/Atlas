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
export const visiblePageIds = (frozen: boolean): string[] => frozen
  ? ["monitor", "library", "postmaker", "jobs"]
  : ["monitor", ...legacy, "library", "postmaker", "jobs"];
export const frozenPage = (page: string, frozen: boolean): boolean => frozen && ["company", "lab", "world", "economic-brain"].includes(page);
