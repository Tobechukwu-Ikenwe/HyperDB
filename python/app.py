"""Natural-language read-only query interface for an application SQLite file."""

import os
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st
from transformers import AutoTokenizer, T5ForConditionalGeneration

from hyperdb_bridge import execute_sqlite_query
from sqlite_source import database_schema, execute_read_only


ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "hyperdb-text2sql/checkpoint-2625"
DEMO_DATABASE = ROOT / "data/text2sql/spider_data/database/department_management/department_management.sqlite"
SCHEMA_TOKEN_LIMIT = 512


@st.cache_resource
def load_model():
    tokenizer = AutoTokenizer.from_pretrained(
        str(MODEL_PATH), use_fast=True, local_files_only=True
    )
    model = T5ForConditionalGeneration.from_pretrained(
        str(MODEL_PATH), local_files_only=True
    ).to("cpu")
    return tokenizer, model


def generate_sql(question: str, schema: str) -> str:
    tokenizer, model = load_model()
    prompt = f"schema:\n{schema}\nquestion:\n{question}"
    inputs = tokenizer(prompt, return_tensors="pt", truncation=False)
    if inputs["input_ids"].shape[-1] > SCHEMA_TOKEN_LIMIT:
        raise ValueError(
            f"The database schema and question exceed the model's {SCHEMA_TOKEN_LIMIT}-token input "
            "limit. This demo needs a smaller schema or a selected-table workflow."
        )
    outputs = model.generate(**inputs, max_new_tokens=128)
    return tokenizer.decode(outputs[0], skip_special_tokens=True).strip()


st.set_page_config(page_title="HyperDB", page_icon="🗄️")
st.title("HyperDB")
st.caption("Ask questions about an SQLite database file in natural language.")
st.caption(
    "Generated SQL can be wrong; use ‘Show generated SQL’ to inspect the query."
)

default_path = os.environ.get("HYPERDB_DATABASE_PATH", str(DEMO_DATABASE))
database_path = st.text_input(
    "SQLite database file",
    value=default_path,
    help="Enter a path on the machine running this app. The database is opened read-only.",
)

try:
    schema = database_schema(database_path)
except (OSError, ValueError, sqlite3.Error) as error:
    st.error(f"Could not connect to that SQLite file: {error}")
    st.stop()

with st.expander("Connected database schema"):
    st.code(schema, language="text")

execution_mode = st.selectbox(
    "Run the generated SQL with",
    ["Connected SQLite database", "HyperDB C++ engine (limited import)"],
    help=(
        "SQLite runs against the complete selected file. HyperDB C++ imports up to "
        "10,000 rows per table and supports at most two tables per query."
    ),
)
question = st.text_input(
    "Ask your database", placeholder="Which department has the biggest budget?"
)

if st.button("Ask HyperDB", type="primary"):
    if not question.strip():
        st.warning("Enter a question about the connected database.")
    else:
        try:
            with st.spinner("Generating SQL and querying your database…"):
                sql = generate_sql(question.strip(), schema)
                if not sql:
                    raise ValueError("The model did not generate SQL.")
                if execution_mode == "Connected SQLite database":
                    result = execute_read_only(database_path, sql)
                else:
                    result = execute_sqlite_query(database_path, sql)
                    result["truncated"] = len(result["rows"]) > 100
                    result["rows"] = result["rows"][:100]
            st.session_state["natural_query_result"] = {
                "database_path": str(Path(database_path).expanduser().resolve()),
                "question": question.strip(),
                "sql": sql,
                "result": result,
                "mode": execution_mode,
            }
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            st.session_state.pop("natural_query_result", None)
            st.error(f"Could not answer that question: {error}")

saved = st.session_state.get("natural_query_result")
current_path = str(Path(database_path).expanduser().resolve())
if (
    saved
    and saved["database_path"] == current_path
    and saved["question"] == question.strip()
    and saved["mode"] == execution_mode
):
    st.subheader("Answer")
    if saved["result"]["columns"]:
        st.dataframe(
            pd.DataFrame(saved["result"]["rows"], columns=saved["result"]["columns"]),
            width="stretch",
        )
    else:
        st.info("The query returned no rows.")
    if saved["result"].get("truncated"):
        st.caption(
            "Showing the first 100 rows. The query ran against the connected database."
        )
    with st.expander("Show generated SQL"):
        st.code(saved["sql"], language="sql")
    st.caption(f"Source: {Path(saved['database_path']).name} · {saved['mode']}")
