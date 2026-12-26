# Moodify

Moodify transforme un export Spotify en bibliothèque locale. Parcours les morceaux par titre, album, genre, langue ou playlist et retrouve une sélection adaptée au moment. Les liens ouvrent les titres dans Spotify.

## Démarrer

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Ouvre http://127.0.0.1:5000. L’application écoute par défaut uniquement sur la machine locale. Pour l’ouvrir depuis un iPhone, déploie-la derrière un accès privé authentifié, par exemple un proxy sur ton réseau privé. Évite de publier le serveur de développement Flask sur Internet. La base est stockée dans `~/.moodify/library.sqlite3`. La variable `MOODIFY_DB` permet d’utiliser une base de test séparée. `MOODIFY_HOST` et `MOODIFY_PORT` règlent l’écoute.

## Importer

1. Dans les paramètres de confidentialité Spotify, demande les **données du compte**.
2. Extrais **YourLibrary.json** et les fichiers **Playlist*.json** de l’archive.
3. Dans Moodify, sélectionne ces fichiers ensemble et lance l’import. Un nouvel import remplace l’inventaire. Les étiquettes associées aux identifiants Spotify stables sont conservées.

L’audit indique les volumes, la couverture des étiquettes, les titres présents dans plusieurs sources, les répétitions dans une playlist et les doublons potentiels. Il liste les albums enregistrés et les groupes avec plusieurs titres likés. Les groupes d’albums utilisent le nom du disque et l’artiste du morceau, ce qui peut séparer des collaborations ou des compilations. Les titres sans identifiant stable ne fusionnent pas sur une simple ressemblance de nom.

## Essayer avant de recevoir l’export

Importe les deux fichiers de `demo/` ensemble. Les artistes, titres et identifiants sont fictifs. Sélectionne les deux titres du Trio des Aulnes et applique les étiquettes **Jazz**, **Instrumental** et **Calme**. Essaie « jazz instrumental calme pour dîner ». L’audit doit afficher trois titres likés, un album enregistré et une répétition dans la playlist Dîner.

## Classement et recommandations

L’export ne fournit pas les genres, la langue chantée ni l’ambiance. L’interface permet de les renseigner en lot. La recommandation reconnaît des termes de genre déjà présents dans les étiquettes, quelques langues et des expressions de contexte courantes. Les résultats affichent les correspondances utilisées. Les langues et genres reconnus servent de filtres, les ambiances aident à départager les titres. Le moteur fonctionne localement et sans identifiants API. Il ne modifie pas Spotify.

L’ancien prototype OAuth est conservé dans `app/`. Son point d’entrée historique peut être lancé avec `flask --app app:create_app run` après installation de ses dépendances et configuration Spotify. Il dépend des anciennes fonctionnalités audio Spotify.

## Mode DJ

Choisis le contexte, la courbe d’énergie, le nombre de titres et les personnes présentes. Pour chaque personne, indique des préférences ou des exclusions séparées par des virgules. Les exclusions s’appliquent aux noms, artistes, albums et étiquettes connus. Les préférences correspondent aux libellés complets, sans distinction d’accents ou de casse.

Moodify compose une file locale en répartissant les affinités entre les invités et en espaçant les répétitions d’artiste. Les étiquettes d’ambiance comme **Calme**, **Groove** et **Énergique** alimentent la courbe d’énergie. Un titre sans étiquette d’énergie peut quand même être proposé. Les boutons **Remonter**, **Joué** et **Passer** permettent de gérer la file. Recompose la suite si l’ambiance ou les invités changent. Les morceaux joués ou passés sont exclus jusqu’à **Nouvelle session**.

La session et les préférences des invités restent dans la page jusqu’à son rechargement. Les liens ouvrent les titres individuellement dans Spotify. La file locale ne pilote pas la lecture Spotify.

### Propositions automatiques

Le mode DJ s’ouvre sur un set dès qu’une bibliothèque est disponible. L’heure locale du navigateur et le jour donnent une hypothèse de contexte. Les noms des playlists, les étiquettes, les préférences renseignées et les actions **Joué** et **Passer** influencent l’ordre. Le classement varie d’un jour à l’autre à pertinence comparable. Une fois la file épuisée, Moodify propose automatiquement la suite en tenant compte des titres déjà joués ou passés.

Les retours sont enregistrés dans SQLite par titre et moment de la journée. Ils servent de signal de préférence, ce qui ne remplace pas un historique d’écoute réel. Les titres likés sont utilisés comme indice de familiarité et les titres de playlists moins familiers peuvent remonter quand un signal les relie au contexte. Aucun capteur ni reconnaissance de présence n’est intégré. La présence et le contexte réel peuvent être corrigés via **Ajuster l’ambiance et les invités**.

## Apprendre de l’historique Spotify étendu

Demande aussi **Historique d’écoute étendu** dans les [paramètres de confidentialité Spotify](https://www.spotify.com/fr/account/privacy/). Dans Moodify, ajoute les fichiers audio JSON de l’archive via **Importer l’historique d’écoute**. Les lots sont cumulatifs et les réimports dédupliqués. L’import conserve localement les informations nécessaires au classement et ignore notamment l’adresse IP, l’identifiant du compte, les podcasts et les vidéos sans identifiant de morceau Spotify.

Spotify fournit les heures de fin en UTC. Moodify estime l’heure de début à partir de la durée écoutée et la convertit dans le fuseau `MOODIFY_HISTORY_TZ`, par défaut `Europe/Paris`. Les voyages passés peuvent donc être rangés dans un mauvais créneau. Le fuseau s’applique aux nouvelles importations.

Le classement estime des affinités au niveau du morceau et de l’artiste, globalement et par moment de la journée. Les écoutes récentes pèsent davantage. Un passage explicite et rapide est un signal négatif, tandis qu’une écoute courte sans signal clair reste neutre. Un morceau ancien bien écouté peut revenir comme redécouverte. Les titres écoutés suffisamment longtemps mais absents des likes et playlists peuvent aussi réapparaître. Les retours **Joué** et **Passer** continuent d’ajuster le classement local. Spotify ne transmet pas les nouvelles écoutes automatiquement à cette version de Moodify. Un nouveau lot d’export peut compléter l’historique.

Pour tester sur des données fictives, importe `demo/Streaming_History_Audio_demo.json` avec le formulaire Historique. Les fichiers de démonstration peuvent être utilisés séparément de la bibliothèque réelle dans une base de test.

## Chronologie et personnes

Dans **Chronologie d’écoute**, ajoute des dates pour une phase de vie ou une période associée à une personne. La fin est inclusive. Une fin vide laisse le repère ouvert. Moodify rapproche ces repères des dates d’écoute du fichier Spotify. Le mode DJ tient compte d’une phase en cours s’il y en a une. En sélectionnant une ancienne phase, tu peux aussi retrouver les morceaux qui l’ont accompagnée.

Quand tu indiques les personnes présentes, le classement peut utiliser les périodes historiques associées à ces personnes et les retours des sessions où le même groupe était renseigné. Un retour caractérise le set du groupe, sans attribuer un avis individuel. Les associations historiques proviennent des repères saisis et ne confirment pas la présence à une écoute précise. Utilise des pseudonymes distincts pour les personnes qui portent le même prénom.

L’ambiance et l’énergie du morceau sont alimentées en priorité par les étiquettes. À défaut, un nom de playlist comprenant une étiquette explicite comme « calme » ou « dansant » peut fournir un indice, signalé dans la file. En cas d’indices contradictoires, l’énergie reste inconnue. Cette estimation n’analyse pas l’audio.

## Lecture et services

Le mode DJ affiche le premier titre, garde sa file dans le même onglet et permet d’ajuster l’énergie en un geste. Le service d’écoute choisi est conservé dans le navigateur. Spotify ouvre directement le morceau quand son URI est connue. Apple Music, Deezer et YouTube Music proposent une recherche titre + artiste. Ces recherches peuvent afficher plusieurs versions et ne synchronisent ni les comptes ni les playlists. Le catalogue importé dans Moodify reste indépendant du service choisi pour ouvrir un titre.

### Lancer une file via Spotify Connect

Active cette option avec une application Spotify Developer autorisée pour ton compte, un abonnement Premium et un appareil Spotify actif. Pour un essai local, enregistre exactement le callback affiché ci-dessous dans le tableau de bord Spotify. Pour un accès depuis l’iPhone, configure une origine HTTPS privée avec le même chemin de callback. Héberge Moodify derrière un accès authentifié avant de l’exposer à d’autres appareils.

```bash
export MOODIFY_SESSION_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export MOODIFY_SPOTIFY_CLIENT_ID="identifiant-de-ton-application"
export MOODIFY_SPOTIFY_REDIRECT="http://127.0.0.1:5000/api/playback/spotify/callback"
python main.py
```

Dans **Bibliothèque et services**, choisis **Connecter Spotify**. Le navigateur autorise seulement le pilotage de la lecture. Moodify garde les jetons sur le serveur local dans SQLite, distincts des données d’écoute. Garde la même clé de session entre les redémarrages et protège les permissions de la base. **Déconnecter Spotify** supprime le jeton de ce navigateur dans Moodify. Pour révoquer l’autorisation côté Spotify, utilise les paramètres du compte Spotify.

**Lancer le set** envoie l’ordre courant à Spotify Connect. Les modifications suivantes s’appliquent à Moodify et peuvent être envoyées en relançant la file. L’intégration ne lit pas le statut de lecture réel. Apple Music MusicKit reste une piste pour lecture et playlists après autorisation. Deezer et YouTube Music utilisent seulement des liens de recherche pour l’instant.

### Évaluer les recommandations d’historique

```bash
python evaluate.py ~/.moodify/library.sqlite3 --cutoff 2026-09-01
```

Le banc d’essai entraîne ses statistiques sur les écoutes antérieures à la date et compare l’ordre Moodify à un classement par fréquence au même moment. Il indique la couverture, le taux de présence dans la sélection et le rang réciproque moyen. Les morceaux entendus pour la première fois après la coupure sont comptés à part. Ce test mesure la capacité à retrouver les réécoutes passées. Il ne valide pas les découvertes ni l’adéquation pendant une vraie soirée.

Pour voir directement l’interface avec des données fictives, lance `python main.py --demo`. La démo utilise une base temporaire indépendante et écoute sur `127.0.0.1`.
