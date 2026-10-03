import { useCallback, useEffect, useRef, useState } from "react";
import { atlasApi } from "./api";
import { ago, day, duration } from "./format";
import { useApi } from "./hooks";
import { CompanyScreen } from "./screens/Company";
import { JobsScreen } from "./screens/Jobs";
import { LabScreen, labStateText } from "./screens/Lab";
import { MonitorScreen } from "./screens/Monitor";
import { Phase4Screen } from "./screens/Phase4";
import { QuantScreen } from "./screens/Quant";
import { WorldScreen } from "./screens/World";
import type { ActivityResponse } from "./types";

type PageId = "monitor" | "company" | "quant" | "lab" | "phase4" | "world" | "jobs";
const PAGES: { id: PageId; label: string; aliases: string[] }[] = [
  { id: "monitor", label: "Monitor", aliases: ["mon", "monitor", "inicio"] },
  { id: "company", label: "Empresa", aliases: ["emp", "empresa", "eq"] },
  { id: "quant", label: "Quant", aliases: ["qnt", "quant"] },
  { id: "lab", label: "Laboratorio", aliases: ["lab", "laboratorio"] },
  { id: "phase4", label: "Fase 4", aliases: ["f4", "fase4", "fase", "paper"] },
  { id: "world", label: "Mundo", aliases: ["mundo", "wld", "world"] },
  { id: "jobs", label: "Trabajos", aliases: ["job", "jobs", "trabajos", "trab"] },
];
const JOB_ALIASES: Record<string, string> = {
  datos: "prices", precios: "prices", prices: "prices",
  quant: "ops", ops: "ops",
  fase4: "phase4", f4: "phase4", phase4: "phase4",
  ciclo: "cycle", todo: "cycle", cycle: "cycle",
  mundo: "world", world: "world",
};

function readHash(): { page: PageId; ticker: string | null } {
  const [page, ticker] = window.location.hash.replace(/^#\/?/, "").split("/");
  const known = PAGES.find((item) => item.id === page);
  return { page: known ? known.id : "monitor", ticker: ticker ? ticker.toUpperCase() : null };
}

/** The one place that answers "is Atlas doing something right now?". */
function ActivityBadge({ activity, error, onOpen }: { activity: ActivityResponse | null; error: string | null; onOpen: (page: PageId) => void }) {
  const onClick = () => onOpen("jobs");
  if (!activity) return <button className="activity down" onClick={onClick}>● SIN CONEXIÓN{error ? ` · ${error}` : ""}</button>;
  const lab = labStateText(activity.lab);
  if (activity.running) {
    const run = activity.running;
    const step = run.steps[run.step_index];
    return (
      <button className="activity running" onClick={onClick} title="Ver la salida en vivo">
        <i className="pulse" /> TRABAJANDO · {run.label} · paso {run.step_index + 1}/{run.steps.length} {step ? `(${step.label})` : ""} · {duration(run.elapsed_seconds)}
      </button>
    );
  }
  if (activity.state === "external") {
    return <button className="activity running" onClick={onClick}><i className="pulse" /> TRABAJANDO · tarea programada {activity.external_running.join(", ")}</button>;
  }
  if (lab.working) {
    return (
      <button className="activity researching" onClick={() => onOpen("lab")} title="Ver el laboratorio">
        <i className="pulse" /> INVESTIGANDO · {activity.lab.current?.name} · faltan {activity.lab.pending} de {activity.lab.space}
      </button>
    );
  }
  const last = activity.last_finished;
  const next = activity.scheduled.map((task) => task.next_run).filter((value): value is string => !!value).sort()[0];
  return (
    <button className="activity idle" onClick={onClick} title="Ver trabajos">
      ○ QUIETO · {lab.text}
      {last ? <> · último trabajo: {last.label} <span className={last.status === "succeeded" ? "up" : "down"}>{last.status === "succeeded" ? "bien" : "falló"}</span> {ago(last.finished_at)}</> : null}
      {next ? <> · próxima tarea {ago(next)}</> : null}
    </button>
  );
}

export function App() {
  const [route, setRoute] = useState(readHash);
  const [ticker, setTicker] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [message, setMessage] = useState<{ text: string; bad: boolean } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [fastPoll, setFastPoll] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const activityState = useApi(atlasApi.activity, "activity", fastPoll ? 1500 : 5000);
  const activity = activityState.data;
  const monitor = useApi(atlasApi.monitor, reloadKey, 60000);
  const rows = monitor.data?.rows ?? [];
  const working = activity ? activity.state !== "idle" : false;

  // When a job ends, every screen reloads its data once.
  const wasWorking = useRef(false);
  useEffect(() => {
    setFastPoll(working);
    if (wasWorking.current && !working) setReloadKey((key) => key + 1);
    wasWorking.current = working;
  }, [working]);

  const go = useCallback((page: PageId, nextTicker?: string) => {
    window.location.hash = nextTicker ? `/${page}/${nextTicker}` : `/${page}`;
  }, []);
  useEffect(() => {
    const onHash = () => setRoute(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => { if (route.ticker) setTicker(route.ticker); }, [route.ticker]);
  const activeTicker = ticker ?? rows[0]?.symbol ?? "AAPL";

  const runJob = useCallback(async (jobId: string) => {
    try {
      const { run } = await atlasApi.runJob(jobId);
      setMessage({ text: `Lanzado: ${run.label}. Salida en vivo en Trabajos.`, bad: false });
      setFastPoll(true);
      go("jobs");
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "No se pudo lanzar el trabajo.", bad: true });
    }
  }, [go]);

  const execute = (raw: string) => {
    const text = raw.trim().toLowerCase();
    if (!text) return;
    setCommand("");
    if (text === "?" || text === "ayuda" || text === "help") {
      setMessage({ text: "Ticker (AAPL) abre la empresa · mon, emp, qnt, lab, f4, mundo, job cambian de pantalla · run datos | quant | fase4 | ciclo | mundo lanza un trabajo · teclas 1-7 y /", bad: false });
      return;
    }
    const symbol = rows.find((row) => row.symbol.toLowerCase() === text);
    if (symbol) return go("company", symbol.symbol);
    const page = PAGES.find((item, index) => item.aliases.includes(text) || text === String(index + 1));
    if (page) return go(page.id);
    const launch = /^(run|correr)\s+(\S+)$/.exec(text);
    if (launch) {
      const jobId = JOB_ALIASES[launch[2]];
      if (jobId) return void runJob(jobId);
    }
    setMessage({ text: `No entiendo «${raw.trim()}». Escribe ? para ver los comandos.`, bad: true });
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement || event.target instanceof HTMLTextAreaElement;
      if (event.key === "Escape") { input.current?.blur(); setMessage(null); return; }
      if (typing || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === "/") { event.preventDefault(); input.current?.focus(); return; }
      const index = Number(event.key) - 1;
      if (Number.isInteger(index) && PAGES[index]) go(PAGES[index].id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  const canRun = !!activity?.jobs_enabled && !working;
  const latestPrice = rows.map((row) => row.last_date).filter((value): value is string => !!value).sort().pop();
  const stale = rows.some((row) => (row.sessions_behind ?? 0) > 0);

  return (
    <div className="shell">
      <header className="bar">
        <span className="logo">ATLAS</span>
        <form onSubmit={(event) => { event.preventDefault(); execute(command); }}>
          <input ref={input} value={command} onChange={(event) => setCommand(event.target.value)} spellCheck={false}
            placeholder="Ticker o comando ( / para escribir, ? ayuda )" aria-label="Línea de comandos" />
        </form>
        <ActivityBadge activity={activity} error={activityState.error} onOpen={(page) => go(page)} />
        <span className={`px ${stale ? "down" : "up"}`} title="Fecha del precio más reciente guardado">
          precios {day(latestPrice)}{stale ? " · atrasados" : ""}
        </span>
      </header>
      <nav className="tabs">
        {PAGES.map((item, index) => (
          <button key={item.id} className={route.page === item.id ? "active" : ""} onClick={() => go(item.id)}>
            <kbd>{index + 1}</kbd> {item.label}
          </button>
        ))}
        {message ? <span className={`message ${message.bad ? "down" : ""}`} onClick={() => setMessage(null)}>{message.text}</span> : null}
      </nav>
      <main>
        {route.page === "monitor" ? <MonitorScreen monitor={monitor} activity={activity} onOpen={(symbol) => go("company", symbol)} onRun={runJob} /> : null}
        {route.page === "company" ? <CompanyScreen ticker={activeTicker} rows={rows} onSelect={(symbol) => go("company", symbol)} /> : null}
        {route.page === "quant" ? <QuantScreen reloadKey={reloadKey} /> : null}
        {route.page === "lab" ? <LabScreen lab={activity?.lab ?? null} reloadKey={reloadKey} /> : null}
        {route.page === "phase4" ?<Phase4Screen reloadKey={reloadKey} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "world" ? <WorldScreen reloadKey={reloadKey} canRun={canRun} onRun={runJob} /> : null}
        {route.page === "jobs" ? <JobsScreen activity={activity} onRun={runJob} reloadKey={reloadKey} /> : null}
      </main>
      <footer>Solo investigación: sin bróker, sin órdenes, sin recomendaciones · Atlas v0.25</footer>
    </div>
  );
}
