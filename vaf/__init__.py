"""VAF : veille administrative française.

Le paquet est découpé pour que la collecte reste indépendante du rendu :

- ``config``  lit les sources et les thèmes (config/*.yaml) ;
- ``model``   définit l'article normalisé (le futur schéma Postgres) ;
- ``store``   lit et écrit les articles dans data/ (JSON par mois) ;
- ``fetch``   télécharge et analyse un flux ;
- ``collect`` orchestre la collecte et met à jour data/ ;
- ``render``  ne lit que data/ et config/ pour produire le site statique ;
- ``opml``    exporte la liste des flux pour un lecteur RSS.
"""

__version__ = "0.1.0"
