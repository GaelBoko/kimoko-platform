---
name: front-design-system
description: Appliquer la direction visuelle « Le Registre » du front Kimoko (couleurs, polices, marge de registre, boutons, champs, cibles tactiles) dès qu'un écran ou un composant est stylé ou maquetté.
---

# Direction A, « Le Registre »

Décidée le 07/12/2026. Référence visuelle : `../kimoko-maquettes/v2/editeur.html` (source `editeur.src.html`).

## Tokens

Définis dans `frontend/packages/ui/src/theme.css` (`@kimoko/ui/theme.css`), seul endroit des couleurs et des polices : ne jamais écrire une valeur hexadécimale ailleurs.

| Token | Valeur | Usage |
|---|---|---|
| `ink` | `#1A1E29` | Texte, bandeau, filet de tête du registre |
| `paper` | `#F6F5F1` | Fond |
| `sheet` | `#FFFEFB` | Champs, planches |
| `late` | `#97391A` | Latérite : action principale, liens, focus |
| `late-d` | `#7C2E14` | Survol de l'action principale |
| `late-w` | `#F8EBE4` | Fond de bandeau d'alerte |
| `muted` | `#535866` | Texte secondaire |
| `rule` | `#D6D2C6` | Filets décoratifs seulement |
| `margin` | `#CE8B6E` | Ligne de marge (décorative) |
| `field` | `#74767F` | Bordure des champs et boutons (3:1 au moins) |
| `ok` / `ok-w` | `#265C42` / `#E6F0E9` | Enregistré, réussi |

Une couleur ne porte jamais seule un sens : texte ou icône en plus. Mode sombre : « Encre de nuit », validé le 08/12/2026, valeurs dans `theme.css`. Bandeau : `bar`, `on-bar`, `bar-muted`, `bar-mark` ; survol : `hover`.

## Typographie

- Titres et texte documentaire : Noto Serif. Interface : Source Sans 3. Corps 17 px, interligne 1,55.
- Polices **hébergées dans le dépôt** (aucun CDN), `font-display: swap`, sous-ensemble couvrant le français et le lingala (ɛ, ɔ, tons).

## Signature : la marge de registre

Une ligne de marge continue (colonne de 76 px) et un folio par entrée : la date, puis le numéro, **en pointillés tant que la page n'a pas son numéro définitif** (H-07, INV-2). Elle dit quelque chose de vrai ; ne pas l'employer comme ornement.

## Composants

- Une **seule** action principale (latérite pleine) par écran ; le reste en bouton à bordure ou discret.
- Cibles tactiles ≥ 44 × 44 px, liens d'action compris. Rayon 3 px.
- Focus visible : contour latérite de 3 px, décalage 2 px.
- Titres et contenus saisis : `overflow-wrap: anywhere`.
- `select` natifs. Dialogue de confirmation : `@radix-ui/react-alert-dialog`.
- Statut, source et scellement : composants de confiance uniquement (`docs/ARCHITECTURE.md` §16.4).
- Pas de gabarit générique (cartes ombrées en grille, dégradés, pictogrammes de remplissage).

Dépendances acceptées : `tailwindcss`, `@tailwindcss/vite`, `@radix-ui/react-alert-dialog`, `@radix-ui/react-slot`, `class-variance-authority`, `clsx`. Toute autre se demande d'abord.
