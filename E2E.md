# Test navigateur sur une instance Open WebUI

Ce test ouvre Chromium sans interface, avec la session existante du propriétaire. Il crée un chat persistant, sélectionne `personnel.default`, envoie `!aide` et attend « Commandes de Personnel » dans la réponse terminée de l’assistant. Il laisse le chat disponible pour inspection. L’option `--model-turn` envoie ensuite une consigne contenant un marqueur aléatoire, attend la réponse, ferme l’onglet et rouvre le chat pour retrouver le marqueur dans la dernière réponse enregistrée. Ce tour utilise le fournisseur configuré et peut être facturé.

## Exécuter le test

Depuis la racine du connecteur, utiliser un compte Unix ordinaire et une instance Open WebUI 0.14.1 où le Pipe Personnel est actif. Comme pour l’usage normal de Personnel, désactiver les tâches automatiques de modèle si la commande locale doit fonctionner sans solliciter de fournisseur. Sous NixOS, ouvrir un shell équipé de Chromium et de Playwright.

```sh
nix-shell -p chromium 'python3.withPackages (ps: [ ps.playwright ])'
```

Le fichier JSON de session provient de `BrowserContext.storage_state` dans une session Playwright déjà authentifiée sur **la même origine**. Il contient des identifiants de session. Le conserver hors du dépôt, sur la machine de test, dans un répertoire privé. Dans ce shell, remplacer l’origine et le chemin par ceux de l’instance.

```sh
WEBUI_ORIGIN='https://webui.example.org'
SESSION_STATE="$XDG_RUNTIME_DIR/personnel/state.json"
chmod 600 "$SESSION_STATE"
python -B e2e_smoke.py --run --url "$WEBUI_ORIGIN" --state "$SESSION_STATE" \
  --chromium "$(command -v chromium)"
```

Pour tester aussi le fournisseur et la persistance, relancer cette commande avec `--model-turn`. Le délai par attente est de 120 secondes, réglable avec `--timeout 300`. L’origine HTTP est acceptée sur la boucle locale, par exemple pour un tunnel SSH. Le navigateur doit pouvoir vérifier le certificat TLS pour une origine HTTPS.

Si la session authentifiée se trouve déjà dans un contexte Playwright interactif, l’enregistrer depuis ce contexte avec la commande Python ci-dessous. Préparer d’abord le répertoire en mode 700 et positionner un umask de 077 dans le processus qui lance le navigateur. Utiliser un chemin neuf pour cet enregistrement.

```python
context.storage_state(path=session_path)
```

Le test vérifie que le JSON appartient au compte Unix courant et que lui seul y a accès. Il charge uniquement les cookies applicables au domaine et le stockage de l’origine WebUI. Il bloque les requêtes HTTP vers d’autres origines. Il n’enregistre ni trace, ni capture, ni contenu de conversation. En cas d’échec, il affiche seulement la phase concernée. Un échec de sélection peut indiquer une session expirée, un modèle indisponible ou un nom d’affichage personnalisé. Pour un échec au démarrage, vérifier la présence du binaire Chromium et la disponibilité de son bac à sable pour le compte Unix utilisé.

## Points d’ancrage vérifiés en 0.14.1

| Élément | Source |
| --- | --- |
| Sélection par `?models=personnel.default`, URL persistante `/c/{id}` | [Chat.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte) |
| Modèle actif, bouton `#model-selector-model-button` | [ModelSelector.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/ModelSelector.svelte), [Selector.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/ModelSelector/Selector.svelte) |
| Zone de saisie `#chat-input`, bouton `#send-message-button` | [MessageInput.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/MessageInput.svelte), [RichTextInput.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/common/RichTextInput.svelte) |
| Corps de réponse `#response-content-container`, bouton `.copy-response-button` présent lorsque la réponse est terminée | [ResponseMessage.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Messages/ResponseMessage.svelte) |
