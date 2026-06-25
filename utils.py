"""Module de fonctions utilitaires"""
import re


def extract_sql_from_response(raw_response: str) -> str:
	"""Extrait la requête SQL de la réponse du LLM"""
	text = raw_response.strip()
	if not text:
		return text
	
	# Chercher dans les blocs de code
	if "```" in text:
		segments = text.split("```")
		for segment in segments:
			candidate = segment.strip()
			# Enlever le préfixe "sql" si présent
			if candidate.lower().startswith('sql'):
				candidate = candidate[3:].strip()
			if candidate.lower().startswith('select'):
				return candidate
		# Si pas trouvé, prendre le premier segment qui contient SELECT
		for segment in segments:
			if 'select' in segment.lower():
				candidate = segment.strip()
				if candidate.lower().startswith('sql'):
					candidate = candidate[3:].strip()
				return candidate
	
	# Chercher directement SELECT dans le texte
	lines = text.split('\n')
	sql_lines = []
	in_sql = False
	# Mots-clés SQL valides
	sql_keywords = ['select', 'from', 'where', 'and', 'or', 'order', 'group', 'having', 'limit', 'join', 'inner', 'left', 'right', 'on', 'as', 'sum', 'count', 'avg', 'max', 'min', 'extract', 'cast', 'desc', 'asc', 'by', 'distinct']
	# Phrases françaises à éviter
	french_phrases = ['ne pas', 'pas filtrer', 'filtrer par', 'pour les', 'utiliser', 'génère', 'requête', 'voici', 'cette requête', 'la requête']
	
	for line in lines:
		line_lower = line.strip().lower()
		# Détecter le début du SQL
		if line_lower.startswith('select') or in_sql:
			# Vérifier si la ligne contient du texte français évident (sans mots SQL)
			has_sql_keyword = any(keyword in line_lower for keyword in sql_keywords)
			has_french = any(phrase in line_lower for phrase in french_phrases)
			
			# Si c'est du français pur sans SQL, arrêter
			if has_french and not has_sql_keyword and in_sql:
				break
			
			if line_lower.startswith('select') or has_sql_keyword:
				in_sql = True
				sql_lines.append(line)
				# Arrêter si on trouve un point-virgule ou si la ligne semble complète
				if line.strip().endswith(';') or (in_sql and len(sql_lines) > 8):
					break
			elif in_sql and line.strip() and not has_french:
				# Continuer si c'est une ligne non vide sans français évident
				sql_lines.append(line)
	
	if sql_lines:
		result = '\n'.join(sql_lines).strip()
		# Nettoyer les phrases françaises qui pourraient rester
		for phrase in french_phrases:
			# Supprimer les lignes qui contiennent uniquement du français
			result_lines = result.split('\n')
			cleaned_lines = []
			for rline in result_lines:
				rline_lower = rline.lower().strip()
				has_sql = any(keyword in rline_lower for keyword in sql_keywords)
				has_french_only = any(phrase in rline_lower for phrase in french_phrases) and not has_sql
				if not has_french_only:
					cleaned_lines.append(rline)
			result = '\n'.join(cleaned_lines).strip()
		return result
	
	# Si rien trouvé, retourner le texte original
	return text





