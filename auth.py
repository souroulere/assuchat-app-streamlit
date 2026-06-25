"""Module d'authentification"""
import streamlit as st
import psycopg2
from psycopg2 import sql
from db import engine


def authenticate_user(matricule: str, password: str) -> tuple:
	"""Authentification via PostgreSQL avec cryptage et récupération des infos utilisateur"""
	conn = None
	cursor = None
	try:
		# Connexion via la configuration centralisée de db.py
		conn = engine.raw_connection()
		cursor = conn.cursor()
		
		# Requête principale: récupère aussi numero_police et college
		query = sql.SQL("""
			SELECT c.id_compte_assure, a.nom_assure, a.prenom_assure, c.numero_police, c.college
			FROM comptes_assures c
			JOIN assures a ON c.id_compte_assure = a.matricule_assure
			WHERE c.id_compte_assure = %s
			AND c.passe_compte_assure = crypt(%s, c.passe_compte_assure)
		""")
		try:
			cursor.execute(query, (matricule, password))
		except psycopg2.Error:
			# Fallback si les colonnes numero_police / college ne sont pas présentes
			fallback_query = sql.SQL("""
				SELECT c.id_compte_assure, a.nom_assure, a.prenom_assure, c.numero_police, c.college
				FROM comptes_assures c
				JOIN assures a ON c.id_compte_assure = a.matricule_assure
				WHERE c.id_compte_assure = %s
				AND c.passe_compte_assure = crypt(%s, c.passe_compte_assure)
			""")
			cursor.execute(fallback_query, (matricule, password))
		result = cursor.fetchone()
		
		if result:
			if len(result) >= 5:
				return True, result[0], result[1], result[2], result[3], result[4]
			return True, result[0], result[1], result[2], None, None
		else:
			return False, None, None, None, None, None
		
	except psycopg2.Error as e:
		st.error(f"Erreur de connexion à la base de données: {e}")
		return False, None, None, None, None, None
	except Exception as e:
		st.error(f"Erreur d'authentification: {e}")
		return False, None, None, None, None, None
	finally:
		if cursor is not None:
			cursor.close()
		if conn is not None:
			conn.close()


def login_page():
	"""Page de connexion"""
	st.set_page_config(page_title="Connexion - AssuChat", page_icon="🔐")
	st.title("🔐 Connexion")
	
	st.markdown("Veuillez vous connecter pour accéder a AssuChat")
	
	with st.form("login_form"):
		matricule = st.text_input("Matricule de l'assuré", placeholder="Entrez votre matricule")
		password = st.text_input("Mot de passe", type="password", placeholder="Entrez votre mot de passe")
		submit_button = st.form_submit_button("Se connecter")
		
		if submit_button:
			authenticated, matricule, nom, prenom, numero_police, college = authenticate_user(matricule, password)
			if authenticated:
				st.session_state.authenticated = True
				st.session_state.matricule = matricule
				st.session_state.nom = nom
				st.session_state.prenom = prenom
				st.session_state.numero_police = numero_police
				st.session_state.college = college
				st.rerun()
			else:
				st.error("Matricule ou mot de passe incorrect")