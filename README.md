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
