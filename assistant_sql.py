
# assistant_sql.py

import json

from llama_index.core import Settings
from llama_index.llms.ollama import Ollama
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.core.indices.struct_store.sql_query import NLSQLTableQueryEngine
from llama_index.core import SQLDatabase
from sqlalchemy import text
from llama_index.core.prompts import PromptTemplate
from db import engine


# -------------------------
# Connexion base SQL
# -------------------------
#sql_database = SQLDatabase(engine)

sql_database = SQLDatabase(
    engine,
    #include_tables=["dm_depenses", "prest_exec", "police", "benef"]
    include_tables=["dm_depenses"]
)

context_str = """
Table: dm_depenses

Columns:
- matricule_patient (integer) : patient identifier
- rembourse (numeric) : reimbursement amount
- date_prestation (date) : medical service date

This is the ONLY table available.
"""

# -------------------------
# LLM Ollama
# -------------------------
llm = Ollama(
    model="mistral",
    base_url="http://localhost:11434",
    request_timeout=300
)


# -------------------------
# Embeddings locaux
# -------------------------
embed_model = HuggingFaceEmbedding(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)


# -------------------------
# Configuration globale
# -------------------------
Settings.llm = llm
Settings.embed_model = embed_model


# -------------------------
# Création du moteur SQL
# -------------------------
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

query_engine = NLSQLTableQueryEngine(
    sql_database=sql_database,
    text_to_sql_prompt=text_to_sql_prompt,
    context_str=context_str,
    verbose=True
)

# FONCTION NETTOYAGE DE REQUETE
def clean_sql(sql_query: str):
    sql_query = sql_query.strip()

    # enlever markdown
    sql_query = sql_query.replace("```sql", "").replace("```", "")

    # garder uniquement la première requête
    if ";" in sql_query:
        sql_query = sql_query.split(";")[0] + ";"

    return sql_query

# FONCTION GARDE FOUR CONTRE REQUETES DANGEREUSES
def is_safe_query(sql):
    forbidden = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER"]
    for word in forbidden:
        if word in sql.upper():
            return False
    return True

def validate_tables(sql):
    allowed = ["dm_depenses"]
    sql_lower = sql.lower()

    if not any(t in sql_lower for t in allowed):
        raise ValueError("SQL contains unauthorized table")

    return True

def fix_sql(sql_query, error):
    prompt = f"""
The following SQL query produced an error.

SQL:
{sql_query}

ERROR:
{error}

Fix the SQL query.
Return ONLY corrected SQL.
"""

    response = llm.complete(prompt)

    return response.text.strip()

def limit_sql(sql_query: str, limit: int = 100) -> str:
    """Ajoute une limite automatique si aucune n'est présente"""
    if "limit" not in sql_query.lower():
        if sql_query.endswith(";"):
            sql_query = sql_query[:-1] + f" LIMIT {limit};"
        else:
            sql_query += f" LIMIT {limit};"
    return sql_query


def phrase_reponse_mistral(question: str, sql_query: str, results: list) -> str:
    """Demande à Mistral de formuler une phrase complète en français à partir des résultats."""
    results_str = json.dumps(results, ensure_ascii=False, default=str)
    prompt = f"""Tu es un assistant pour une base de données de remboursements médicaux (table dm_depenses).

Question de l'utilisateur : {question}

Requête SQL exécutée :
{sql_query}

Données obtenues (JSON) :
{results_str}

Consignes :
- Réponds en UNE SEULE phrase complète en français.
- La phrase doit répondre directement à la question, en s'appuyant sur les données.
- Si les données sont vides ou nulles, l'indiquer clairement en une phrase.
- Pas de liste à puces, pas de markdown, pas de préambule ("Voici la réponse :"), uniquement la phrase."""

    response = llm.complete(prompt)
    return (response.text or "").strip()


# -------------------------
# Fonction pour poser une question
# -------------------------
def ask(question: str):
    # Génération SQL via LLM
    response = query_engine.query(question)
    sql_query = response.metadata.get("sql_query")

    print("\nSQL généré :")
    print(sql_query)

    if not sql_query:
        return None

    # Nettoyage et limitation
    sql_query = clean_sql(sql_query)
    sql_query = limit_sql(sql_query)

    # Sécurité et validation
    if not is_safe_query(sql_query):
        raise ValueError("Unsafe SQL detected")
    validate_tables(sql_query)

    executed_sql = sql_query

    try:
        # Exécution SQL
        with engine.connect() as conn:
            result = conn.execute(text(sql_query))
            rows = result.fetchall()

    except Exception as e:
        print("\nErreur SQL détectée :", e)
        print("Tentative de correction automatique...")

        fixed_sql = fix_sql(sql_query, str(e))
        fixed_sql = clean_sql(fixed_sql)
        fixed_sql = limit_sql(fixed_sql)

        print("\nSQL corrigé :")
        print(fixed_sql)

        validate_tables(fixed_sql)

        executed_sql = fixed_sql

        with engine.connect() as conn:
            result = conn.execute(text(fixed_sql))
            rows = result.fetchall()

    # Préparer le résultat
    results = [dict(row._mapping) for row in rows]

    reponse_phrase = phrase_reponse_mistral(question, executed_sql, results)
    print("\nRéponse (phrase) :")
    print(reponse_phrase)

    return {"reponse": reponse_phrase, "donnees": results}

"""def ask(question: str):
    # Interroger LLM pour générer la requête SQL
    response = query_engine.query(question)

    sql_query = response.metadata.get("sql_query")
    print("\nSQL généré :")
    print(sql_query)

    if sql_query:
        # Exécuter la requête SQL via SQLAlchemy engine
        with engine.connect() as conn:
            #result = conn.execute(sql_query)
            result = conn.execute(text(sql_query))
            rows = result.fetchall()
            # Convertir en liste de dicts pour un accès plus simple
            data = [dict(row._mapping) for row in rows]
        return data
    else:
        return None
 """  

# modèle LLM (Mistral local)
#llm = Ollama(model="mistral")
#llm = Ollama(model="llama3.2:3b")
#llm = Ollama(model="mistral", request_timeout=300)
#llm = Ollama(model="phi3:mini",request_timeout=300)