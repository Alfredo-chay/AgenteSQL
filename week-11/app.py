import json
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.tools import tool
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, inspect, text


load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAX_ROWS = 100
DEFAULT_SQLITE_PATH = BASE_DIR / "Chinook.db"


class ConnectionConfig(BaseModel):
    dbType: str = Field(description="sqlite or postgresql")
    sqlitePath: Optional[str] = None
    postgresUrl: Optional[str] = None


class AskRequest(BaseModel):
    question: str
    connection: ConnectionConfig


class ChartConfig(BaseModel):
    type: str
    xKey: str
    yKey: str
    title: str


class AgentTrace(BaseModel):
    step: str
    detail: str


class AskResponse(BaseModel):
    answer: str
    sql: Optional[str] = None
    table: list[dict[str, Any]] = Field(default_factory=list)
    chart: Optional[ChartConfig] = None
    trace: list[AgentTrace] = Field(default_factory=list)
    warning: Optional[str] = None
    error: Optional[str] = None


def _normalize_db_type(value: str) -> str:
    return value.strip().lower()


def _is_valid_postgres_url(value: str) -> bool:
    return value.startswith("postgresql://") or value.startswith("postgresql+psycopg://")


def _serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return str(value)
    return value


def _is_read_only_sql(query: str) -> bool:
    cleaned = re.sub(r"--.*?$", "", query, flags=re.MULTILINE).strip().lower()
    if not cleaned:
        return False

    # Avoid multi statement execution (except optional trailing semicolon).
    if ";" in cleaned.rstrip(";"):
        return False

    forbidden = re.search(
        r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|merge)\b",
        cleaned,
    )
    if forbidden:
        return False

    return cleaned.startswith("select") or cleaned.startswith("with")


def _build_connection_uri(cfg: ConnectionConfig) -> str:
    db_type = _normalize_db_type(cfg.dbType)
    if db_type == "sqlite":
        sqlite_path = (cfg.sqlitePath or str(DEFAULT_SQLITE_PATH)).strip()
        resolved = (BASE_DIR / sqlite_path).resolve() if not Path(sqlite_path).is_absolute() else Path(sqlite_path)
        if not resolved.exists():
            raise ValueError(f"No se encontro el archivo SQLite: {resolved}")
        return f"sqlite:///{resolved.as_posix()}"

    if db_type == "postgresql":
        postgres_url = (cfg.postgresUrl or "").strip()
        if not postgres_url:
            raise ValueError("Debe proporcionar postgresUrl para PostgreSQL")
        if not _is_valid_postgres_url(postgres_url):
            raise ValueError("postgresUrl debe iniciar con postgresql:// o postgresql+psycopg://")
        return postgres_url

    raise ValueError("dbType invalido. Use sqlite o postgresql")


def _extract_json_block(text_payload: str) -> dict[str, Any]:
    stripped = text_payload.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{[\s\S]*\}", stripped)
    if not match:
        raise ValueError("El agente no devolvio JSON valido")

    return json.loads(match.group(0))


def _normalize_chart_payload(chart_payload: Any, rows: list[dict[str, Any]]) -> Optional[ChartConfig]:
    if not chart_payload:
        return None

    if not isinstance(chart_payload, dict):
        return None

    chart_type = str(chart_payload.get("type", "bar")).lower().strip()
    if chart_type not in {"bar", "line", "pie"}:
        chart_type = "bar"

    x_key = str(chart_payload.get("xKey", "")).strip()
    y_key = str(chart_payload.get("yKey", "")).strip()
    title = str(chart_payload.get("title", "Grafica")).strip() or "Grafica"

    if not rows:
        return None

    first = rows[0]
    keys = list(first.keys())
    if not x_key and len(keys) >= 1:
        x_key = keys[0]
    if not y_key and len(keys) >= 2:
        y_key = keys[1]

    if not x_key or not y_key:
        return None

    if x_key not in first or y_key not in first:
        return None

    numeric_values = [isinstance(row.get(y_key), (int, float)) for row in rows if row.get(y_key) is not None]
    if not numeric_values or not all(numeric_values):
        return None

    return ChartConfig(type=chart_type, xKey=x_key, yKey=y_key, title=title)


def _build_tools(engine):
    inspector = inspect(engine)

    @tool
    def list_tables() -> str:
        """List all available tables in the current database."""
        table_names = inspector.get_table_names()
        if not table_names:
            return "No hay tablas disponibles."
        return ", ".join(sorted(table_names))

    @tool
    def get_schema(table_names_csv: str) -> str:
        """Return table schemas for the comma-separated table names provided."""
        names = [name.strip() for name in table_names_csv.split(",") if name.strip()]
        if not names:
            return "Debe proporcionar al menos un nombre de tabla."

        lines: list[str] = []
        for name in names:
            if name not in inspector.get_table_names():
                lines.append(f"Tabla {name}: no existe")
                continue

            columns = inspector.get_columns(name)
            cols = ", ".join(f"{col['name']} ({col['type']})" for col in columns)
            lines.append(f"Tabla {name}: {cols}")
        return "\n".join(lines)

    @tool
    def check_sql(query: str) -> str:
        """Validate SQL syntax before execution. Use this before run_sql."""
        if not _is_read_only_sql(query):
            return "SQL rechazada: solo se permiten consultas de lectura (SELECT o WITH)."

        dialect_name = engine.dialect.name
        explain_query = f"EXPLAIN QUERY PLAN {query}" if dialect_name == "sqlite" else f"EXPLAIN {query}"

        try:
            with engine.connect() as conn:
                conn.execute(text(explain_query))
            return "SQL valida para ejecucion"
        except Exception as exc:
            return f"SQL invalida: {exc}"

    @tool
    def run_sql(query: str) -> str:
        """Execute a read-only SQL query and return rows as JSON."""
        if not _is_read_only_sql(query):
            return json.dumps(
                {"error": "Solo se permiten consultas de lectura."},
                ensure_ascii=False,
            )

        try:
            with engine.connect() as conn:
                result = conn.execute(text(query))
                rows = [dict(row._mapping) for row in result.fetchall()]
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

        safe_rows = [{k: _serialize_value(v) for k, v in row.items()} for row in rows]
        truncated = len(safe_rows) > MAX_ROWS
        if truncated:
            safe_rows = safe_rows[:MAX_ROWS]

        return json.dumps(
            {
                "rows": safe_rows,
                "row_count": len(rows),
                "returned_rows": len(safe_rows),
                "truncated": truncated,
            },
            ensure_ascii=False,
        )

    return [list_tables, get_schema, check_sql, run_sql]


def _extract_text_from_agent_result(result: dict[str, Any]) -> str:
    messages = result.get("messages", [])
    if not messages:
        return ""
    last_content = messages[-1].content
    if isinstance(last_content, str):
        return last_content
    if isinstance(last_content, list):
        return "\n".join(
            item.get("text", "") if isinstance(item, dict) else str(item)
            for item in last_content
        )
    return str(last_content)


def _extract_trace(result: dict[str, Any]) -> list[AgentTrace]:
    trace: list[AgentTrace] = []
    messages = result.get("messages", [])

    for message in messages:
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls:
            for call in tool_calls:
                name = call.get("name", "tool")
                args = call.get("args", {})
                trace.append(AgentTrace(step=f"tool_call:{name}", detail=json.dumps(args, ensure_ascii=False)))

        msg_type = getattr(message, "type", "")
        if msg_type == "tool":
            tool_name = getattr(message, "name", "tool")
            content = str(getattr(message, "content", ""))
            trace.append(AgentTrace(step=f"tool_result:{tool_name}", detail=content[:350]))

    return trace


def _fallback_chart(rows: list[dict[str, Any]]) -> Optional[ChartConfig]:
    if len(rows) < 2:
        return None

    keys = list(rows[0].keys())
    if len(keys) < 2:
        return None

    x_key = keys[0]
    y_key = keys[1]
    if all(isinstance(row.get(y_key), (int, float)) for row in rows if row.get(y_key) is not None):
        return ChartConfig(type="bar", xKey=x_key, yKey=y_key, title="Visualizacion sugerida")
    return None


def run_sql_agent(question: str, connection_uri: str) -> AskResponse:
    engine = create_engine(connection_uri)

    # Validate the connection early for clearer user errors.
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

    tools = _build_tools(engine)
    model = init_chat_model(os.getenv("OPENAI_MODEL", "gpt-5.2"))

    system_prompt = """
Eres un agente SQL para responder preguntas en lenguaje natural.
Tu flujo obligatorio es:
1) list_tables
2) get_schema de las tablas relevantes
3) crear SQL de solo lectura
4) check_sql
5) run_sql
6) responder SOLO con JSON valido.

Reglas:
- Nunca ejecutes SQL de escritura (INSERT, UPDATE, DELETE, DROP, etc.).
- Si falla check_sql o run_sql, corrige el SQL y vuelve a intentar.
- Si la pregunta no se puede responder con la base actual, devuelve error o warning claro.
- Limita resultados a un maximo de 100 filas.

Formato JSON de salida (sin markdown):
{
  "answer": "explicacion en espanol",
  "sql": "consulta SQL final usada",
  "table": [ {"col": "valor"} ],
  "chart": {
    "type": "bar|line|pie",
    "xKey": "columna_x",
    "yKey": "columna_y",
    "title": "titulo"
  } | null,
  "warning": "mensaje opcional" | null,
  "error": "mensaje opcional" | null
}

Solo agrega chart cuando sea razonable para visualizacion.
""".strip()

    agent = create_agent(model=model, tools=tools, system_prompt=system_prompt)
    result = agent.invoke({"messages": [{"role": "user", "content": question}]})

    trace = _extract_trace(result)
    raw_payload = _extract_text_from_agent_result(result)
    parsed = _extract_json_block(raw_payload)

    answer = str(parsed.get("answer", "No se obtuvo respuesta del agente.")).strip()
    sql = parsed.get("sql")

    table_payload = parsed.get("table", [])
    table = table_payload if isinstance(table_payload, list) else []

    normalized_rows: list[dict[str, Any]] = []
    for row in table:
        if isinstance(row, dict):
            normalized_rows.append({k: _serialize_value(v) for k, v in row.items()})

    chart = _normalize_chart_payload(parsed.get("chart"), normalized_rows)
    if chart is None:
        chart = _fallback_chart(normalized_rows)

    warning = parsed.get("warning")
    error = parsed.get("error")

    if normalized_rows and chart is None and not warning:
        warning = "El resultado es valido, pero no tiene forma apta para una grafica automatica."

    return AskResponse(
        answer=answer,
        sql=str(sql) if sql else None,
        table=normalized_rows,
        chart=chart,
        trace=trace,
        warning=str(warning) if warning else None,
        error=str(error) if error else None,
    )


app = FastAPI(title="Week 11 SQL Agent", version="1.0.0")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
def root() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/ask", response_model=AskResponse)
def ask(payload: AskRequest) -> AskResponse:
    question = payload.question.strip()
    if not question:
        return AskResponse(answer="", error="Debe ingresar una pregunta.")

    try:
        connection_uri = _build_connection_uri(payload.connection)
        return run_sql_agent(question=question, connection_uri=connection_uri)
    except Exception as exc:
        return AskResponse(
            answer="No pude completar la consulta.",
            error=f"Error controlado: {exc}",
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
