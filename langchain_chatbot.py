"""
Module LangChain : chaînes pour génération SQL et réponses générales (Ollama).
Requis : pip install langchain-core langchain-community
"""
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

try:
	from langchain_community.chat_models.ollama import ChatOllama
except ImportError:
	from langchain_ollama import ChatOllama


_DEFAULT_BASE_URL = "http://localhost:11434"
_DEFAULT_MODEL = "mistral"


def _get_llm(model: str, base_url: str, timeout: int = 300, max_tokens: int = 2048):
	"""Retourne une instance ChatOllama configurée."""
	return ChatOllama(
		model=model,
		base_url=base_url or _DEFAULT_BASE_URL,
		temperature=0.3,
		num_predict=max_tokens,
		timeout=timeout,
	)


# Prompt pour génération SQL (dm_depenses uniquement)
SQL_PROMPT = ChatPromptTemplate.from_messages([
	("system", "Tu es un assistant qui génère UNIQUEMENT des requêtes SQL PostgreSQL. Réponds uniquement avec du SQL, sans texte. Table: dm_depenses. Pas de JOIN. Ne jamais filtrer sur la colonne statut."),
	("human", """SQL PostgreSQL SELECT uniquement. Table: dm_depenses d. Pas de texte, pas de JOIN.

Q: {question}
Matricule: {matricule}
{prestations_text}{keyword_hint}{year_hint}

Règles:
- FROM dm_depenses d
- WHERE d.{col_matricule} = '{matricule}'
- Montant: SUM(CAST(d.{col_montant} AS NUMERIC))
- Prestation: d.{col_type} = 'NOM_EXACT'
- Ne jamais filtrer sur la colonne statut.
- LIMIT 100 si pas de SUM

Schéma: {schema_description}

Exemples:
SELECT SUM(CAST(d.{col_montant} AS NUMERIC)) AS total FROM dm_depenses d WHERE d.{col_matricule} = '{matricule}'
SELECT SUM(CAST(d.{col_montant} AS NUMERIC)) AS total FROM dm_depenses d WHERE d.{col_matricule} = '{matricule}' AND d.{col_type} = 'CONSULTATION'
SELECT * FROM dm_depenses d WHERE d.{col_matricule} = '{matricule}' ORDER BY d.{col_date} DESC LIMIT 100

SQL:"""),
])


# Prompt pour questions générales (hors données)
GENERAL_PROMPT = ChatPromptTemplate.from_messages([
	("system", "Tu es un assistant utile. Tu dois TOUJOURS répondre UNIQUEMENT en français."),
	("human", "{question}"),
])


def build_sql_chain(model: str, base_url: str, timeout: int = 180, max_tokens: int = 256):
	"""Construit la chaîne LangChain : contexte -> SQL (texte brut)."""
	llm = _get_llm(model, base_url, timeout=timeout, max_tokens=max_tokens)
	return SQL_PROMPT | llm | StrOutputParser()


def build_general_chain(model: str, base_url: str, timeout: int = 120, max_tokens: int = 1024):
	"""Construit la chaîne LangChain pour réponses générales (hors SQL)."""
	llm = _get_llm(model, base_url, timeout=timeout, max_tokens=max_tokens)
	return GENERAL_PROMPT | llm | StrOutputParser()


def invoke_sql_chain(question: str, matricule: str, context: dict, model: str, base_url: str) -> str:
	"""
	Invoque la chaîne de génération SQL.
	context doit contenir: schema_description, prestations_text, keyword_hint, year_hint,
	col_matricule, col_date, col_montant, col_type.
	"""
	chain = build_sql_chain(model, base_url)
	inputs = {
		"question": question,
		"matricule": matricule,
		"schema_description": context.get("schema_description", ""),
		"prestations_text": context.get("prestations_text", ""),
		"keyword_hint": context.get("keyword_hint", ""),
		"year_hint": context.get("year_hint", ""),
		"col_matricule": context.get("col_matricule", "matricule_patient"),
		"col_date": context.get("col_date", "date_comptable"),
		"col_montant": context.get("col_montant", "montant_rembourse"),
		"col_type": context.get("col_type", "prestations"),
	}
	return chain.invoke(inputs)


def invoke_general_chain(question: str, model: str, base_url: str) -> str:
	"""Invoque la chaîne pour une question générale (réponse en français)."""
	chain = build_general_chain(model, base_url)
	return chain.invoke({"question": question})
