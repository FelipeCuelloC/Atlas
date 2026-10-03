# Etapa 25 · Laboratorio econométrico y fábrica de investigación

## Resultado

Atlas v0.25 investiga por su cuenta mientras la aplicación está abierta. Ataca primero sus
propias estrategias, mide riesgo, prueba señales y arma carteras candidatas, registrando cada
intento. Diseño y alternativas en [ADR 0030](adr/0030-research-lab.md).

## Definición de terminado

1. Diez estimadores sobre numpy y scipy, cada uno con una prueba de respuesta conocida.
2. Cuatro familias de experimentos sobre un espacio declarado de 414 pruebas.
3. Ledger encadenado con intención y resultado; un fallo cuenta como intento.
4. Barrera fija que deflacta la ventaja sobre el índice por el número real de carteras probadas.
5. Proceso de fondo que arranca y termina con la ventana, se pausa en batería y cede ante un
   trabajo en curso.
6. La barra superior distingue «INVESTIGANDO», «TRABAJANDO» y «QUIETO».
7. Pantalla Laboratorio con refutaciones, carteras, señales, riesgo y registro.
8. Ningún experimento usa datos posteriores a su fecha de decisión; hay prueba que lo verifica.

## Uso

Abrir Atlas desde su icono; el laboratorio arranca solo. Pantalla `4` o comando `lab`.
Una tanda manual:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime lab-run --max-trials 50
```

## Verificación · 3 de octubre de 2026

- Suite completa: 363 pruebas sin red. Las del laboratorio cubren cada estimador (por ejemplo,
  20 % de volatilidad y 0,3 de correlación dan 12,2 % con diez activos y un piso de 11,0 %),
  el ledger, la reapertura del espacio con datos nuevos y la ausencia de anticipación.
- Sobre la instalación real: 414 experimentos en unos cinco minutos, cero fallidos.

## Lo que encontró en la primera corrida

Datos al 2 de octubre de 2026. Nada de esto es una recomendación.

- **Ninguna de las cuatro estrategias vigentes le gana a repartir igual entre las diez.** El
  alfa frente a igual peso no es significativo en ninguna (t entre −0,8 y 1,3). La estrategia
  principal, momentum con baja volatilidad, tiene alfa de −0,6 % anual y supera al índice en
  22 % de los bloques.
- **La señal de baja volatilidad ordena al revés en este universo.** Su IC es negativo con
  t cercano a −3,5: los activos menos volátiles rindieron menos después. Atlas la usa con peso
  positivo en dos estrategias.
- **Reversión a cinco sesiones** es la señal con mejor IC (t 4,4 en el universo de 31).
- **De 320 carteras, cero pasan la barrera.** Las mejores tienen t de alfa de 2,3; con 320
  intentos el azar solo ya explica un Sharpe de 0,85 sobre el índice.
- **Diversificación:** las diez a igual peso tienen 14,8 % de volatilidad con un piso de
  10,6 %. La cartera del modelo, con tres acciones, 20,2 %.
- **Cointegración:** 3 de 45 pares pasan al 5 %; por azar se esperan 2,2.

## Límites

Los de ADR 0030. En particular: el universo de diez son sobrevivientes, así que incluso el
resultado «no le ganan al índice» está medido sobre un índice sesgado hacia arriba; y el torneo
cuantitativo todavía no descuenta los intentos del laboratorio.
