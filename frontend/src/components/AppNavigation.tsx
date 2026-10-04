import { useState } from "react";
import { PAGES } from "../navigation";
import type { PageId } from "../navigation";

export function AppNavigation({ activePage, onOpen }: {activePage: PageId; onOpen: (page: PageId) => void}) {
  const [expanded, setExpanded] = useState(false);
  return <aside className={`app-navigation ${expanded ? "expanded" : ""}`}>
    <div className="nav-brand"><span className="logo">ATLAS</span><span className="dim">Inteligencia para inversiones</span></div>
    <button className="nav-toggle" aria-expanded={expanded} aria-controls="atlas-navigation" onClick={() => setExpanded((value) => !value)}>Menú · {PAGES.find((page) => page.id === activePage)?.label}</button>
    <nav id="atlas-navigation" aria-label="Navegación principal">{["Inicio","Investigación","Conocimiento","Operación"].map((group) => <section key={group}>
      <h2>{group}</h2>{PAGES.filter((page) => page.group === group).map((page) => <button key={page.id} aria-current={page.id === activePage ? "page" : undefined} className={page.id === activePage ? "active" : ""}
        onClick={() => { onOpen(page.id); setExpanded(false); }}><span>{page.label}</span><kbd>{page.shortcut}</kbd></button>)}
    </section>)}</nav>
    <p className="nav-boundary">Investigación y simulación<br/>Ejecución real deshabilitada</p>
  </aside>;
}
