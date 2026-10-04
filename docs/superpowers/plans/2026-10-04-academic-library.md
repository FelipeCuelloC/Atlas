# Base académica, Biblioteca y layout — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrar una base académica transversal y una biblioteca PDF local en Atlas, con navegación y jerarquía visual claras.

**Architecture:** Mantener el monolito modular. Separar catálogo académico, almacenamiento de documentos y presentación; los métodos enlazan afirmaciones y versiones concretas. Reorganizar el contenedor de la app conservando las rutas y atajos actuales.

**Tech Stack:** Python 3.12, biblioteca estándar para registro/importación, React 19, TypeScript y Vite. Visor candidato: `pdfjs-dist` 6.4.299, empaquetado localmente; comprobar distribución npm, licencia Apache-2.0, avisos de seguridad, Node y compatibilidad WebView2 antes de instalar. No copiar repos externos a `src/`.

**Spec:** `ATLAS_BASE_ACADEMICA_Y_BIBLIOTECA.md`, junto a este documento. Diseño académico aprobado por el usuario; la reorganización del layout fue solicitada adicionalmente.

**Estado:** plan para revisión, sin implementación. Numeración provisional v0.27; comprobar el estado del repositorio antes de empezar.

## Global Constraints

- Investigación local: `recommendation: null`, `investment_ready: false`, `live_trading: false`.
- Estado máximo: `review_ready_execution_disabled`; sin bróker, custodia, órdenes ni inscripción de identidades.
- No modificar pronósticos sellados, compuertas, bases existentes ni ledgers financieros.
- PDFs y datos privados fuera de Git; importaciones idempotentes y versiones sin sobrescritura.
- Núcleo sin dependencia de la interfaz ni de un proveedor de IA; pruebas centrales deterministas y sin red.
- Permisos de acceso, versión editorial y validación del método son estados separados; un dato desconocido permanece desconocido.
- Interfaz en español; PDF original y anotaciones de Atlas claramente diferenciados.

## Organización visual propuesta

Contenedor de escritorio con barra lateral de 208 px y área de contenido flexible. La barra superior conserva búsqueda/comandos, actividad y frescura del mercado, con espacios propios para evitar truncar toda la actividad cuando se estrecha la ventana. Cada pantalla presenta título, propósito breve y acciones principales antes de sus paneles.

Navegación:

| Grupo | Pantallas | Atajos |
|---|---|---|
| Inicio | Monitor | 1 |
| Investigación | Empresa, Quant, Laboratorio, Mundo, Economic Brain | 2, 3, 4, 6, 9 |
| Conocimiento | Biblioteca | 8 |
| Operación | Fase 4, Trabajos | 5, 7 |

Los atajos son valores explícitos y no dependen de la posición visual. Se conservan `#/monitor`, `#/company/AAPL`, `#/quant`, `#/lab`, `#/phase4`, `#/world`, `#/jobs`; se añaden `#/library` y `#/economic-brain`. La barra de comandos admite `biblioteca`, `papers`, `brain` y `economia`. Economic Brain deja de ocupar un panel dentro de Quant; Quant ofrece un enlace a su pantalla propia.

En anchos menores de 900 px la barra lateral se convierte en navegación desplegable; a 640 px las cabeceras se apilan. No debe haber desplazamiento horizontal de toda la página; las tablas mantienen desplazamiento dentro de sus paneles. Mantener el tema oscuro actual, aumentar separaciones a 12–16 px y controles principales a 36 px como mínimo. Foco visible, navegación por teclado y avisos con texto, además de color. Encabezados y enlaces de retorno mantienen el contexto al entrar a una referencia.

Biblioteca: catálogo filtrable y ficha/lector en dos columnas desde 1100 px; debajo, una columna con botones claros para alternar entre catálogo y documento. La selección de paper, versión y página se conserva en la ruta: `#/library/{paper_id}/{sha256}/{page}`. La cifra de página corresponde al archivo; la numeración impresa es un campo opcional separado.

## Review Focus

1. Dos importaciones simultáneas del mismo archivo deben producir un documento y un recibo, sin índices parciales — tarea 2.
2. Mismo DOI con PDF diferente debe conservar ambas versiones y los vínculos anteriores — tareas 1 y 2.
3. Ruta manipulada, enlace local que escape de la raíz, origen no autorizado o petición demasiado grande deben fallar antes de escritura — tarea 3.
4. Archivo truncado, cifrado o con fuentes complejas debe producir lectura correcta o error accionable, sin pantalla en blanco — tarea 4.
5. Cambio rápido de paper/página y navegación con teclado en ventana estrecha deben cancelar renders anteriores y mantener rutas y atajos — tareas 4 y 5.

## Tarea 1 — Catálogo académico y fichas de métodos

**Files:** crear `config/academic_catalog.json`, `config/academic_methods.json`, `src/atlas_finance/academic.py`, `tests/test_academic.py`; documentar la política en `docs/ACADEMIC_POLICY.md`.

**Interfaces:** `load_catalog(path: Path) -> dict[str, object]`; `load_methods(path: Path, catalog: dict[str, object]) -> dict[str, object]`; `methods_for_module(methods: dict[str, object], module: str) -> list[dict[str, object]]`. Errores `AcademicError` con identificador y campo inválido.

- [ ] Escribir pruebas: `test_unknown_editorial_status_is_preserved` mantiene `unknown`; `test_working_paper_is_not_peer_reviewed` conserva el tipo; `test_method_link_requires_existing_paper_and_claim` rechaza vínculos inexistentes; `test_retracted_paper_cannot_be_active_support` rechaza fundamento vigente retractado; `test_coverage_lists_unmapped_methods` muestra vacíos.
- [ ] Ejecutar `python -m pytest tests/test_academic.py`; confirmar fallos por contrato aún inexistente.
- [ ] Implementar catálogo versión 1: `paper_id`, título, autores, año, identificador, versiones, fuentes primarias, estado editorial y fecha/fuente de consulta, perfil de evaluación, derechos y disponibilidad del PDF. Campos pendientes explícitos, sin puntuación agregada ni citas inventadas.
- [ ] Implementar fichas: `method_id`, módulo, nombre, afirmación, supuestos, límites, enlaces `supports/limits/contradicts`, estado de implementación y evidencias. Cubrir las áreas existentes; distinguir vínculo conceptual, fórmula implementada y réplica real.
- [ ] Verificar las referencias iniciales contra fuentes primarias y registrar fuente/fecha de esa verificación. Consultar correcciones sin tratar cobertura desconocida como aprobación.
- [ ] Ejecutar pruebas y Ruff de estos archivos; commit `feat: registrar fundamentos académicos y límites de los métodos`.

## Tarea 2 — Almacén PDF e importación idempotente

**Files:** crear `src/atlas_finance/academic_library.py`, `tests/test_academic_library.py`; modificar `src/atlas_finance/cli.py` y `.gitignore` únicamente si la raíz nueva no está ya excluida.

**Interfaces:** `LibraryStore(runtime_root: Path)`; `import_pdf(paper_id: str, content: bytes, *, source: str, rights_basis: str) -> dict[str, object]`; `list_versions(paper_id: str) -> list[dict[str, object]]`; `resolve_pdf(paper_id: str, sha256: str) -> Path`. Errores `LibraryError`; límite exacto `MAX_PDF_BYTES = 32 * 1024 * 1024`.

- [ ] Escribir pruebas: `test_repeat_import_is_noop` compara bytes, versiones y recibos; `test_same_paper_different_hash_preserves_versions` conserva dos hashes; `test_concurrent_import_has_one_receipt` usa dos importaciones coordinadas; `test_unknown_paper_rejected_before_write`; `test_failed_write_does_not_publish_receipt`; `test_invalid_header_and_oversize_rejected`.
- [ ] Ejecutar las pruebas y comprobar que fallan antes de implementar.
- [ ] Guardar bajo `<runtime>/library/objects/<sha256>.pdf` y `<runtime>/library/receipts/<paper_id>/<sha256>.json`. Escritura exclusiva, lock de importación con error de ocupado y publicación atómica del recibo; GET nunca crea directorios ni archivos. Si queda un objeto sin recibo tras un fallo, una repetición puede completar el recibo sin sobrescribir el objeto.
- [ ] El recibo conserva hash, tamaño, papel, origen, fecha y base declarada de acceso privado. No guardar rutas personales originales ni registrar una revisión humana automáticamente.
- [ ] Añadir CLI `library-import --paper-id ID --file PATH --source SOURCE --rights-basis BASIS` y `library-status`. Leer solo el archivo elegido; los errores devuelven salida no cero. La importación no certifica que el PDF sea legible; ese estado lo comprueba el visor.
- [ ] Ejecutar pruebas y Ruff; commit `feat: conservar PDFs locales con versiones e importación idempotente`.

## Tarea 3 — API local de Biblioteca

**Files:** crear `src/atlas_finance/academic_api.py`, `tests/test_academic_api.py`; modificar `local_api.py`, `frontend_data.py`, `cli.py` y `desktop.py` donde se configura el servidor.

**Interfaces:** lecturas `GET /api/library`, `/api/library/papers/{paper_id}`, `/api/library/methods?module=...`, `/api/library/papers/{paper_id}/pdf/{sha256}`; importación `POST /api/library/papers/{paper_id}/pdf`, cuerpo binario `application/pdf`. `build_server(..., library_actions: bool = False)` y opción explícita `serve --library-actions`; el escritorio habilita esa acción local. El catálogo de cinco trabajos existente no cambia.

- [ ] Escribir pruebas HTTP con servidor local: `test_get_does_not_write`, `test_import_requires_enabled_action_and_trusted_origin`, `test_import_requires_action_header`, `test_oversize_returns_413_before_read`, `test_short_body_returns_actionable_error`, `test_pdf_path_traversal_denied`, `test_pdf_symlink_escape_denied`, `test_tampered_pdf_not_served`.
- [ ] Ejecutar pruebas; comprobar fallos por rutas inexistentes.
- [ ] Usar origen confiable y `X-Atlas-Action: import` para esa única ruta de escritura. Exigir Content-Length válido y limitado; rechazar transferencias sin longitud, papel desconocido y metadatos de importación inválidos. Los encabezados de origen/base de acceso están limitados a 2048 caracteres y no admiten saltos de línea.
- [ ] Servir PDF por ID y hash registrados, verificar confinamiento y hash de bytes antes de respuesta. Enviar `application/pdf`, `nosniff`, disposición con nombre generado y política restrictiva propia. No exponer listado de carpetas ni rutas arbitrarias.
- [ ] Mantener acciones deshabilitadas en servidores de solo lectura. Adaptar CORS sin admitir orígenes remotos nuevos. Las consultas retornan `library_actions_enabled` para que la interfaz explique una importación deshabilitada.
- [ ] Ejecutar pruebas nuevas y `tests/test_local_api.py`; Ruff; commit `feat: exponer biblioteca por API local con importación controlada`.

## Tarea 4 — Biblioteca y visor dentro de Atlas

**Files:** crear `frontend/src/screens/Library.tsx`, `frontend/src/components/PdfReader.tsx`, `frontend/src/components/MethodReferences.tsx`; modificar `api.ts`, `types.ts`, `styles.css`, `package.json` y `pnpm-lock.yaml`.

**Interfaces:** `LibraryScreen({paperId?, versionHash?, page?, onNavigate})`; `PdfReader({url, initialPage, onPageChange})`; `MethodReferences({module})`. Tipos `AcademicPaper`, `AcademicMethod`, `LibraryVersion` y `LibraryResponse` coinciden con los contratos de tareas 1–3.

- [ ] Evaluar la distribución oficial de PDF.js y sus avisos antes de adopción. Usar la versión fijada y el worker de la misma distribución. Referencias: [release candidata](https://github.com/mozilla/pdf.js/releases/tag/v6.4.299), [avisos](https://github.com/mozilla/pdf.js/security/advisories), [distribución npm oficial](https://github.com/mozilla/pdf.js/wiki/setup-pdf.js-in-a-website). Registrar licencia, fecha de consulta, requisitos y resultado de auditoría en `docs/DEPENDENCIES.md`.
- [ ] Empaquetar módulo, worker, mapas de caracteres, fuentes y recursos necesarios dentro del build, sin CDN. Ampliar solo tipos estáticos/CSP necesarios: `.mjs`, recursos tipados y `worker-src 'self'`; mantener `object-src 'none'` y conexiones locales.
- [ ] Implementar catálogo con búsqueda título/autor/año y filtros por módulo, tipo editorial y PDF. Mostrar fichas, criterios, limitaciones y estados pendientes. Formulario de importación con selección de papel catalogado, archivo y base de acceso privado; error visible si el servidor es de solo lectura.
- [ ] Implementar lector con canvas y capa de texto, página anterior/siguiente, número de página, zoom y acceso a la fuente. `isEvalSupported: false`; no activar JavaScript de documentos, formularios, adjuntos ni anotaciones ejecutables. Render cancelable, liberar documentos/worker al navegar; no mostrar contraseña ni contenido cifrado como texto vacío.
- [ ] Comprobar por interacción real: PDF normal, cambio rápido de documento/página, última página fuera de rango, archivo truncado, archivo cifrado y texto/fuentes de un paper real. Documentar errores visibles y ausencia de solicitudes externas al leer documentos ya importados.
- [ ] Ejecutar TypeScript, build y auditoría de dependencias; corregir problemas materiales antes de commit `feat: leer papers y fundamentos dentro de Atlas`.

## Tarea 5 — Navegación y jerarquía visual

**Files:** crear `frontend/src/navigation.ts`, `frontend/src/components/AppNavigation.tsx`; modificar `App.tsx`, `styles.css`, `screens/Quant.tsx`, `screens/EconomicBrain.tsx`.

**Interfaces:** `PageId` añade `library` y `economic-brain`; `PAGES` registra `shortcut` explícito y `group`; `readRoute(hash: string)` retorna página y selección de empresa/paper/versión/página. Exportar `EconomicBrainScreen({reloadKey})` usando la lógica actual.

- [ ] Introducir la navegación agrupada y las rutas descritas, conservando los atajos 1–7. Añadir 8 Biblioteca y 9 Economic Brain. No capturar números cuando el usuario escribe en un control.
- [ ] Separar logo, búsqueda, actividad y frescura; permitir que el texto de actividad se ajuste o muestre su detalle completo. Mensajes con botón accesible para cerrar, fuera de la fila de navegación.
- [ ] Añadir títulos y descripciones breves a las nueve pantallas. Separar Economic Brain de Quant; conservar sus datos, horizontes y abstenciones.
- [ ] Ajustar espacios, tamaño de controles, grids y navegación adaptable conforme a los anchos definidos. No cambiar fórmulas, trabajos ni decisiones de los módulos como parte del layout.
- [ ] Verificar navegación, ticker persistido y comandos; probar todas las pantallas a 1440×900, 1024×768 y 640×900, teclado, foco, texto largo y actividad en ejecución. Comprobar que el scroll horizontal se limite a tablas.
- [ ] Ejecutar TypeScript y build; commit `feat: organizar navegación y layout de Atlas por áreas`.

## Tarea 6 — Fundamentos accesibles desde todos los módulos

**Files:** modificar las pantallas `Monitor`, `Company`, `Quant`, `Lab`, `World`, `EconomicBrain`, `Phase4`, `Jobs`; usar `MethodReferences` y catálogo de tareas 1–4.

- [ ] Añadir acceso contextual «Métodos y fundamentos» sin repetir toda la bibliografía en cada pantalla. Mostrar referentes, vacíos y estado de validación real, diferenciando política operativa y fundamentos económicos.
- [ ] Enlazar ficha → paper → versión → página exacta cuando haya una cita comprobada. Si la página aún no se revisó, mostrar «ubicación pendiente»; no fabricar un número.
- [ ] Comprobar recorrido desde cada pantalla hasta Biblioteca y retorno al contexto original. Confirmar que una referencia crítica se muestra como límite o contradicción y que no implica recomendación.
- [ ] Ejecutar TypeScript/build y pruebas de contratos; commit `feat: conectar los métodos de Atlas con su evidencia académica`.

## Tarea 7 — Carga real, documentación e integridad

**Files:** README, ROADMAP, `docs/STAGE_27.md`, `docs/TODAY.md`, ADR nuevo con número libre, `pyproject.toml` y versiones mostradas en la app. Guardar informe y evidencias de usuario en la carpeta `outputs` de este chat; PDFs solo en runtime local.

- [ ] Comprobar estado y puntas de Git antes de integrar. Trabajar en checkout aislado siguiendo la habilidad de worktrees y registrar la base; no pisar cambios de otra sesión.
- [ ] Registrar hashes previos de ledgers financieros y DuckDB, sin leer `secrets/`.
- [ ] Obtener una selección real de PDFs desde fuentes editoriales/institucionales/de autor con base de acceso comprobada. Si hay restricciones, conservar metadatos y motivo; no usar mirrors dudosos ni evitar paywalls. Descargar a archivos nuevos y después importar mediante el contrato de tarea 2.
- [ ] Repetir la importación de un paper; verificar mismos bytes, versión y recibo. Verificar lectura offline en la app. Ninguna descarga automática de una URL suministrada libremente por el navegador.
- [ ] Documentar alcance exacto, papers con y sin PDF, métodos pendientes, fuentes, permisos y visor adoptado. No declarar réplicas ni revisiones humanas que no ocurrieron.
- [ ] Comprobar hashes financieros posteriores y archivos excluidos de Git; commit `docs: registrar biblioteca académica y nueva organización de Atlas`.

## Tarea 8 — Verificación e integración

- [ ] Ejecutar la suite completa con el Python de `.venv`, `python -m ruff check src tests` y comprobación de formato de archivos modificados. Resultado exigido: cero fallos; informar número real de pruebas.
- [ ] Ejecutar `pnpm typecheck` y `pnpm build`; auditar dependencias y comprobar que el worker y recursos PDF se entreguen desde la app local.
- [ ] Verificar en navegador y escritorio: las nueve pantallas, búsqueda/importación/PDF, versiones, cita por página, teclado y tamaños definidos; consola sin errores. Comprobar la app con Python firmado y WebView2, respetando Smart App Control.
- [ ] Revisión final de diff frente a la base, límites de escritura, licencias y datos fuera de Git. Recomiendo ejecución nativa conmigo y una revisión independiente al cierre, antes de integrar.
- [ ] Integrar solo si el árbol original sigue compatible y limpio de cambios concurrentes; conservar commits pequeños. No hacer push ni publicar PDFs. Entregar informe de cambios, pruebas, integridad y limitaciones materiales.

## Revisión del plan

Las ocho condiciones de terminado del diseño tienen tareas: política y catálogo (1), versiones/importación (2), API (3), lectura y búsqueda (4), organización (5), cobertura transversal y citas (6), documentación/corrida real (7), controles finales (8). Los cinco casos del Review Focus tienen verificaciones asignadas. Los contratos no requieren bases o ledgers financieros existentes; las escrituras se limitan al almacén nuevo y están deshabilitadas en modo de solo lectura.

No se incluye aún entrenamiento de probabilidades macro, extracción automática con IA ni sustitución de estrategias. Esas decisiones requieren experimentos y evidencia específicos después de disponer de esta base común.
