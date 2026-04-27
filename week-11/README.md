# Week 11 - SQL Agent Web (Texto + Tabla + Grafica)

Sistema web con frontend + backend donde un agente SQL responde preguntas en lenguaje natural y devuelve:

- explicacion en lenguaje natural,
- SQL generado,
- resultados tabulares,
- estructura para visualizacion (grafica) cuando aplica.

El proyecto extiende el ejemplo visto en clase (SQL Agent) para que no solo haga text-to-SQL, sino que entregue una salida lista para renderizar en UI.

## Arquitectura

- Backend: `FastAPI` + `LangChain create_agent` + tools SQL custom (`list_tables`, `get_schema`, `check_sql`, `run_sql`).
- Frontend: HTML + JS + CSS servido por FastAPI.
- Graficas: `Chart.js`.
- Motores soportados: `SQLite` y `PostgreSQL`.

Flujo del agente:

1. Lista tablas.
2. Consulta esquema de tablas relevantes.
3. Genera SQL de lectura.
4. Revisa SQL antes de ejecutar.
5. Ejecuta SQL y corrige si hay error.
6. Devuelve JSON estructurado para frontend.

## Estructura de salida del agente

Respuesta esperada por frontend (consistente):

```json
{
   "answer": "Las ventas aumentaron en marzo y abril.",
   "sql": "SELECT month, total_sales FROM sales ORDER BY month;",
   "table": [
      { "month": "Jan", "total_sales": 1200 },
      { "month": "Feb", "total_sales": 1500 },
      { "month": "Mar", "total_sales": 2100 }
   ],
   "chart": {
      "type": "bar",
      "xKey": "month",
      "yKey": "total_sales",
      "title": "Ventas por mes"
   },
   "warning": null,
   "error": null,
   "trace": [
      { "step": "tool_call:list_tables", "detail": "{}" }
   ]
}
```

## Requisitos

- Python 3.12+
- uv
- `OPENAI_API_KEY` en `.env`

## Instalacion

Desde `week-11/`:

```bash
uv sync
```

Crear `.env`:

```bash
OPENAI_API_KEY=sk-tu-api-key
OPENAI_MODEL=gpt-5.2
```

## Ejecutar la app web

Desde `week-11/`:

```bash
uv run uvicorn app:app --reload --port 8000
```

Abrir en navegador:

```text
http://localhost:8000
```

## Configurar SQLite

1. Seleccionar `SQLite` en la UI.
2. Usar `Chinook.db` (incluido en esta carpeta) o ruta absoluta a otro `.db`.
3. Hacer preguntas en lenguaje natural.

## Configurar PostgreSQL

Opcion rapida con Docker (usa `compose.yml` de este folder):

```bash
docker compose -f compose.yml up -d
```

En UI seleccionar `PostgreSQL` y usar por ejemplo:

```text
postgresql+psycopg://postgres:postgres@localhost:5432/agentdb
```

Nota: si la base no tiene tablas de negocio, el agente avisara que no puede responder con datos utiles.

## Casos minimos demostrables

### Caso 1 - Tabular simple

Pregunta ejemplo:

```text
Muestreme los 10 clientes con mayor gasto
```

Esperado:

- respuesta textual,
- SQL generado,
- tabla.

### Caso 2 - Graficable

Pregunta ejemplo:

```text
Muestreme las ventas por mes
```

Esperado:

- respuesta textual,
- SQL generado,
- tabla,
- grafica.

### Caso 3 - Error controlado o no graficable

Ejemplos:

- conexion invalida,
- pregunta imposible con el esquema actual,
- resultado sin forma grafica.

Esperado:

- mensaje `error` o `warning` claro en UI.

## Endpoints backend

- `GET /api/health`
- `POST /api/ask`

Payload de `POST /api/ask`:

```json
{
   "question": "Muestreme las ventas por mes",
   "connection": {
      "dbType": "sqlite",
      "sqlitePath": "Chinook.db",
      "postgresUrl": ""
   }
}
```

## Como se decide si hay grafica

El agente propone `chart` en su JSON final solo cuando es razonable.
Si no la propone, el backend intenta una inferencia basica:

- al menos 2 filas,
- una columna para eje X,
- una columna numerica para eje Y.

Si no cumple, retorna warning de no graficable.

## Trazabilidad basica

El backend expone `trace` con:

- llamadas de tools,
- argumentos de tool calling,
- resumen corto de resultados de tools.

Esto permite explicar como se construyo la respuesta.

## Tecnologias

- Python
- FastAPI
- LangChain
- SQLAlchemy
- SQLite / PostgreSQL
- Chart.js

## Entregable Canvas (recordatorio)

Subir 1 PDF que incluya:

- Link al video en Google Drive (max 3 min)
- Link al repositorio publico de GitHub

Si no hay video, la tarea vale 0 segun la regla indicada por el curso.
