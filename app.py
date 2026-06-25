"""Application Streamlit principale - Chatbot + Centre de soin le plus proche"""
import math
import pandas as pd
import streamlit as st
from streamlit_js_eval import get_geolocation
from auth import login_page
from chatbot import analyze_and_respond
from llm import check_ollama_status
from database import get_all_centres


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
	"""Distance en mètres entre deux points GPS (formule de Haversine)."""
	R = 6371000.0  # rayon moyen de la Terre en mètres
	phi1 = math.radians(lat1)
	phi2 = math.radians(lat2)
	dphi = math.radians(lat2 - lat1)
	dlambda = math.radians(lon2 - lon1)
	a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
	# Garde-fou contre les erreurs d'arrondi flottant (a doit rester dans [0, 1]).
	a = max(0.0, min(1.0, a))
	c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
	return R * c


def main() -> None:
	st.set_page_config(page_title="AssuChat", page_icon="💬")

	if not st.session_state.get("authenticated", False):
		login_page()
		return

	st.title("AssuChat")

	nom = st.session_state.get('nom', '')
	prenom = st.session_state.get('prenom', '')
	matricule = st.session_state.get('matricule', 'N/A')
	numero_police = st.session_state.get('numero_police')
	college = st.session_state.get('college')

	st.sidebar.markdown("*Utilisateur connecté:*")
	st.sidebar.markdown(f"👤 {prenom} {nom}")
	st.sidebar.markdown(f"🆔 Matricule: {matricule}")
	st.sidebar.markdown(f"📄 N° police: {numero_police if numero_police else 'N/A'}")
	st.sidebar.markdown(f"🏫 Collège: {college if college else 'N/A'}")

	if st.sidebar.button("Se déconnecter"):
		st.session_state.authenticated = False
		st.session_state.matricule = None
		st.session_state.nom = None
		st.session_state.prenom = None
		st.rerun()

	with st.sidebar:
		st.subheader("Paramètres")
		provider = "Ollama"
		ollama_base = st.text_input("Ollama base URL", value="http://localhost:11434")
		model = st.text_input("Modèle", value="mistral", help="Exemples: mistral, llama3.2:1b, phi3:mini, tinyllama, qwen2.5:0.5b")
		with st.spinner("Vérification d'Ollama..."):
			ollama_status = check_ollama_status(ollama_base)
		if ollama_status["accessible"]:
			st.success("✅ Ollama accessible")
			if ollama_status["models"]:
				st.info(f"📦 Modèles: {', '.join(ollama_status['models'][:3])}")
				if model not in ollama_status["models"]:
					st.warning(f"⚠️ Utilisez: ⁠ ollama pull {model} ⁠")
		else:
			st.error(f"❌ {ollama_status['error']}")

	if st.session_state.get("geo_just_set", False):
		st.success("✅ Position enregistrée. Les champs latitude et longitude ont été remplis (onglet Centre de soin).")
		st.session_state.geo_just_set = False

	tab_chatbot, tab_centre = st.tabs(["💬 Chatbot", "🏥 Centre de soin le plus proche"])

	# ----- Onglet Chatbot -----
	with tab_chatbot:
		if "messages" not in st.session_state:
			st.session_state.messages = []

		for message in st.session_state.messages:
			with st.chat_message(message["role"]):
				st.markdown(message["content"])

		user_input = st.chat_input("Votre message")

		if user_input:
			st.session_state.messages.append({"role": "user", "content": user_input})
			with st.chat_message("user"):
				st.markdown(user_input)
			with st.chat_message("assistant"):
				with st.spinner("Réflexion en cours..."):
					try:
						assistant_reply = analyze_and_respond(
							user_question=user_input,
							matricule=matricule,
							provider=provider,
							model=model,
							base_url=ollama_base if provider == "Ollama" else None,
						)
						if not assistant_reply or assistant_reply.strip() == "":
							assistant_reply = "Désolé, je n'ai pas pu générer de réponse. Pouvez-vous reformuler ?"
					except Exception as e:
						assistant_reply = f"Erreur: {e}"
				st.session_state.messages.append({"role": "assistant", "content": assistant_reply})
				st.markdown(assistant_reply)

		if st.sidebar.button("Effacer la conversation"):
			st.session_state.messages = []
			st.rerun()

	# ----- Onglet Centre de soin le plus proche -----
	with tab_centre:
		# Récupérer lat/lon depuis l'URL (après autorisation géoloc)
		try:
			q = getattr(st, "query_params", None)
			if q is not None and hasattr(q, "get"):
				url_lat, url_lon = q.get("lat"), q.get("lon")
				if url_lat is not None and url_lon is not None:
					if isinstance(url_lat, (list, tuple)):
						url_lat = url_lat[0] if url_lat else None
					if isinstance(url_lon, (list, tuple)):
						url_lon = url_lon[0] if url_lon else None
					if url_lat is not None and url_lon is not None:
						try:
							lat_val = float(str(url_lat).strip())
							lon_val = float(str(url_lon).strip())
							if -90 <= lat_val <= 90 and -180 <= lon_val <= 180:
								st.session_state.centre_lat = lat_val
								st.session_state.centre_lon = lon_val
								st.session_state.geo_just_set = True
								st.session_state.sync_geo_inputs = True
								st.session_state.geo_auto_requested = False
								if hasattr(q, "clear"):
									q.clear()
								st.rerun()
						except (TypeError, ValueError):
							pass
		except Exception:
			pass

		st.subheader("Centre de soin partenaire le plus proche")
		st.markdown(
			"Sélectionnez votre *position géographique actuelle* (précision de l’ordre de quelques mètres possible avec la géolocalisation). "
			"Le système affiche le *centre de soin partenaire* le plus proche parmi ceux ayant des coordonnées valides."
		)

		centres = get_all_centres()
		if not centres:
			st.error("Aucun centre de soin avec coordonnées valides trouvé (table ⁠ centre ⁠).")
		else:
			if "centre_lat" not in st.session_state:
				st.session_state.centre_lat = 0.0
			if "centre_lon" not in st.session_state:
				st.session_state.centre_lon = 0.0
			if "centre_lat_input" not in st.session_state:
				st.session_state.centre_lat_input = ""
			if "centre_lon_input" not in st.session_state:
				st.session_state.centre_lon_input = ""

			# Version simple: récupération directe de la géolocalisation dans l'onglet.
			loc = get_geolocation()
			if isinstance(loc, dict):
				geo_error = loc.get("error")
				if isinstance(geo_error, dict):
					err_msg = geo_error.get("message", "Erreur de géolocalisation inconnue.")
					st.warning(f"Géolocalisation indisponible: {err_msg}")
				coords = loc.get("coords", {})
				lat_geo = coords.get("latitude")
				lon_geo = coords.get("longitude")
				if lat_geo is not None and lon_geo is not None:
					st.session_state.centre_lat = float(lat_geo)
					st.session_state.centre_lon = float(lon_geo)
					st.session_state.centre_lat_input = f"{float(lat_geo):.6f}"
					st.session_state.centre_lon_input = f"{float(lon_geo):.6f}"
					st.success(f"Position récupérée : {st.session_state.centre_lat:.6f}, {st.session_state.centre_lon:.6f}")
			elif st.session_state.centre_lat_input == "" and st.session_state.centre_lon_input == "":
				st.info("En attente de votre localisation navigateur...")

			# Lance la demande de geolocalisation avant l'instanciation des widgets.
			# Cela evite l'erreur Streamlit sur la modification de session_state apres creation.
			with st.form("form_centre"):
				col1, col2 = st.columns(2)
				with col1:
					lat_str = st.text_input(
						"Votre latitude",
						value=st.session_state.centre_lat_input,
						placeholder="ex. 48.856600",
					)
				with col2:
					lon_str = st.text_input(
						"Votre longitude",
						value=st.session_state.centre_lon_input,
						placeholder="ex. 2.352200",
					)
				submitted = st.form_submit_button("Trouver le centre le plus proche")

			should_calculate = False
			calculate_lat = 0.0
			calculate_lon = 0.0

			if submitted:
				if not str(lat_str).strip() or not str(lon_str).strip():
					st.warning("Coordonnées vides: autorisez la localisation ou saisissez latitude/longitude.")
					user_lat = None
					user_lon = None
				else:
					try:
						user_lat = float(str(lat_str).replace(",", ".").strip())
						user_lon = float(str(lon_str).replace(",", ".").strip())
					except ValueError:
						st.warning("Latitude/Longitude invalides.")
						user_lat = None
						user_lon = None
				if user_lat is None or user_lon is None:
					user_lat = user_lon = None
				else:
					st.session_state.centre_lat_input = f"{user_lat:.6f}"
					st.session_state.centre_lon_input = f"{user_lon:.6f}"
				st.session_state.centre_lat = user_lat
				st.session_state.centre_lon = user_lon
				if user_lat is not None and user_lon is not None:
					should_calculate = True
					calculate_lat = user_lat
					calculate_lon = user_lon

			if should_calculate:
				best_centre = None
				best_distance = None
				for lb_centre, lat, lon in centres:
					try:
						lat_f, lon_f = float(lat), float(lon)
					except (TypeError, ValueError):
						continue
					d = haversine_distance_m(calculate_lat, calculate_lon, lat_f, lon_f)
					if best_distance is None or d < best_distance:
						best_distance = d
						best_centre = (lb_centre, lat_f, lon_f)

				if best_centre is None:
					st.error("Impossible de calculer les distances (données invalides).")
				else:
					name, c_lat, c_lon = best_centre
					st.success(
						f"*Centre partenaire le plus proche :* {name}\n\n"
						f"Distance approximative : *{best_distance:.1f} m*."
					)
					st.info(f"*Coordonnées du centre* — Latitude : {c_lat:.6f} | Longitude : {c_lon:.6f}")
					maps_url = (
						f"https://www.google.com/maps/dir/?api=1"
						f"&origin={calculate_lat},{calculate_lon}&destination={c_lat},{c_lon}&travelmode=driving"
					)
					st.markdown(
						f'<a href="{maps_url}" target="_blank" rel="noopener noreferrer" '
						f'style="display:inline-block;margin:8px 0;padding:10px 20px;background:#1982c4;color:white;'
						f'text-decoration:none;border-radius:8px;font-weight:500;">🗺️ Ouvrir l\'itinéraire dans Google Maps</a>',
						unsafe_allow_html=True,
					)
					map_data = pd.DataFrame([
						{"lat": calculate_lat, "lon": calculate_lon},
						{"lat": c_lat, "lon": c_lon},
					])
					st.map(map_data, use_container_width=True)
					st.caption("🔵 Vous | 🔴 Centre le plus proche")

			# Tableau de tous les centres partenaires
			st.subheader("Liste de tous les centres partenaires")
			rows = []
			user_lat_val = st.session_state.get("centre_lat", 0.0) or 0.0
			user_lon_val = st.session_state.get("centre_lon", 0.0) or 0.0
			has_position = user_lat_val != 0 or user_lon_val != 0
			for lb_centre, lat, lon in centres:
				try:
					lat_f, lon_f = float(lat), float(lon)
				except (TypeError, ValueError):
					continue
				row = {"Centre": lb_centre, "Latitude": round(lat_f, 6), "Longitude": round(lon_f, 6)}
				if has_position:
					row["Distance (m)"] = round(haversine_distance_m(user_lat_val, user_lon_val, lat_f, lon_f), 1)
				rows.append(row)
			if rows:
				df_centres = pd.DataFrame(rows)
				if has_position and "Distance (m)" in df_centres.columns:
					df_centres = df_centres.sort_values("Distance (m)")
				st.dataframe(df_centres, use_container_width=True, hide_index=True)
			else:
				st.info("Aucun centre à afficher.")


if __name__ == "__main__":
	main()