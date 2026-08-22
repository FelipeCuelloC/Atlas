# Objetivo verificable · Jornada 1

## Definición de terminado

Al cierre de esta jornada Atlas debe poder, con un único comando y sin internet:

1. Crear un conjunto determinista de precios sintéticos claramente rotulados.
2. Rechazar nulos, duplicados, precios imposibles y velas incoherentes.
3. Calcular momentum y retrasar la señal para impedir que use información futura.
4. Simular una cartera larga con rotación y costos de transacción.
5. Guardar datos, señales, resultados y metadatos en DuckDB dentro de la carpeta local ignorada.
6. Producir un informe HTML, archivos CSV y un manifiesto con hash del insumo.
7. Superar las pruebas automáticas en Windows con Python 3.12.

## Fuera de alcance hoy

- Predicciones con machine learning.
- Noticias, documentos SEC o datos de mercado en vivo.
- Agentes autónomos de inversión.
- Interfaz estilo Bloomberg completa.
- Docker, nube o infraestructura distribuida.
- Conexión a Interactive Brokers u otro bróker.
- Trading real.

Dejar estas piezas fuera hoy no reduce la ambición: evita que un sistema grande crezca sobre datos,
evaluaciones o controles defectuosos.

## Jornada 2 · Primer analista empresarial

Definición de terminado:

1. Resolver un ticker estadounidense a su CIK oficial.
2. Obtener formularios recientes y hechos XBRL desde las API públicas de SEC.
3. Cumplir identificación y límites de acceso, con máximo tres solicitudes por expediente fresco.
4. Conservar cada respuesta original con hora de observación y SHA-256.
5. Normalizar perfil, formularios y métricas seleccionadas en DuckDB sin perder procedencia.
6. Generar un expediente HTML y archivos CSV con enlaces a formularios.
7. Poder repetir el flujo completamente offline desde la caché verificada.
8. Superar pruebas deterministas sin depender de internet.

Fuera de alcance: valoración, recomendación, consenso, precios, noticias, transcripciones y trading.
