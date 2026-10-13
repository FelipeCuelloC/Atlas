# Instructivo de refresco semanal de datos TES

Elaborado el 12 de octubre de 2026 a partir del código (`ingest.py`, `parsers.py`, `cli.py`,
`jobs.py`, `forecasts.py`, `publish/monitor.py`) y de consultas de solo lectura al almacén.
Análisis educativo, no asesoría de inversión. Tiempo estimado: 10 a 15 minutos.

## 1. Qué falta hoy

Conteo de días hábiles con el calendario legal del repo, desde la última fecha hasta el
2026-10-12 (festivo; el conteo es el que usa el monitor).

| Serie | Última fecha en el almacén | Días hábiles de atraso | De dónde se descarga | Nombre y formato del archivo | Dónde se deja |
|---|---|---|---|---|---|
| TES COP 1, 5 y 10 años y TES UVR 1, 5 y 10 años (`tes_cop_*`, `tes_uvr_*`) | 2026-09-25 | 10 (el monitor rechaza más de 5) | https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes/ , menú del gráfico, "Descargar datos en CSV" | Un solo CSV con las 6 columnas. Nombre libre; sugerido `tes_banrep_AAAA-MM-DD.csv`. UTF-8 (con o sin BOM), separador `;`, decimal coma, fechas `AAAA/MM/DD`. Primera columna `Periodo(MMM DD, AAAA)`. Celdas UVR vacías son válidas | `C:\Users\felip\Desktop\Atlas\.atlas-runtime\fixed-income\inbox\` |
| Tasa de política (`policy_rate`) | 2026-10-04 | 5 (no bloquea el monitor) | https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria , menú del gráfico, "Descargar datos en CSV" | CSV de dos columnas exactas: `Periodo(MMM DD, AAAA)` y `Tasa de política monetaria`. Mismo formato (`;`, coma, `AAAA/MM/DD`). Sin filas con valor vacío. Nombre sugerido `policy_banrep_AAAA-MM-DD.csv` | Misma bandeja `inbox\` |
| IPC (`ipc_monthly`, `ipc_annual`, `ipc_index`) | 2026-09-30 (publicado el 7-oct) | 7 en términos de calendario, pero es mensual y no hay nada nuevo hasta la próxima publicación DANE | Automático: `tes-update` busca los anexos del año en https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/indice-de-precios-al-consumidor-ipc/ipc-historico . Manual solo si falla: descargar el XLSX enlazado ahí | `anex-IPC-<mes>2026.xlsx` o `anex-IPC-Indices-<mes>2026.xlsx` (XLSX, hoja `1` o `IndicesIPC`) | `inbox\` (solo si el automático falla) |
| UVR | No es una serie propia: el almacén solo tiene las tasas cero cupón TES en UVR (`tes_uvr_*`), que llegan en el mismo CSV de TES | 10 | Ver fila de TES | Ver fila de TES | Ver fila de TES |

Notas:
- Solo la curva TES bloquea el monitor. La política y el IPC no entran en la regla de
  `stale_business_days` (`config/tes_conventions.json`, valor 5); la política sí se muestra
  como alerta si tiene más de 2 días.
- La tasa de política tiene `auto: false` en `config/fixed_income_sources.json` (el servicio
  SDMX devuelve 404). Por eso solo entra por CSV manual.
- No hay descarga automática de TES: `tes-update` nunca baja la curva. Sin el CSV no hay refresco.

## 2. Pasos

Todos los comandos se corren en PowerShell desde `C:\Users\felip\Desktop\Atlas`.

1. Descargar a mano, en el navegador, los dos CSV (TES y TPM) desde las URL de la tabla.
   Si la página muestra un control anti-bot o un error de certificado, resolverlo en el
   navegador; Atlas no lo evade. No abrir ni guardar los CSV desde Excel (cambia el separador y
   la codificación). Descargar el histórico completo, no un rango recortado.
2. Copiar los archivos a la bandeja sin editarlos:
   ```powershell
   Copy-Item "$env:USERPROFILE\Downloads\<archivo_tes>.csv" "C:\Users\felip\Desktop\Atlas\.atlas-runtime\fixed-income\inbox\tes_banrep_2026-10-12.csv"
   Copy-Item "$env:USERPROFILE\Downloads\<archivo_tpm>.csv" "C:\Users\felip\Desktop\Atlas\.atlas-runtime\fixed-income\inbox\policy_banrep_2026-10-12.csv"
   ```
   Ajustar `<archivo_...>` y la fecha. Los nombres que empiezan con `.` o contienen `secrets` se ignoran.
3. Correr el ciclo semanal. Dos opciones equivalentes:
   - Desde la interfaz: `.\.venv\Scripts\python.exe -m atlas_finance serve`, abrir el frontend y
     lanzar el trabajo "Ciclo semanal TES" (`tes-weekly`, unos 4 minutos).
   - Desde la consola, los mismos seis pasos que ejecuta `tes-weekly`, en este orden. Cada uno
     imprime un JSON y devuelve código 0 si salió bien, 2 si falló. Si uno falla, no seguir.
   ```powershell
   cd C:\Users\felip\Desktop\Atlas
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-update
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-analytics
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-catalog-build
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-forecast-resolve
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-monitor
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-export
   ```
   Si el argumento `--runtime` ya es el predeterminado en tu máquina, igual es seguro pasarlo.
   No usar `--allow-stale` ni `--public`.
4. Verificar (siguiente sección) y, el mismo día, emitir los pronósticos (sección 4).

## 3. Cómo comprobar que funcionó

- Salida de `tes-update`: `"status": "ok"` (o `"partial"` si solo falló una fuente externa
  como DANE o el calendario). En `inbox.imported` deben aparecer dos entradas del archivo TES
  (`tes` con formatos `tes_csv` y `tes_uvr_csv`) y una de `policy` (`policy_csv`), con
  `"inserted": true`. `"already_imported": true` significa que ese archivo exacto ya estaba.
- Los archivos salen de `inbox\` y quedan en `inbox\processed\<sha256>_<nombre>`. Si siguen en
  `inbox\`, no se importaron.
- Salida de `tes-analytics`: el `as_of` debe ser la fecha más reciente del CSV (la
  fecha de la última sesión TES, no la de hoy). Se sella en
  `.atlas-runtime\fixed-income\analytics\<as_of>\<build_id>` y `analytics\latest.json` apunta ahí.
- `tes-monitor` debe terminar con `"status": "ok"`. Si los datos aún tienen más de 5 días
  hábiles de atraso, falla con "Datos TES atrasados N dias habiles (limite 5)".
- Consulta de solo lectura opcional para ver las últimas fechas:
  ```powershell
  .\.venv\Scripts\python.exe -c "import duckdb; c=duckdb.connect(r'.atlas-runtime\fixed-income\fixed_income.duckdb', read_only=True); print(c.execute('select series, max(observed_on) from observations group by 1 order by 1').fetchall())"
  ```
  Cerrar antes la interfaz o cualquier job, porque DuckDB no deja abrir en paralelo si hay un escritor.
- Opcional: `... tes-verify` revisa catálogo y almacén completos.

## 4. Sellar el corte y emitir sin fuga temporal

El `data_cutoff` de un pronóstico es el `as_of` de la analítica sellada
(`forecasts.py`, `add_forecast`). Si se emite días después del sellado, el autor ya vio cierres
posteriores al corte. Por eso:

1. Correr los pasos 3 y 4 de la sección 2 (`tes-analytics` y `tes-monitor` como mínimo) el mismo
   día en que se van a emitir los pronósticos.
2. No mirar datos nuevos entre el sellado y la emisión. Los niveles `L10`, `S` y `B1` de
   `docs/reviews/monitor1_preguntas_candidatas.md` son los del 25-sep y cambian al refrescar:
   poner en el texto de la pregunta el número recién sellado, no la letra.
3. Emitir cada pronóstico (solo lo hace un humano; el agente no asigna probabilidades):
   ```powershell
   .\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-forecast-add `
     --question "<texto con el número sellado>" `
     --outcomes "Si,No" `
     --probabilities "0.40,0.60" `
     --resolves-on 2026-11-13 `
     --rule-json '{"series":"policy_rate","op":">=","threshold":12.5,"date_rule":"last_on_or_before"}'
   ```
   El primer resultado ocurre si la condición se cumple; las probabilidades deben sumar 1;
   `resolves-on` debe ser posterior a hoy; la serie debe existir en el almacén o en la analítica.
   El ejemplo es solo la forma del comando (valores de la candidata C1), no una recomendación.
4. Para resolver, el ledger se cierra con `tes-forecast-resolve`, que el ciclo semanal ya corre.
   Solo resuelve con datos posteriores al corte, así que el CSV de TPM debe contener la fecha
   de resolución.

## 5. Errores probables

| Mensaje o síntoma | Causa | Qué hacer |
|---|---|---|
| `formato no reconocido; archivo sin tocar` (en `skipped`) | La primera columna no es exactamente `Periodo(MMM DD, AAAA)`, el archivo no es UTF-8, o se guardó desde Excel | Volver a descargar el CSV original y copiarlo sin abrirlo |
| `Exportación TES: falta columna COP N años` | Se descargó otra serie o se quitaron columnas | Descargar la serie 640001 con las seis columnas |
| `Exportación TES: fila N incompleta` | El archivo se recortó o cambió de separador | Volver a descargarlo |
| `TPM: exportación CSV de otra serie o cabecera modificada` / `TPM: fila incompleta` | CSV de otra serie, o filas con valor vacío | Volver a descargar la serie 59 |
| `Original local supera 16 MiB` | Archivo anómalo | Revisar que sea el CSV y no un ZIP o una página HTML |
| `Sin observaciones: verificar formato y periodo de la fuente` | CSV sin datos válidos | Revisar el archivo descargado |
| `"already_imported": true` y el atraso no baja | Se copió un archivo idéntico al ya importado (la exportación aún no contiene fechas nuevas) | Esperar a que Banrep publique y descargar de nuevo |
| `tes-monitor` falla con "Datos TES atrasados N dias habiles" | La curva sigue vieja: no se importó el CSV o Banrep aún no publica | Confirmar `max(observed_on)` de `tes_cop_*`; no usar `--allow-stale` para emitir pronósticos |
| `status: partial` en `tes-update` con errores de `ipc` o `banrep_calendar` | Fuentes externas caídas (se toleran) | Ignorar si el CSV de TES entró; el IPC se puede dejar para la siguiente publicación DANE |
| `status: error` y `store_empty` | El almacén no se pudo leer | No seguir; revisar que no haya otro proceso con la base abierta |
| `Sin analisis TES sellado: no se puede fijar data_cutoff` (al emitir) | No se corrió `tes-analytics` | Correr el paso 3 y emitir ese mismo día |
| Anti-bot en banrep.gov.co o error de certificado en suameca | Controles del sitio | Resolver en el navegador del dueño; Atlas no los evade ni descarga por su cuenta |

## 6. Límites de este instructivo

- No se pudo probar el flujo de extremo a extremo: solo se leyó el código y se consultó el almacén
  en modo lectura. Nada se escribió en `.atlas-runtime`.
- La ruta exacta del menú de descarga en Suameca viene de `docs/SOURCES_FIXED_INCOME.md`
  ("menú del gráfico, Descargar datos en CSV"); la interfaz del sitio pudo haber cambiado.
- El código asume codificación UTF-8 y no hay lectura alternativa (por ejemplo Latin-1).
- El `as_of` de la analítica puede ser anterior al último día hábil si Banrep aún no publica ese día.
- Que el atraso baje a 5 días hábiles o menos depende de la fecha del último dato publicado por Banrep.
