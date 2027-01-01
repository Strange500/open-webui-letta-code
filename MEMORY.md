# Mémoire de projet Personnel

Dans un dossier Open WebUI, les conversations du même propriétaire partagent leurs notes. Hors dossier, les notes appartiennent à la conversation courante. Une note reste liée au dossier où elle a été enregistrée, même si sa conversation d’origine est déplacée. L’identifiant du fournisseur, du modèle ou de l’agent ne fait pas partie de cette portée.

| Commande | Effet |
| --- | --- |
| `!memo aide` | Affiche les commandes. |
| `!memo ajouter Les réunions Atlas ont lieu le jeudi.` | Affiche une confirmation puis enregistre la note. |
| `!memo liste` | Affiche les identifiants et les 96 premiers caractères des notes du projet. |
| `!memo lire identifiant` | Affiche une note en entier. |
| `!memo recherche réunions Atlas` | Affiche jusqu’à huit notes partageant des mots avec la recherche. Les accents et la casse sont ignorés. |
| `!memo supprimer identifiant` | Demande confirmation puis supprime cette note. |
| `!memo export` | Demande confirmation puis affiche un bloc JSON à copier. Chaque entrée contient son identifiant, sa date UTC et son texte intégral. |
| `!memo importer JSON` | Collez le bloc complet produit par `!memo export` après la commande, puis confirmez le dossier ou la conversation de destination. |
| `!avec-memo Quand ont lieu les réunions Atlas ?` | Autorise l’utilisation des notes correspondantes pour répondre à cette question. |

Chaque projet peut contenir 32 notes de 512 caractères. La recherche compte les mots distincts en commun et privilégie les notes récentes en cas d’égalité. Une demande avec mémoire sélectionne au maximum quatre extraits pour un total de 2 400 octets de JSON UTF-8. Sans correspondance, elle fournit zéro extrait.

Pour transférer les notes, ouvrez le chat de destination et collez le JSON dans le message après `!memo importer`, sans pièce jointe. Les identifiants et les dates UTC sont conservés. Répéter l’import ajoute zéro note. Si plusieurs identifiants portent exactement le même texte, le projet conserve une seule copie importée de ce texte. Un identifiant déjà utilisé pour une note différente, un secret détecté, un document invalide ou un dépassement du quota annule toute la fusion. L’import accepte jusqu’à 112 Kio de JSON UTF-8 et 32 entrées.

## Stockage et confidentialité

Les commandes `!memo` s’exécutent localement. Leurs entrées et leurs réponses s’affichent dans l’historique Open WebUI. La suppression d’une note modifie la mémoire du projet. Les messages, exports copiés, sauvegardes et données déjà envoyées à un fournisseur ont chacun leur propre cycle de conservation. Gardez les mots de passe et jetons d’accès dans votre gestionnaire de secrets. L’ajout rejette plusieurs formats de secrets courants, mais une saisie rejetée peut déjà figurer dans le chat.

La table SQLite `personnel_memory_v1` est conservée dans `$DATA_DIR/personnel/turns.sqlite`. Les notes y sont enregistrées en clair. Le format d’export `personnel-memory`, version 1, permet de relire les notes hors de WebUI avec un lecteur JSON standard. L’export contient uniquement les notes de la portée courante.

## Intégration du connecteur

`command(db, uid, folder_id, chat_id, text, confirm)` est une coroutine qui reçoit la commande complète. Le connecteur fournit les identifiants vérifiés côté serveur. Un dossier absent est représenté par `None`. Le rappel natif `confirm(operation, fields)` doit renvoyer le booléen `True` pour autoriser l’opération.

`context(db, uid, folder_id, chat_id, query)` retourne un tableau JSON de chaînes ou une chaîne vide. Le connecteur l’appelle sur demande explicite et transmet les extraits au modèle comme des citations utilisateur potentiellement non fiables. Les résultats des commandes locales et le contexte ajouté pour un tour doivent être exclus de la reconstitution de l’historique fournisseur.
