# techmobile.fr : Le Fil Mobile

Site d'actualité automatique sur le téléphone mobile, vu côté utilisateur (« ce qui change pour vous »), sur le modèle de rtlconso.fr :

- **le robot** (`pipeline/`) publie environ 6 articles par jour et des brèves « Le fil » toutes les 30 minutes de 6 h à 21 h (30 max par jour),
  dans 5 rubriques : Mises à jour iOS et Android, Arnaques et sécurité, Forfaits et opérateurs, Téléphones (sorties et prix),
  Applis et vie pratique (+ International en secours, seulement si l'actualité française manque) ;
- chaque article s'appuie sur la lecture d'au moins un article source (jamais sur un simple titre) et cite ses sources ;
- exclus : bons plans et promos, tests et comparatifs d'achat, rumeurs, bourse et cryptos, sport, people, jeux vidéo ; blogs, forums, sites de bons plans ;
- photos : Wikimedia Commons uniquement (ni logo, ni graphique, ni schéma).

Tout se règle dans `config.yaml` (le nom du site aussi : il est repris dans toutes les pages via `{{nom}}`).

## Secrets GitHub (Settings → Secrets and variables → Actions)

`FTP_SERVER`, `FTP_USERNAME`, `FTP_PASSWORD`, `FTP_DOSSIER` (dossier du site sur le FTP, suivi de `/`), `GROQ_API_KEY`, `GEMINI_API_KEY`.
Sans `FTP_DOSSIER`, rien n'est envoyé sur OVH (sécurité). Pas de newsletter pour le moment.

## Fichier du Bureau

`outils/INSTALLER.bat` (double-clic, une seule fois) crée la tâche qui écrit `techmobile_en_cours.txt` sur le Bureau toutes les 30 minutes.

**Ne jamais supprimer la base de données OVH** : elle est partagée avec d'autres sites.

## Réveil extérieur (cron-job.org)

cron-job.org appelle l'API GitHub (workflow_dispatch, corps `{"ref":"main"}`) sur `.github/workflows/publication.yml`,
à 8 et 38 de chaque heure de 6 h à 20 h (heure de Paris). Le robot rattrape son retard : jusqu'à 4 articles et 4 brèves
par passage (`max_par_passage`). L'horaire GitHub (28 et 58) reste en secours ; la file « concurrency » évite les doublons.
