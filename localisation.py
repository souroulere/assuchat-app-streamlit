import streamlit as st
from streamlit_js_eval import get_geolocation

st.title("Localisation Automatique")

# 1. Récupération des données de géolocalisation
# Note : Le navigateur demandera l'autorisation à l'utilisateur
loc = get_geolocation()

# Initialisation des valeurs par défaut
default_lat = 0.0
default_lon = 0.0

if loc:
    default_lat = loc['coords']['latitude']
    default_lon = loc['coords']['longitude']
    st.success(f"Position récupérée : {default_lat}, {default_lon}")

# 2. Passage des coordonnées aux champs de saisie Streamlit
lat = st.number_input("Latitude", value=default_lat, format="%.6f")
lon = st.number_input("Longitude", value=default_lon, format="%.6f")

st.write(f"Coordonnées finales : {lat}, {lon}")
