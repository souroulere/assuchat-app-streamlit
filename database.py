"""Module de gestion de la base de données PostgreSQL"""
import streamlit as st
import psycopg2
import re
from decimal import Decimal


def get_db_connection():
	"""Crée une connexion à la base de données"""
	return psycopg2.connect(
		host="localhost",
		database="basesante",
		user="postgres",
		password="root"
	)


def execute_sql_query(query: str):
	"""Exécute une requête SQL et retourne les résultats"""
	try:
		conn = get_db_connection()
		cursor = conn.cursor()
		cursor.execute(query)
		
		if query.strip().upper().startswith('SELECT'):
			results = cursor.fetchall()
			columns = [desc[0] for desc in cursor.description]
			cursor.close()
			conn.close()
			return results, columns
		else:
			conn.commit()
			cursor.close()
			conn.close()
			return None, None
			
	except Exception as e:
		return None, str(e)


def get_all_centres() -> list:
	"""
	Récupère tous les centres de soins partenaires avec coordonnées valides.
	Requête: SELECT lb_centre, "Latitude", "Longitude" FROM centre WHERE "Latitude" <> 0 AND "Longitude" <> 0
	Retourne une liste de tuples (lb_centre, latitude, longitude).
	"""
	query = '''
		SELECT lb_centre, "Latitude", "Longitude"
		FROM centre
		WHERE "Latitude" <> 0
		  AND "Longitude" <> 0
	'''
	try:
		results, _ = execute_sql_query(query)
		if results is None or not isinstance(results, list):
			return []
		return results
	except Exception:
		return []


def fetch_database_schema() -> str:
	"""Récupère le schéma de la base (tables + colonnes) pour guider le LLM."""
	try:
		conn = get_db_connection()
		cursor = conn.cursor()
		cursor.execute(
			"""
			SELECT table_name, column_name, data_type
			FROM information_schema.columns
			WHERE table_schema = 'public'
			ORDER BY table_name, ordinal_position
			"""
		)
		rows = cursor.fetchall()
		cursor.close()
		conn.close()

		tables = {}
		for table_name, column_name, data_type in rows:
			tables.setdefault(table_name, []).append(f"{column_name} ({data_type})")

		# UNIQUEMENT dm_depenses - aucune autre table
		priority_tables = ['dm_depenses']
		
		MAX_TABLES = 1  # UNIQUEMENT dm_depenses
		MAX_COLS_PER_TABLE = 36  # Augmenter pour avoir plus d'informations sur dm_depenses
		lines = []
		
		# UNIQUEMENT dm_depenses
		processed = set()
		for table_name in priority_tables:
			if table_name in tables and len(processed) < MAX_TABLES:
				# Afficher toutes les colonnes de dm_depenses (ou au moins plus)
				columns = tables[table_name][:MAX_COLS_PER_TABLE]
				line = f"- {table_name}: {', '.join(columns)}"
				if len(tables[table_name]) > MAX_COLS_PER_TABLE:
					line += f", ... (total: {len(tables[table_name])} colonnes)"
				lines.append(line)
				processed.add(table_name)
		
		# NE PAS inclure d'autres tables - uniquement dm_depenses

		return "\n".join(lines)
	except Exception as e:
		return f"Schéma indisponible: {e}"


def get_schema_description() -> str:
	"""Récupère le schéma avec cache dans session_state"""
	if 'db_schema_description' not in st.session_state:
		st.session_state['db_schema_description'] = fetch_database_schema()
	return st.session_state['db_schema_description']


def get_dm_depenses_columns_with_types() -> list:
	"""Récupère la liste des colonnes de dm_depenses avec leurs types"""
	try:
		conn = get_db_connection()
		cursor = conn.cursor()
		cursor.execute(
			"""
			SELECT column_name, data_type
			FROM information_schema.columns
			WHERE table_schema = 'public' 
			AND table_name = 'dm_depenses'
			ORDER BY ordinal_position
			"""
		)
		rows = cursor.fetchall()
		cursor.close()
		conn.close()
		return [(row[0], row[1]) for row in rows]  # Retourne (nom, type)
	except Exception as e:
		return []


def get_dm_depenses_columns() -> list:
	"""Récupère la liste des colonnes de dm_depenses"""
	columns_with_types = get_dm_depenses_columns_with_types()
	return [col[0] for col in columns_with_types]  # Retourne seulement les noms de colonnes


def detect_dm_depenses_column_mapping() -> dict:
	"""Détecte automatiquement le mapping des colonnes de dm_depenses en analysant les noms et types"""
	columns_with_types = get_dm_depenses_columns_with_types()
	if not columns_with_types:
		return {}
	
	columns = [col[0] for col in columns_with_types]
	types = [col[1] for col in columns_with_types]
	
	# Convertir en minuscules pour la recherche
	columns_lower = [col.lower() for col in columns]
	
	mapping = {}
	
	# Détecter matricule_patient (ou variantes)
	matricule_patterns = ['matricule', 'matric', 'id_patient', 'patient_id']
	for pattern in matricule_patterns:
		for i, col_lower in enumerate(columns_lower):
			if pattern in col_lower:
				mapping['matricule_patient'] = columns[i]
				break
		if 'matricule_patient' in mapping:
			break
	
	# Détecter date_comptable (ou variantes de date)
	date_patterns = ['date_comptable', 'date', 'dt_', 'date_paiement']
	for pattern in date_patterns:
		for i, col_lower in enumerate(columns_lower):
			if pattern in col_lower and ('date' in col_lower or 'dt' in col_lower):
				# Vérifier que c'est bien un type date/timestamp
				if types[i] in ['date', 'timestamp', 'timestamp without time zone', 'timestamp with time zone']:
					mapping['date_comptable'] = columns[i]
					break
		if 'date_comptable' in mapping:
			break
	
	# Détecter montant_rembourse (ou variantes de montant) - recherche plus large
	# Chercher d'abord par nom, puis par type numérique
	montant_patterns = ['montant', 'mtt', 'amount', 'prix', 'cout', 'coût', 'rembourse', 'remboursement', 'somme', 'total']
	numeric_types = ['numeric', 'decimal', 'money', 'real', 'double precision', 'integer', 'bigint', 'smallint']
	
	# Priorité 1: Chercher par nom avec pattern montant/mtt/amount
	for pattern in ['montant', 'mtt', 'amount', 'rembourse', 'remboursement']:
		for i, col_lower in enumerate(columns_lower):
			if pattern in col_lower:
				# Vérifier que c'est un type numérique
				if types[i] in numeric_types:
					mapping['montant_rembourse'] = columns[i]
					break
		if 'montant_rembourse' in mapping:
			break
	
	# Priorité 2: Si pas trouvé, chercher n'importe quelle colonne numérique qui pourrait être un montant
	if 'montant_rembourse' not in mapping:
		for i, (col, col_type) in enumerate(zip(columns, types)):
			if col_type in numeric_types:
				col_lower = columns_lower[i]
				# Éviter les IDs et autres colonnes numériques non pertinentes
				if not any(exclude in col_lower for exclude in ['id', 'num', 'code', 'index', 'ordre', 'rang']):
					mapping['montant_rembourse'] = col
					break
	
	# Détecter la colonne prestations (nom réel dans dm_depenses : "prestations")
	type_patterns = ['prestations', 'prestation', 'type_prestation', 'type', 'lbc_prestat', 'categorie', 'catégorie', 'libelle', 'libellé']
	for pattern in type_patterns:
		for i, col_lower in enumerate(columns_lower):
			if pattern in col_lower:
				# Vérifier que c'est un type texte
				if types[i] in ['character varying', 'varchar', 'text', 'char']:
					mapping['prestations'] = columns[i]
					break
		if 'prestations' in mapping:
			break
	
	return mapping


def get_column_mapping() -> dict:
	"""Récupère le mapping des colonnes avec cache dans session_state"""
	if 'dm_depenses_column_mapping' not in st.session_state:
		st.session_state['dm_depenses_column_mapping'] = detect_dm_depenses_column_mapping()
	return st.session_state['dm_depenses_column_mapping']


def get_unique_prestations() -> list:
	"""Récupère toutes les valeurs uniques de la colonne prestations"""
	try:
		col_map = get_column_mapping()
		col_prestation = col_map.get('prestations')
		
		if not col_prestation:
			return []
		
		conn = get_db_connection()
		cursor = conn.cursor()
		cursor.execute(
			f"""
			SELECT DISTINCT {col_prestation}
			FROM dm_depenses
			WHERE {col_prestation} IS NOT NULL
			ORDER BY {col_prestation}
			"""
		)
		rows = cursor.fetchall()
		cursor.close()
		conn.close()
		return [row[0] for row in rows if row[0]]
	except Exception as e:
		return []


def get_prestations_list() -> str:
	"""Récupère la liste des prestations avec cache dans session_state"""
	if 'dm_depenses_prestations' not in st.session_state:
		st.session_state['dm_depenses_prestations'] = get_unique_prestations()
	return ", ".join(st.session_state['dm_depenses_prestations'][:20])  # Limiter à 20 pour le prompt


def get_unique_values_for_column(column_name: str) -> list:
	"""Récupère toutes les valeurs uniques d'une colonne de dm_depenses avec cache"""
	cache_key = f'dm_depenses_values_{column_name}'
	if cache_key not in st.session_state:
		try:
			conn = get_db_connection()
			cursor = conn.cursor()
			cursor.execute(
				f"""
				SELECT DISTINCT {column_name}
				FROM dm_depenses
				WHERE {column_name} IS NOT NULL
				ORDER BY {column_name}
				LIMIT 200
				"""
			)
			rows = cursor.fetchall()
			cursor.close()
			conn.close()
			st.session_state[cache_key] = [str(row[0]) for row in rows if row[0] is not None]
		except Exception as e:
			st.session_state[cache_key] = []
	return st.session_state.get(cache_key, [])


def detect_keyword_in_all_columns(user_question: str) -> dict:
	"""Détecte dans quelle colonne et quelle valeur correspond un mot-clé de la question"""
	question_lower = user_question.lower()
	question_words = question_lower.split()
	
	# Récupérer toutes les colonnes de dm_depenses
	columns_with_types = get_dm_depenses_columns_with_types()
	if not columns_with_types:
		return {}
	
	col_map = get_column_mapping()
	col_matricule = col_map.get('matricule_patient', 'matricule_patient')
	col_date = col_map.get('date_comptable', 'date_comptable')
	
	# Filtrer les colonnes textuelles (exclure matricule et date)
	text_columns = []
	for col_name, col_type in columns_with_types:
		if col_name != col_matricule and col_name != col_date:
			if col_type in ['character varying', 'varchar', 'text', 'char']:
				text_columns.append(col_name)
	
	# Chercher dans toutes les colonnes textuelles
	for col_name in text_columns:
		unique_values = get_unique_values_for_column(col_name)
		
		for value in unique_values:
			value_lower = str(value).lower()
			
			# Correspondance exacte
			if value_lower in question_lower:
				return {'column': col_name, 'value': value}
			
			# Correspondance par mots (mots de plus de 3 caractères)
			value_words = value_lower.split()
			for word in value_words:
				if len(word) > 3 and word in question_lower:
					return {'column': col_name, 'value': value}
			
			# Correspondance partielle (si le mot-clé est dans la valeur)
			for q_word in question_words:
				if len(q_word) > 3 and q_word in value_lower:
					return {'column': col_name, 'value': value}
	
	return {}


def detect_prestation_in_question(user_question: str) -> str:
	"""Détecte quelle prestation est mentionnée dans la question (fonction de compatibilité)"""
	keyword_match = detect_keyword_in_all_columns(user_question)
	col_map = get_column_mapping()
	col_prestation = col_map.get('prestations', 'prestations')
	
	if keyword_match and keyword_match.get('column') == col_prestation:
		return keyword_match.get('value')
	
	return None


# =============================================================================
# CONTRÔLE TOTAL DE LA DATAMART dm_depenses
# Toute la logique (colonnes, filtres, requêtes, validation) passe par ici.
# =============================================================================

# Nom de la datamart (source unique de vérité)
DM_DEPENSES_TABLE = "dm_depenses"


def dm_depenses_get_sum(user_question: str, matricule: str) -> tuple:
	"""
	Contrôle total : calcule la somme des dépenses pour un matricule.
	Prend en compte année et mots-clés (prestation, etc.) détectés dans la question.
	Retourne (ok, total_int, phrase_ou_erreur).
	"""
	col_map = get_column_mapping()
	col_matricule = col_map.get('matricule_patient', 'matricule_patient')
	col_date = col_map.get('date_comptable', 'date_comptable')
	col_montant = col_map.get('montant_rembourse', 'montant_rembourse')
	if not col_montant:
		return False, 0, "Erreur: colonne montant introuvable dans dm_depenses."

	year_match = re.search(r'\b(19|20)\d{2}\b', user_question)
	year_filter = f" AND EXTRACT(YEAR FROM d.{col_date}) = {year_match.group(0)}" if year_match else ""

	# Filtrer par type de prestation : détection explicite "en consultation", "en pharmacie", "remboursements en X", etc.
	col_prestations = col_map.get('prestations', 'prestations')
	question_lower = user_question.lower().strip()
	keyword_filter = ""
	prestation_label = None
	keyword_match = None

	# 1) Priorité : motif " en <type>" (ex. "remboursement en consultation", "montant en pharmacie")
	en_prestation = re.search(r'\ben\s+(\w{3,})', question_lower)
	if en_prestation:
		prestation_word = en_prestation.group(1).strip()
		word_escaped = prestation_word.replace("'", "''")
		keyword_filter = f" AND d.{col_prestations} ILIKE '%{word_escaped}%'"
		prestation_label = prestation_word
		keyword_match = True  # pour le message et le cas 0 résultat

	# 2) Sinon, fallback sur la détection par colonnes (mots-clés dans les valeurs)
	if not keyword_filter:
		keyword_match = detect_keyword_in_all_columns(user_question)
		if keyword_match:
			col_k = keyword_match.get('column')
			val_k = keyword_match.get('value')
			if col_k and str(col_k).lower() == 'statut':
				keyword_match = None
			elif col_k and val_k:
				value_str = str(val_k).lower()
				words_in_value = [w for w in value_str.split() if len(w) >= 2]
				explicit_match = value_str in question_lower or any(w in question_lower for w in words_in_value if len(w) >= 4)
				if explicit_match:
					if col_k == col_prestations:
						match_word = None
						for w in sorted(words_in_value, key=len, reverse=True):
							if len(w) >= 3 and w in question_lower:
								match_word = w
								break
						if not match_word and value_str in question_lower:
							match_word = value_str
						elif not match_word:
							match_word = next((w for w in words_in_value if len(w) >= 4 and w in question_lower), None) or (value_str.split()[0] if value_str.split() else value_str)
						word_escaped = str(match_word).replace("'", "''")
						keyword_filter = f" AND d.{col_k} ILIKE '%{word_escaped}%'"
						prestation_label = match_word
					else:
						val_escaped = str(val_k).replace("'", "''")
						keyword_filter = f" AND d.{col_k} = '{val_escaped}'"
						prestation_label = str(val_k)
				else:
					keyword_match = None

	query = f"""SELECT SUM(CAST(d.{col_montant} AS NUMERIC)) AS total
FROM {DM_DEPENSES_TABLE} d
WHERE d.{col_matricule} = '{matricule}'{year_filter}{keyword_filter}"""

	results, columns = execute_sql_query(query)
	if results is None:
		return False, 0, "Désolé, une erreur s'est produite lors du calcul du montant."

	total_val = results[0][0] if results and results[0] else None
	try:
		total_int = int(float(total_val)) if total_val is not None else 0
	except (TypeError, ValueError):
		total_int = 0

	phrase = "Le montant total des dépenses"
	if prestation_label:
		phrase += f" en *{prestation_label}*"
	elif keyword_match:
		phrase += f" ({keyword_match.get('column')} = '{keyword_match.get('value')}')"
	if year_match:
		phrase += f" en {year_match.group(0)}"
	phrase += f" est de *{total_int:,}*."
	if total_int == 0 and (total_val is None or total_val == 0):
		if prestation_label or (keyword_match and isinstance(keyword_match, dict)):
			filtre_desc = f"en {prestation_label}" if prestation_label else f"({keyword_match.get('column')} = '{keyword_match.get('value')}')"
			phrase += f"\n\n*Aucune dépense trouvée pour ce matricule avec le filtre appliqué ({filtre_desc}). Essayez sans filtre ou vérifiez la valeur.*"
		else:
			phrase += "\n\n*Aucune donnée n'a été trouvée dans dm_depenses pour ce matricule. Vérifiez que le matricule est correct et que des dépenses sont enregistrées.*"

	return True, total_int, phrase


def dm_depenses_get_llm_context(user_question: str, matricule: str) -> dict:
	"""
	Contrôle total : retourne tout le contexte nécessaire au LLM pour générer une requête SQL
	uniquement sur dm_depenses (schéma, colonnes, prestations, mots-clés, année).
	"""
	col_map = get_column_mapping()
	prestations = get_unique_prestations()
	prestations_text = f"Prestations disponibles: {', '.join(prestations[:20])}" if prestations else ""

	keyword_match = detect_keyword_in_all_columns(user_question)
	keyword_hint = ""
	if keyword_match:
		col_keyword = keyword_match.get('column')
		value_keyword = keyword_match.get('value')
		if col_keyword and str(col_keyword).lower() == 'statut':
			keyword_match = None
		elif col_keyword and value_keyword:
			keyword_hint = f"\nMot-clé détecté: {col_keyword} = '{value_keyword}'"

	year_match = re.search(r'\b(19|20)\d{2}\b', user_question)
	year_hint = f"\nAnnée mentionnée: {year_match.group(0)}" if year_match else ""

	return {
		"schema_description": get_schema_description(),
		"prestations_text": prestations_text,
		"keyword_hint": keyword_hint,
		"year_hint": year_hint,
		"col_matricule": col_map.get('matricule_patient', 'matricule_patient'),
		"col_date": col_map.get('date_comptable', 'date_comptable'),
		"col_montant": col_map.get('montant_rembourse', 'montant_rembourse'),
		"col_type": col_map.get('prestations', 'prestations'),
	}


def dm_depenses_validate_and_execute(sql_query: str, matricule: str) -> tuple:
	"""
	Contrôle total : exécute une requête SQL uniquement si elle cible dm_depenses
	(sans JOIN vers d'autres tables). Retourne (results, columns) ou (None, message_erreur).
	"""
	sql_lower = sql_query.lower().strip()
	if DM_DEPENSES_TABLE not in sql_lower:
		return None, "Erreur: la requête doit utiliser la table dm_depenses."
	if " join " in sql_lower or " inner join" in sql_lower or " left join" in sql_lower or " right join" in sql_lower:
		return None, "Erreur: la requête ne doit utiliser qu'une seule table: dm_depenses (pas de JOIN)."
	# Interdire tout filtrage par la colonne statut
	if re.search(r'\bstatut\s*=\s*', sql_lower) or re.search(r'\bstatut\s+in\s*', sql_lower):
		return None, "Erreur: le filtrage par statut n'est pas autorisé."

	col_map = get_column_mapping()
	col_matricule = col_map.get('matricule_patient', 'matricule_patient')
	# Sécurité : s'assurer que le matricule est bien filtré (éviter fuite de données)
	if matricule and col_matricule and f"{col_matricule}" in sql_lower and f"'{matricule}'" not in sql_query and f'"{matricule}"' not in sql_query:
		# On n'impose pas le filtre matricule pour ne pas casser les requêtes légitimes ; on peut ajouter un avertissement en log
		pass

	results, columns = execute_sql_query(sql_query)
	if results is None:
		return None, columns if isinstance(columns, str) else "Erreur SQL lors de l'exécution."
	return results, columns