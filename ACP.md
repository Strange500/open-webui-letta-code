# Utiliser un autre moteur avec Personnel

Le profil ACP est facultatif. Il permet de choisir **un autre agent et son fournisseur** sans lancer de programme depuis Open WebUI. Le service externe choisit le modèle, gère ses identifiants et applique ses propres règles. Le connecteur utilise seulement Python 3.11+ et sa bibliothèque standard.

## Avant d’envoyer du texte

1. Préparer un agent de confiance compatible [ACP v1](https://agentclientprotocol.com/protocol/v1/overview), déjà authentifié, avec un répertoire vide dédié `/work` dans son environnement. Désactiver ses outils, extensions, serveurs MCP et accès autonomes. Isoler son compte, ses fichiers et ses sorties réseau. Ne lui donner aucun accès aux secrets WebUI ou Letta.
2. Exposer un socket de flux Unix dans un répertoire dont seul l’administrateur peut modifier le contenu. Donner au seul service WebUI l’accès nécessaire à la connexion. Le client fait confiance au chemin configuré. Il ne vérifie pas l’identité du processus en face.
3. Définir les variables suivantes dans le service Open WebUI, adapter le chemin et le nom, puis redémarrer WebUI.

```ini
PERSONNEL_ACP_SOCKET=/run/personnel-acp/agent.sock
PERSONNEL_ACP_LABEL=Agent de test
```

Par défaut, le profil `personnel.acp` s’ajoute à ceux de Letta. Avec `PERSONNEL_HARNESS=acp`, le seul profil proposé est `personnel.default`, qui utilise alors le socket configuré.

Ouvrir une nouvelle conversation enregistrée, choisir le profil correspondant et envoyer un texte sans pièce jointe. Pour vérifier le suivi, envoyer « Retiens le mot lilas pour cette discussion », puis « Quel était ce mot ? ». Ce test peut consommer le quota du fournisseur. Le nom affiché est une étiquette choisie par l’administrateur. Il ne sélectionne ni ne certifie le modèle.

Chaque tour ouvre une nouvelle session. Le connecteur transmet à nouveau l’historique texte préparé pour cette branche. Le coût peut donc augmenter au fil de la discussion. L’agent et son fournisseur peuvent conserver ces données même après fermeture du socket ou suppression du chat. Ne pas présumer que l’agent partage la mémoire Letta. Si le moteur ou le fournisseur change, changer aussi l’étiquette ou le chemin du socket, puis démarrer un nouveau chat. Le connecteur rattache les chats à ces deux valeurs. Une modification du service derrière un chemin et une étiquette inchangés lui échappe.

Pour revenir aux profils Letta, rétablir les prérequis Letta, retirer `PERSONNEL_HARNESS`, `PERSONNEL_ACP_SOCKET` et `PERSONNEL_ACP_LABEL`, puis redémarrer WebUI.

## Raccorder un agent disponible en entrée et sortie standard

Le [transport personnalisé](https://agentclientprotocol.com/protocol/v1/transports) reprend les messages du transport standard. Une connexion correspond à un tour. Chaque sens transporte des objets JSON-RPC 2.0 en UTF-8 séparés par un saut de ligne. Aucune bannière ni trace de diagnostic sur ce canal.

Exemple de raccordement externe sous Linux avec [systemd.socket](https://man7.org/linux/man-pages/man5/systemd.socket.5.html) et [systemd.exec](https://man7.org/linux/man-pages/man5/systemd.exec.5.html). Ces extraits supposent un groupe dédié `personnel-acp-client` contenant uniquement le compte WebUI, un compte de service distinct `agent-acp` et un lanceur installé par l’administrateur qui assure déjà l’isolation. Ils ne sont pas installés par le connecteur.

```ini
# personnel-acp.socket
[Socket]
ListenStream=/run/personnel-acp/agent.sock
DirectoryMode=0755
SocketGroup=personnel-acp-client
SocketMode=0660
Accept=yes
MaxConnections=2

[Install]
WantedBy=sockets.target
```

```ini
# personnel-acp@.service
[Service]
User=agent-acp
ExecStart=/opt/personnel/bin/agent-acp-isole
StandardInput=socket
StandardOutput=inherit
StandardError=null
RuntimeMaxSec=210
NoNewPrivileges=yes
```

Le gestionnaire de services lance une instance par connexion. Le lanceur doit relayer fidèlement les deux flux et arrêter son agent à la fermeture de l’entrée. Par exemple, [OpenCode documente la commande `opencode acp`](https://opencode.ai/docs/cli/acp/) pour ce protocole. Vérifier la version, les [permissions du moteur](https://opencode.ai/docs/permissions/), le modèle et la politique de conservation avant usage. Aucun moteur tiers n’est installé ni validé par les tests ci-dessous.

## Contrat et limites

- Le client négocie [la version 1](https://agentclientprotocol.com/protocol/v1/initialization) avec `clientCapabilities: {}`, puis appelle [`session/new`](https://agentclientprotocol.com/protocol/v1/session-setup) avec `cwd: "/work"` et `mcpServers: []`. Si l’agent exige une connexion interactive, le client s’arrête.
- Le [tour ACP](https://agentclientprotocol.com/protocol/v1/prompt-turn) envoie un seul bloc texte. Seuls les fragments texte `agent_message_chunk` de la session en cours sont affichés. Un arrêt incomplet signale une erreur même si un début de réponse a déjà été diffusé.
- Le client répond aux [demandes de permission](https://agentclientprotocol.com/protocol/v1/schema) par `reject_once` si l’agent propose cette option, sinon par `cancelled`. Les autres requêtes de l’agent, y compris fichiers et terminal, échouent avec `-32601`. **Un agent peut utiliser ses propres outils sans consulter le client.** Le refus du connecteur ne les bloque pas.
- La connexion et la création de session disposent de 15 secondes, le tour de 180 secondes. Le transport limite le texte envoyé à 256 Kio avec historique, chaque ligne JSON à 1 Mio et la réception à 8 Mio et 32 768 messages par connexion. Le connecteur ou le moteur peuvent imposer des limites plus strictes.
- En cas d’interruption du flux pendant un tour, le client tente `session/cancel`, attend au plus 0,5 seconde la fin du tour et ferme la connexion. Cela ne garantit pas l’arrêt des opérations distantes. Aucun nouvel essai automatique.

## Vérification hors ligne

Depuis la racine du dépôt, exécuter `PYTHONPATH=. python3 -B tests/test_acp.py -v`. L’agent simulé échange des messages avec le vrai client sur un socket Unix temporaire. Aucun compte ou modèle requis. Dans un environnement sans droit de créer un socket nommé, définir `ACP_TEST_SOCKETPAIR=1` pour tester les mêmes échanges sur une paire de sockets Unix déjà connectés. Seule l’ouverture par chemin est alors simulée.

## Recherche et données locales

La commande explicite `!web sujet` utilise le service de recherche du connecteur. La première confirmation couvre la recherche publique et la seconde couvre le texte envoyé à l’agent ACP. L’agent ne reçoit aucun outil de navigation. Un refus lors de la seconde confirmation ne peut pas annuler la recherche déjà effectuée.

`!etat`, `!memo`, `!export`, `!github` et `!lot` restent traités par le connecteur, quel que soit le moteur. `!github` accède à l’API publique de GitHub après accord et `!lot` utilise l’atelier local. Leurs résultats restent hors du contexte ACP. Seule la demande explicite `!avec-memo` inclut les extraits choisis dans une session dédiée.
