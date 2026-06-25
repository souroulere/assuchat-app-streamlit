from llama_index.core import Settings
from llama_index.llms.ollama import Ollama
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.core.indices.struct_store.sql_query import NLSQLTableQueryEngine
from llama_index.core import SQLDatabase
from sqlalchemy import text
from llama_index.core.prompts import PromptTemplate
from db import engine
import json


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
•⁠  ⁠matricule_patient (integer) : patient identifier
•⁠  ⁠rembourse (numeric) : reimbursement amount
•⁠  ⁠date_prestation (date) : medical service date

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
1.⁠ ⁠Use ONLY the tables listed in the schema
2.⁠ ⁠Use ONLY the columns listed
3.⁠ ⁠Never invent tables
4.⁠ ⁠Never invent columns
5.⁠ ⁠Do not explain anything
6.⁠ ⁠Return ONLY SQL
7.⁠ ⁠Use PostgreSQL syntax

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
    sql_query = sql_query.replace("⁠ sql", "").replace(" ⁠", "")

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

        with engine.connect() as conn:
            result = conn.execute(text(fixed_sql))
            rows = result.fetchall()

    # Préparer le résultat
    results = [dict(row._mapping) for row in rows]

    # Générer une explication en français
    explanation = query_engine.query(f"Explique en français le résultat de cette requête SQL : {sql_query}").response
    print("\nExplication :")
    print(explanation)

    return results


def build_complete_sentence(question: str, rows: list) -> str:
    """Demande à Mistral de formuler une réponse finale en phrase complète."""
    rows_json = json.dumps(rows, ensure_ascii=False, default=str)
    prompt = f"""
Tu es un assistant santé.

Question utilisateur:
{question}

Résultats SQL (JSON):
{rows_json}

Consignes strictes:
- Réponds en français.
- Donne une phrase complète, claire et naturelle.
- Réponds directement à la question.
- Si la liste est vide, indique clairement qu'aucune donnée n'a été trouvée.
- N'utilise ni puces, ni markdown, ni préambule.
"""
    response = llm.complete(prompt)
    text = (response.text or "").strip()
    return text if text else "Je n'ai pas pu formuler une réponse exploitable à partir des données trouvées."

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


def analyze_and_respond(user_question: str, matricule: str, provider: str, model: str, base_url: str = None):
    """
    Wrapper de compatibilité avec app.py.
    Utilise ask() et force un filtre matricule dans la question NL.
    """
    try:
        q = (
            f"{user_question}\n"
            f"Important: limite le résultat au matricule_patient = {matricule}."
        )
        data = ask(q)
        if data is None:
            return "Je n'ai pas pu générer de résultat pour votre demande."
        return build_complete_sentence(user_question, data)
    except Exception as e:
        return f"❌ Erreur lors de l'analyse: {e}"