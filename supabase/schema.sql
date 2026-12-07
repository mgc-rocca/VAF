-- Schéma cible pour la V1 sur Supabase.
--
-- NON APPLIQUÉ : ce fichier sert de contrat. Les fichiers data/articles/*.json
-- produits par la V0 ont exactement les colonnes de la table `articles`, et
-- data/status.json celles de `feed_status`, pour pouvoir les importer tels quels.
-- config/themes.yaml et config/sources.yaml alimentent `themes`, `sources`, `feeds`.

create table public.themes (
  id    text primary key,              -- ex. 'fonction-publique'
  label text not null
);

create table public.sources (
  id       text primary key,           -- ex. 'vie-publique' ; 'manuel' pour les ajouts à la main
  name     text not null,
  site     text,
  priority text not null default 'moyenne'
           check (priority in ('haute', 'moyenne', 'basse'))
);

create table public.feeds (
  id        text primary key,          -- ex. 'vie-publique-rapports'
  source_id text not null references public.sources (id),
  title     text not null,
  url       text not null unique,
  kind      text not null,
  themes    text[] not null default '{}',
  enabled   boolean not null default true,
  note      text
);
create index feeds_source_id_idx on public.feeds (source_id);

create table public.articles (
  id           text primary key,       -- sha1 de l'URL canonique, 16 caractères hexadécimaux
  url          text not null unique,
  title        text not null,
  summary      text,                   -- 500 caractères max, texte brut (pas d'article intégral)
  published_at timestamptz not null,
  collected_at timestamptz not null,
  source_id    text not null references public.sources (id),
  kind         text not null,          -- actualite, rapport, etude, discours, loi, jurisprudence, concours, communique, lien
  origin       text not null check (origin in ('feed', 'manual')),
  themes       text[] not null default '{}',
  feed_ids     text[] not null default '{}'
);
create index articles_published_at_idx on public.articles (published_at desc);
create index articles_source_id_idx    on public.articles (source_id);
create index articles_themes_idx       on public.articles using gin (themes);

create table public.feed_status (
  feed_id              text primary key references public.feeds (id) on delete cascade,
  url                  text,
  last_checked_at      timestamptz,
  last_ok_at           timestamptz,
  last_entry_at        timestamptz,
  http_status          integer,
  error                text,
  consecutive_failures integer not null default 0,
  entries_in_feed      integer,
  new_last_run         integer,
  feed_title           text,
  etag                 text,
  last_modified        text
);

-- Sécurité : RLS activée partout, sans politique = aucune lecture ni écriture
-- via l'API publique (seule la clé service, côté collecte, y accède).
-- Si le site lit directement la base, ajouter une politique de lecture seule, ex. :
--   create policy "lecture publique" on public.articles for select to anon using (true);
alter table public.themes      enable row level security;
alter table public.sources     enable row level security;
alter table public.feeds       enable row level security;
alter table public.articles    enable row level security;
alter table public.feed_status enable row level security;
