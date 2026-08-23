# ADR 0012 · Cartera sombra sin bróker

## Estado

Aceptado para Atlas v0.9.

## Contexto

El ledger prospectivo conserva lo que Atlas habría mantenido después de una fecha de emisión, pero
no responde todavía cuánto capital ficticio habría quedado en caja, cuántas unidades se habrían
adquirido o cómo evolucionaría el NAV con fricciones. Integrar LEAN, NautilusTrader o un broker
sandbox en esta fase ampliaría permisos y superficie operativa antes de validar la contabilidad
mínima.

## Decisión

Implementar un event ledger local y pequeño, separado del backtest y del ledger prospectivo. Cada
pronóstico obtiene una cuenta nocional long-only. La entrada se simula en la primera sesión común
posterior a la emisión, con comisión y slippage versionados; las valoraciones posteriores se
reconstruyen desde unidades, caja y marcas observadas.

El módulo no contiene adaptadores de broker, campos de credenciales ni operaciones mutables desde
la API. Research Operations lo invoca únicamente después de superar sus barreras de salud y la
API loopback solo proyecta artefactos existentes.

## Consecuencias

Atlas puede medir el camino real de una señal desde su emisión sin confundirlo con un backtest y
sin riesgo de enviar órdenes. El modelo de fills EOD es deliberadamente conservador pero simple:
no representa spread variable, impacto, aperturas, cierres parciales ni eventos intradía. Cada
cuenta necesita sesiones futuras almacenadas para pasar de pendiente a activa.

## Criterio para adoptar un motor externo

Comparar LEAN y NautilusTrader solo cuando existan suficientes cuentas sombra maduras y una
necesidad medible de calendarios, acciones corporativas, fills parciales o microestructura. La
adopción debe preservar el ledger prospectivo, el replay independiente, los costos explícitos, la
ausencia predeterminada de credenciales y la aprobación humana antes de cualquier permiso nuevo.
