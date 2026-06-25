# Architecture RAG Text-to-SQL (LlamaIndex)

## Vue d’ensemble

Le projet utilise une **architecture RAG (Retrieval-Augmented Generation) pour le Text-to-SQL** avec **LlamaIndex** pour la partie génération de requêtes SQL à partir de questions en langage naturel.

## Flux

```
Question utilisateur (ex. "Quel est mon total de dépenses en 2024 ?")
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│  RAG Text-to-SQL (rag_text_to_sql.py)                           │
│  • Retrieval : schéma de dm_depenses (et règles métier)          │
│  • Augmentation : prompt = schéma + question + matricule         │
│  • Generation : LLM Ollama (LlamaIndex) → requête SQL            │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│  Validation / Exécution (database.py)                            │
│  • dm_depenses_validate_and_execute() : sécurité (dm_depenses    │
│    uniquement, pas de JOIN, pas de filtre statut)                │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
  Réponse formatée (chatbot.py)
```

## Fichiers

| Fichier | Rôle |
|--------|------|
| **rag_text_to_sql.py** | Module RAG Text-to-SQL : SQLDatabase (schéma), NLSQLTableQueryEngine ou RAG manuel (schéma + prompt + Ollama), génération SQL. |
| **chatbot.py** | Utilise `rag_text_to_sql.generate_sql()` en priorité pour les questions sur les données ; fallback LangChain si LlamaIndex absent. |
| **database.py** | Connexion BDD, schéma, validation et exécution des requêtes (dm_depenses uniquement). |
| **langchain_chatbot.py** | Réponses générales (hors SQL) et fallback génération SQL. |

## Dépendances

- **llama-index-core** : SQLDatabase, NLSQLTableQueryEngine, Settings.
- **llama-index-llms-ollama** : LLM Ollama pour la génération.
- **sqlalchemy** : Connexion PostgreSQL pour SQLDatabase.

Installation :

```bash
pip install llama-index-core llama-index-llms-ollama sqlalchemy
```

## Sécurité

- Seule la table **dm_depenses** est exposée au moteur SQL.
- Toute requête générée est validée par **dm_depenses_validate_and_execute** (pas de JOIN, pas de filtre sur `statut`, structure contrôlée).
- Le **matricule** est injecté dans le contexte pour limiter les données au patient connecté.
