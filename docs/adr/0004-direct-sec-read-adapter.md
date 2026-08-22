# ADR 0004 · Adaptador directo y de solo lectura para SEC

- Estado: aceptado
- Fecha: 2026-08-21

## Contexto

Atlas necesita su primera fuente empresarial real sin incorporar todavía una plataforma grande ni
depender de credenciales comerciales. SEC publica APIs JSON para ticker/CIK, formularios y XBRL.

## Decisión

Implementar un adaptador pequeño sobre las API oficiales usando la biblioteca estándar de Python.
El adaptador solo lee, limita solicitudes, conserva respuestas inmutables, verifica hashes y expone
objetos de dominio independientes del proveedor. EdgarTools permanece como candidato para funciones
más profundas —documentos completos, secciones y consultas— detrás del mismo contrato.

## Consecuencias

- La ruta básica no añade dependencias ni claves.
- El comportamiento crítico puede probarse completamente offline.
- Atlas controla explícitamente caché, tiempo y procedencia.
- Debemos mantener el mapeo de taxonomías y revisar cambios de esquema de SEC.
