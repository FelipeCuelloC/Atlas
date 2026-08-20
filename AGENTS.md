# Reglas de trabajo de Atlas

Estas reglas aplican a todo el repositorio.

## Propósito

Construir un sistema local y auditable de inteligencia para inversiones. Optimizar primero por
integridad de datos, reproducibilidad y control de riesgo; después por sofisticación.

## Límites obligatorios

- No implementar ni activar trading real sin una tarea explícita y una revisión humana separada.
- No guardar credenciales, tokens, datos personales ni archivos `.env` en Git.
- No presentar backtests, señales o pronósticos como certezas.
- Toda señal debe respetar el tiempo: una observación solo puede influir decisiones posteriores.
- Toda simulación debe declarar costos, universo, periodo y supuestos.
- No copiar repositorios externos dentro de `src/`; integrarlos como dependencias o adaptadores.
- Revisar licencia, actividad, seguridad y costo de operación antes de adoptar un componente.

## Calidad mínima para cada cambio

- Pruebas deterministas y sin red para la lógica central.
- Formato y análisis estático limpios.
- Errores accionables; nada de fallos silenciosos.
- Artefactos generados y datos locales permanecen fuera de Git.
- Actualizar la documentación cuando cambie una decisión arquitectónica.

## Diseño

Mantener las capas separadas: fuentes, almacenamiento, calidad, investigación, riesgo, ejecución,
memoria, interfaz y observabilidad. El núcleo no debe depender de una interfaz gráfica ni de un
proveedor específico de IA.

