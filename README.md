# VAF · Veille administrative française

Plateforme personnelle de veille pour préparer les oraux (sortie d'IRA, INSP, examen professionnel).
Note de cadrage : Google Doc « Cadrage VAF ».

**V0 (ce dépôt)** : les flux RSS des sources publiques sont classés par thème de concours,
collectés trois fois par jour par GitHub Actions et publiés sur une page web lisible sur téléphone.

- Site : https://mgc-rocca.github.io/VAF/ (une fois la PR fusionnée et la première collecte faite)
- Lecteur RSS : importer [`feeds.opml`](feeds.opml) (flux rangés en dossiers par thème)

## Comment ça marche

```
config/sources.yaml ─┐                    ┌─> data/articles/AAAA-MM.json ─┐
config/themes.yaml  ─┼─> vaf.collect ─────┤                               ├─> vaf.render ─> _site/ ─> GitHub Pages
data/manual.yaml    ─┘   (réseau)         └─> data/status.json ───────────┘   (sans réseau)
```

La collecte et le rendu sont séparés : `vaf.render` ne lit que `data/` et `config/`.
En V1, la collecte pourra écrire dans Supabase sans toucher au site, et inversement.

| Dossier / fichier | Rôle |
|---|---|
| `config/sources.yaml` | Sources et flux, avec leurs thèmes et leur nature (rapport, actualité…) |
| `config/themes.yaml` | Thèmes de concours et mots-clés qui classent automatiquement un article |
| `data/manual.yaml` | Liens ajoutés à la main |
| `data/articles/` | Articles collectés, un fichier JSON par mois (historique conservé) |
| `data/status.json` | État de chaque flux (dernier succès, erreurs, dernier article) |
| `feeds.opml` | Export des flux pour un lecteur RSS (régénéré automatiquement) |
| `supabase/schema.sql` | Schéma Postgres prévu pour la V1 (non appliqué) |

## Utilisation au quotidien

- **Lire** : ouvrir le site sur téléphone (l'ajouter à l'écran d'accueil). Filtres par thème,
  par source, « Rapports et études seulement », recherche. Le filtre est gardé dans l'adresse : on peut
  mettre en favori `…/VAF/#theme=fonction-publique`.
- **Ajouter un lien** : sur GitHub, *Issues > New issue > Ajouter un lien*. L'Action ajoute le lien
  à `data/manual.yaml`, ferme l'issue et republie le site. Seules les issues du propriétaire du
  dépôt sont prises en compte. On peut aussi éditer `data/manual.yaml` directement.
- **Ajouter ou retirer un flux** : éditer `config/sources.yaml` (ou `enabled: false`).
  La page *Sources* du site signale les flux en échec ou muets depuis longtemps (90 jours, 400 pour les rapports).
- **Forcer une mise à jour** : onglet *Actions > Mise à jour de la veille > Run workflow*.

## Limites connues de la V0

- **Tâche planifiée** : GitHub désactive les tâches planifiées après 60 jours sans activité sur le
  dépôt. Si ça arrive, la réactiver depuis l'onglet *Actions*. Les horaires sont approximatifs
  (retards de plusieurs dizaines de minutes possibles).
- **GitHub Pages gratuit** seulement parce que le dépôt est public : le site et les données sont
  donc visibles par toute personne qui a l'adresse (balise `noindex` pour les moteurs de recherche).
  Ne rien mettre de personnel dans `data/manual.yaml`.
- Certains sites peuvent bloquer les requêtes venant de GitHub : la page *Sources* le montre.
- Seuls titre, résumé (500 caractères max) et lien sont repris, jamais l'article complet.

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
python -m vaf.check_feeds --all   # les flux répondent-ils ?
python -m vaf.collect             # collecte, met à jour data/
python -m vaf.render              # génère _site/ (ouvrir _site/index.html)
python -m vaf.opml                # régénère feeds.opml
python -m vaf.manual add https://exemple.gouv.fr/rapport.pdf --title "…" --themes fonction-publique --kind rapport
```

Chaque PR lance l'Action *Vérification* : tests, vérification réelle de chaque flux (tableau dans le
résumé de l'Action) et aperçu du site téléchargeable.

## Vers la V1 (Supabase)

Le format des articles est le contrat entre les versions :

```json
{
  "id": "3f2a…",                       // sha1 de l'URL canonique (sans utm_*, sans #ancre), 16 caractères
  "url": "https://…",
  "title": "…",
  "summary": "…",                      // texte brut, 500 caractères max, ou null
  "published_at": "2026-12-04T08:30:00+00:00",
  "collected_at": "2026-12-07T10:00:00+00:00",
  "source_id": "vie-publique",         // ou "manuel"
  "kind": "rapport",
  "origin": "feed",                    // ou "manual"
  "themes": ["fonction-publique"],
  "feed_ids": ["vie-publique-rapports"]
}
```

Il correspond colonne pour colonne à la table `articles` de `supabase/schema.sql`. Migration
envisagée : créer les tables, importer `config/` puis `data/articles/*.json` (l'`id` stable évite
les doublons), puis remplacer `Store` par un client Supabase dans `vaf.collect`, ou porter la
collecte dans une Edge Function planifiée (`pg_cron`).
