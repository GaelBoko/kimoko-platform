---
name: front-motion
description: Règles d'animation du front Kimoko (durées, propriétés animables, prefers-reduced-motion) dès qu'une transition ou une animation est ajoutée ou revue.
---

# Mouvement

Le mouvement explique un changement (apparition, envoi, enregistrement). S'il n'explique rien, il n'y en a pas.

- Durée de 150 à 300 ms ; courbe `cubic-bezier(.2,.7,.2,1)`.
- Animer `transform` et `opacity` seulement (couleur de fond tolérée au survol). Jamais `width`, `height`, `top`, `left`, `margin` : CLS et saccades sur téléphone modeste.
- Aucune animation ne retarde une action ni ne cache une information.
- Boucle infinie réservée à un traitement en cours, doublée d'un texte.
- Toujours prévoir :

```css
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

Pas de bibliothèque d'animation : CSS suffit.
