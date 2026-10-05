# Fuentes del monitor colombiano

Revisión: 4 de octubre de 2026. Análisis educativo, no asesoría de inversión.
Registro ejecutable: `config/fixed_income_sources.json`. La siguiente tabla separa
documento público, permiso y comprobación técnica. Un portal visible no concede
automáticamente permiso para redistribuir su contenido.

| Familia | Fuente y formato | Permiso / estado técnico |
|---|---|---|
| TES | [Suameca curva cero cupón](https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes/), CSV exportado desde menú del gráfico | Estadística calculada Banrep; origen SEN/MEC registrado. Archivo leído: 17.319 observaciones COP, 02-ene-2003 a 25-sep-2026. Reutilización pública concreta pendiente antes de Hito 3. |
| Política | [Suameca TPM](https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria), CSV; [guía SDMX v3](https://suameca.banrep.gov.co/archivos/webservices/documento_tecnico_ws_consumo_sdmx.pdf), XML | CSV leído: 10.460 días, 13-feb-1998 a 04-oct-2026. Servicios SDMX HIST y LATEST devolvieron HTTP500 inicialmente; HIST HTTP404 en la corrida final. Exportación CSV permitida como alternativa. |
| Inflación | [IPC histórico DANE](https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/indice-de-precios-al-consumidor-ipc/ipc-historico) y [página técnica](https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/indice-de-precios-al-consumidor-ipc/ipc-informacion-tecnica), XLSX enlazados | Ocho anexos enero–agosto2026: 160 variaciones totales únicas para los mismos meses de 2017–2026. Archivo adicional `anex-IPC-Indices-ago2026.xlsx`: 284 índices mensuales empalmados enero2003–agosto2026, base diciembre2018=100. No se sustituyen por subíndices. |
| Subastas | [Informes TES MinHacienda](https://www.minhacienda.gov.co/informes-tes-2026), PDF | Localizados. Permiso aplicable pendiente: descarga/ingesta/exportación bloqueadas en el sistema. No encontrada en esta revisión una alternativa con permiso claro. |
| Eventos Banrep | [Calendario Junta](https://www.banrep.gov.co/es/calendario-junta-directiva), HTML con datos del calendario público | Fechas explícitas; 36 eventos de minutas/decisión en el archivo leído. Horas solo cuando figuran en el calendario. No inferir hora de publicación de la decisión desde la hora de reunión. |
| Eventos IPC | [Calendario DANE](https://www.dane.gov.co/index.php/calendario), HTML mensual | Link oficial IPC con fecha explícita 7-oct-2026; [evento](https://www.dane.gov.co/index.php/calendario/icalrepeat.detail/2026/10/07/10227/-/indice-de-precios-al-consumidor-ipc) refiere septiembre2026. El original mensual no contiene hora: se conserva desconocida en la ingesta. No se extrapolan fechas. |
| Eventos subastas | [IRC](https://www.irc.gov.co/), cronogramas PDF | Revisar permiso particular y última revisión. Bloqueado; no extrapolar fechas de un cronograma antiguo. |

## Condiciones revisadas

[Banrep](https://www.banrep.gov.co/es/aviso-legal): estadísticas propias y contenido
público general con atribución y consulta; no redistribuir información externa como
Bloomberg/Refinitiv. Existen límites para usos comerciales/promocionales. No usar
su logotipo ni presentar Atlas como avalado por la entidad.

[DANE](https://www.dane.gov.co/index.php/en/terrminos-y-condiciones-dane): análisis
y transformación con la atribución textual exigida: «Fuente: Departamento Administrativo
Nacional de Estadística: www.dane.gov.co». No se aplica una licencia del geoportal al IPC.

[MinHacienda, sección 3.1](https://www.minhacienda.gov.co/documents/d/portal/politicas-de-privacidad-y-condiciones-de-uso):
restricción de reproducción/almacenamiento sin autorización escrita, con excepción
personal no comercial. Decisión operativa: documentar el vacío; no presumir permiso
para la vitrina pública. No se enviaron solicitudes de permiso en nombre del usuario.

## Operación y vacíos

Para TES/TPM: abrir la página oficial, menú del gráfico → «Descargar datos en CSV»;
conservar CSV íntegro y registrar la URL de la serie en un manifiesto local.
Para DANE: seguir enlaces reales del archivo oficial; no construir una URL para asumir
que existe una publicación futura. El actualizador encuentra anexos del año en curso.

El histórico cargado es la versión consultada ahora. No acredita disponibilidad histórica
de cada cifra. Una revisión de la fuente queda como archivo/lote nuevo, con su fecha de
primera consulta. Los originales y recibos no se guardan en Git.

No hay cierre negociado público de un TES individual verificado para esta integración.
No confundir curva cero cupón, cupón contractual y tasa de corte de una subasta.

Control de valores: TES entre −10 y 100 %, política entre 0 y 100 %, IPC mensual
entre −100 y 1.000 %, anual entre −100 y 10.000 %; índice positivo y ≤1.000.000.
Son rangos de control explícitos; revisarlos si una fuente legítima excede uno.
Antigüedad >7 días TES o >2 días política genera alerta de revisión; no equivale a
un incumplimiento certificado de su calendario de publicación. IPC mantiene esa
fecha de publicación del último archivo pendiente, y muestra el próximo evento confirmado.
Las ausencias de días de semana TES son candidatos, no sesiones
faltantes probadas: no está acreditado el calendario oficial de sesiones.

Estos estados no cierran vacíos de derechos, calidad o frescura por una aprobación
de ingeniería. El Hito 3 necesita comprobar permiso para los usos públicos concretos.
