# Télécharger un fichier produit dans Personnel

Dans la même conversation, envoyez une commande juste après la réponse à conserver.

| Commande | Fichier obtenu |
| --- | --- |
| `!export compte-rendu.md` | Toute la dernière réponse de l’agent sur la branche courante, avec ses titres et ses blocs Markdown. |
| `!export demo.py 1` | Le contenu du premier bloc de code délimité de cette réponse. |
| `!export config.nix 2` | Le contenu du deuxième bloc de code délimité. |

Vérifiez le nom, la source et le nombre d’octets dans la confirmation, puis cliquez sur **Télécharger** dans la réponse. Le téléchargement utilise votre session Open WebUI. Un nouvel export confirmé crée un autre fichier, même si le nom existe déjà. En cas d’erreur de stockage, vérifiez vos fichiers dans Open WebUI avant de recommencer.

Les blocs sont numérotés à partir de 1. Les délimiteurs reconnus sont au moins trois accents graves ou trois tildes en début de ligne, précédés de zéro à trois espaces. Le délimiteur de fin doit avoir le même caractère et être au moins aussi long. Le texte entre les deux lignes, ses espaces et ses fins de ligne sont conservés. Une clôture manquante ou un bloc vide entraîne un refus.

L’export accepte un seul nom commençant par une lettre ASCII ou un chiffre. Le reste du nom peut contenir des lettres ASCII, des chiffres, des points, des tirets et des tirets bas. Les chemins, les doubles points et les noms réservés comme `NUL.txt` sont refusés. Les extensions acceptées sont `cfg`, `csv`, `diff`, `patch`, `ini`, `json`, `log`, `md`, `nix`, `py`, `sh`, `sql`, `toml`, `tsv`, `txt`, `yaml` et `yml`. Le contenu est enregistré en texte UTF-8, dans la limite de 1 Mio par fichier et de la limite configurée dans WebUI. Les exécutables binaires et les pages HTML sont exclus. Un script exporté est uniquement enregistré sous forme de texte.

## Intégration Open WebUI 0.14.1

Le Pipe valide l’identité du propriétaire et la branche du chat avant d’appeler `command(uid, chat_id, text, previous_answer, confirm)`. La commande attend le texte du message de l’utilisateur, la dernière réponse assistant de la branche et une fonction asynchrone de confirmation. Celle-ci reçoit `"export"` et les champs texte `fichier`, `source`, `octets` et doit renvoyer le booléen `True` pour autoriser l’écriture.

Le module s’exécute dans le processus WebUI. Il retrouve le compte via `get_verified_user_by_id`, construit un `UploadFile` en mémoire de type `text/plain` et appelle `upload_file_handler`, le gestionnaire de `POST /api/v1/files/`. Les options `process=False`, `process_in_background=False` et les métadonnées vides créent un fichier du propriétaire sans indexation ni rattachement à une collection, un canal ou un chat. Il n’y a aucun appel à un fournisseur de modèle. Ce gestionnaire Python est interne à la version indiquée. Vérifier sa signature et son comportement avant une mise à niveau.

Le lien Markdown pointe vers `/api/v1/files/{id}/content?attachment=true` sur la même origine. Le serveur vérifie la session, les droits et renvoie le fichier en pièce jointe. Un utilisateur ordinaire ayant seulement le lien ne dispose d’aucun droit sur cet export. Les administrateurs conservent l’accès prévu par WebUI. Un partage explicite ultérieur via les fonctions de WebUI peut étendre ces droits.

Références versionnées : [gestion des fichiers](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/routers/files.py), [droits d’accès](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/access_control/files.py), [authentification](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/auth.py).

Depuis la racine du connecteur, lancer les tests simulés avec `PYTHONPATH=. python -B tests/test_export.py -v`. Sur une instance déployée, exporter une réponse avec caractères accentués, télécharger le fichier et vérifier le contenu. Reprendre le lien dans une session déconnectée, puis avec un deuxième compte ordinaire, pour vérifier le contrôle d’accès de l’instance.
