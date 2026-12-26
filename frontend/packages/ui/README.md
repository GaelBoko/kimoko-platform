# @kimoko/ui

Socle visuel « Le Registre » et composants d'affichage partagés par la PWA et le portail.

- `@kimoko/ui/theme.css` : seuls couleurs et polices du front. Les couleurs sont des variables `--k-*`, exposées à Tailwind (`bg-paper`, `text-ink`, `border-field`…). L'application importe Tailwind **sans** son _preflight_ (`apps/web/src/styles.css`).
- `src/fonts/` : sous-ensembles hébergés dans le dépôt (aucun CDN), français et lingala, licence OFL. « Registre Titre » dérive de Noto Serif, « Registre Texte » de Source Sans 3 (nom réservé par la licence, d'où le renommage). Reconstruction : `build_fonts.py`.
- `<Button>` : variantes `primary` (une seule par écran), `outline`, `quiet` ; `asChild` pour un lien.

- Composants de confiance uniques (`CLAUDE.md` §9.3, `docs/ARCHITECTURE.md` §16.4) : `<ContentBadges>`, `<Unsourced>`, `<Citation>`, `<SealBadge>`. Ils lisent leurs textes dans `@kimoko/i18n`. `<Citation published={…}>` (portail) ajoute l'identifiant public, le lien permanent et les formats bibliographiques ; seul son bouton de copie s'exécute dans le navigateur.
