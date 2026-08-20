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
