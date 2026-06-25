"""
RAG Text-to-SQL avec LlamaIndex (inspiré de assistant_sql.py).

- Utilise NLSQLTableQueryEngine avec un prompt strict.
- Limite la génération à dm_depenses.
- Ajoute des garde-fous (clean/limit/safe/validate).
"""
from __future__ import annotations

import re
from typing import Optional

from sqlalchemy import create_engine

try:
	from llama_index.core import Settings, SQLDatabase
	from llama_index.core.indices.struct_store.sql_query import NLSQLTableQueryEngine
	from llama_index.core.prompts import PromptTemplate
	from llama_index.embeddings.huggingface import HuggingFaceEmbedding
	from llama_index.llms.ollama import Ollama
	_HAS_LLAMA = True
except ImportError:
	_HAS_LLAMA = False
	Settings = None
	SQLDatabase = None
	NLSQLTableQueryEngine = None
	PromptTemplate = None
	HuggingFaceEmbedding = None
	Ollama = None


DM_TABLE = "dm_depenses"
_DB_CONFIG = {"host": "localhost", "database": "basesante", "user": "postgres", "password": "root"}
_ENGINE = None
_SQL_DATABASE = None
_QUERY_ENGINE = None
_SETTINGS_KEY = None


def _get_engine():
	global _ENGINE
	if _ENGINE is None:
		db_url = "postgresql://{user}:{password}@{host}/{database}".format(**_DB_CONFIG)
		_ENGINE = create_engine(db_url, pool_pre_ping=True)
	return _ENGINE


def _build_context_str(
	schema_context: Optional[str],
	col_matricule: str,
	col_montant: str,
	col_date: str,
	col_type: str,
) -> str:
	if schema_context and str(schema_context).strip():
		return f"This is the ONLY table available.\n\n{schema_context}"
	return f"""
Table: {DM_TABLE}

Columns:
- {col_matricule} (text/integer) : patient identifier
- {col_montant} (numeric) : reimbursement amount
- {col_date} (date/timestamp) : expense date
- {col_type} (text) : type of prestation

This is the ONLY table available.
""".strip()


def _ensure_settings(model: str, base_url: str):
	global _SETTINGS_KEY
	if not _HAS_LLAMA:
		raise ImportError(
			"LlamaIndex requis: pip install llama-index-core llama-index-llms-ollama llama-index-embeddings-huggingface"
		)
	key = f"{model}|{base_url}"
	if _SETTINGS_KEY == key:
		return
	Settings.llm = Ollama(model=model, base_url=base_url, request_timeout=300)
	Settings.embed_model = HuggingFaceEmbedding(model_name="sentence-transformers/all-MiniLM-L6-v2")
	_SETTINGS_KEY = key


def _get_query_engine(
	model: str,
	base_url: str,
	context_str: str,
):
	global _SQL_DATABASE, _QUERY_ENGINE
	_ensure_settings(model, base_url)
	if _SQL_DATABASE is None:
		_SQL_DATABASE = SQLDatabase(_get_engine(), include_tables=[DM_TABLE])

	text_to_sql_prompt = PromptTemplate(
		"""
You are a senior PostgreSQL engineer.

You must generate a SQL query using ONLY the schema provided.

DATABASE SCHEMA
---------------
{context_str}

STRICT RULES
------------
1. Use ONLY the tables listed in the schema
2. Use ONLY the columns listed
3. Never invent tables
4. Never invent columns
5. Do not explain anything
6. Return ONLY SQL
7. Use PostgreSQL syntax
8. No JOIN
9. Never filter on statut

EXAMPLE

Question: total remboursement pour un patient
SQLQuery:
SELECT SUM(rembourse)
FROM dm_depenses
WHERE matricule_patient = 12345;

Question: {query_str}

SQLQuery:
"""
	)

	_QUERY_ENGINE = NLSQLTableQueryEngine(
		sql_database=_SQL_DATABASE,
		text_to_sql_prompt=text_to_sql_prompt,
		context_str=context_str,
		verbose=False,
	)
	return _QUERY_ENGINE


def clean_sql(sql_query: str) -> str:
	sql_query = (sql_query or "").strip()
	sql_query = sql_query.replace("```sql", "").replace("```", "").strip()
	if ";" in sql_query:
		sql_query = sql_query.split(";")[0] + ";"
	return sql_query


def is_safe_query(sql_query: str) -> bool:
	forbidden = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "GRANT", "REVOKE"]
	sql_upper = (sql_query or "").upper()
	return not any(word in sql_upper for word in forbidden)


def validate_tables(sql_query: str) -> bool:
	sql_lower = (sql_query or "").lower()
	if DM_TABLE not in sql_lower:
		raise ValueError("SQL contains unauthorized table")
	if " join " in sql_lower:
		raise ValueError("JOIN not allowed")
	if re.search(r"\bstatut\s*=", sql_lower) or re.search(r"\bstatut\s+in\s*\(", sql_lower):
		raise ValueError("Filtering by statut is not allowed")
	return True


def limit_sql(sql_query: str, limit: int = 100) -> str:
	if "limit" not in (sql_query or "").lower():
		if sql_query.endswith(";"):
			return sql_query[:-1] + f" LIMIT {limit};"
		return sql_query + f" LIMIT {limit};"
	return sql_query


def fix_sql(sql_query: str, error: str) -> str:
	"""Correction SQL de secours via le même LLM."""
	prompt = f"""
The following SQL query produced an error.

SQL:
{sql_query}

ERROR:
{error}

Fix the SQL query.
Return ONLY corrected SQL.
"""
	resp = Settings.llm.complete(prompt)
	return str(getattr(resp, "text", resp)).strip()


def generate_sql(
	question: str,
	matricule: str,
	model: str = "mistral",
	base_url: str | None = "http://localhost:11434",
	schema_context: str | None = None,
	col_matricule: str = "matricule_patient",
	col_montant: str = "montant_rembourse",
	col_date: str = "date_comptable",
	col_type: str = "prestations",
) -> str:
	"""
	Retourne une requête SQL SELECT sur dm_depenses à partir d'une question NL.
	"""
	base_url = base_url or "http://localhost:11434"
	context_str = _build_context_str(schema_context, col_matricule, col_montant, col_date, col_type)
	query_engine = _get_query_engine(model=model, base_url=base_url, context_str=context_str)

	question_aug = (
		f"Pour le matricule '{matricule}', réponds sur dm_depenses uniquement. "
		f"Utilise d.{col_matricule} = '{matricule}'. "
		f"Question: {question}"
	)
	response = query_engine.query(question_aug)
	sql_query = ""
	if hasattr(response, "metadata") and response.metadata:
		sql_query = response.metadata.get("sql_query") or response.metadata.get("sql") or ""
	if not sql_query:
		sql_query = str(getattr(response, "response", "") or "").strip()

	sql_query = clean_sql(sql_query)
	sql_query = limit_sql(sql_query, limit=100)
	if not is_safe_query(sql_query):
		raise ValueError("Unsafe SQL detected")
	validate_tables(sql_query)
	return sql_query.rstrip(";")


def is_available() -> bool:
	return _HAS_LLAMA

