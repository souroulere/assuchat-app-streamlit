from assistant_sql import ask
print("Assistant Base de Données prêt.")
while True:
    question = input("\nQuestion : ")
    if question == "exit":
        break
    response = ask(question)
    print("\nRéponse :")
    if response is None:
        print("(aucune requête SQL générée)")
    elif isinstance(response, dict) and "reponse" in response:
        print(response["reponse"])
        if response.get("donnees"):
            print("\nDonnées brutes :", response["donnees"])
    else:
        print(response)