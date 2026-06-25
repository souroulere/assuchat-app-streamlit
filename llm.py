"""Module de gestion du LLM Ollama"""
import requests


def check_ollama_status(base_url: str = "http://localhost:11434") -> dict:
	"""Vérifie l'état d'Ollama et retourne un diagnostic"""
	status = {
		"accessible": False,
		"models": [],
		"error": None
	}
	try:
		resp = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=5)
		resp.raise_for_status()
		data = resp.json()
		status["accessible"] = True
		status["models"] = [m.get("name", "") for m in data.get("models", [])]
	except requests.exceptions.ConnectionError:
		status["error"] = "Ollama n'est pas accessible. Vérifiez que 'ollama serve' est lancé."
	except Exception as e:
		status["error"] = f"Erreur: {str(e)}"
	return status


def get_ollama_response(chat_messages, model: str, base_url: str, timeout: int = 300, max_tokens: int = 2048) -> str:
	"""Appel Ollama avec paramètres optimisés pour des réponses complètes en français"""
	# Ajouter un message système pour forcer les réponses en français
	system_message = {"role": "system", "content": "Tu es un assistant utile. Tu dois TOUJOURS répondre UNIQUEMENT en français. Toutes tes réponses doivent être en français, sans exception."}
	messages_with_system = [system_message] + chat_messages

	payload = {
		"model": model,
		"messages": messages_with_system,
		"stream": False,
		"options": {
			"temperature": 0.7,
			"num_predict": max_tokens,
			"top_p": 0.9,
			"top_k": 40,
		}
	}
	try:
		resp = requests.post(f"{base_url.rstrip('/')}/api/chat", json=payload, timeout=timeout)
		resp.raise_for_status()
		data = resp.json()
		message = data.get("message", {})
		content = message.get("content")
		if not content:
			raise RuntimeError("Réponse Ollama vide ou inattendue.")
		return content.strip()
	except requests.exceptions.ConnectionError:
		raise RuntimeError("Impossible de se connecter à Ollama. Vérifiez que 'ollama serve' tourne sur http://localhost:11434.")
	except requests.exceptions.Timeout:
		raise RuntimeError(f"Ollama: délai dépassé ({timeout}s). Le modèle '{model}' est trop lent. Essayez: mistral, llama3.2:1b, phi3:mini, tinyllama, ou qwen2.5:0.5b")
	except requests.HTTPError as http_err:
		try:
			err_json = resp.json()
			msg = err_json.get("error") or err_json
		except Exception:
			msg = str(http_err)
		raise RuntimeError(f"Ollama HTTP {resp.status_code}: {msg}")