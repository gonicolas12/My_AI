import { type MouseEvent, useCallback, useRef, useState } from 'react';

/** Point de la fenêtre où ouvrir un menu de clic droit (ContextMenu de Menu.tsx) */
export interface MenuPoint {
  x: number;
  y: number;
}

/**
 * Clic droit (ou touche Menu) sur un élément : où ouvrir son menu, et l'élément
 * à qui rendre le focus ensuite (focusTo, sinon l'élément cliqué). La fenêtre n'a
 * pas de menu par défaut : pywebview coupe celui de WebView2 hors du mode debug.
 *
 * Un choix qui ouvre un champ ou un dialogue passe par afterClose : le menu
 * ouvert garde le focus, et le prendrait aussitôt au champ.
 */
export function useContextMenu() {
  const [at, setAt] = useState<MenuPoint | null>(null);
  const origin = useRef<HTMLElement | null>(null);
  const next = useRef<(() => void) | null>(null);
  const open = useCallback((event: MouseEvent<HTMLElement>, focusTo?: HTMLElement | null) => {
    // Menu ou dialogue de l'élément : son enfant pour React, ailleurs dans la page
    if (!event.currentTarget.contains(event.target as Node)) return;
    event.preventDefault();
    event.stopPropagation();
    origin.current = focusTo ?? event.currentTarget;
    next.current = null;
    if (event.clientX || event.clientY) {
      setAt({ x: event.clientX, y: event.clientY });
    } else {
      // Touche Menu, Maj+F10 : pas de pointeur, le menu sous l'élément
      const box = event.currentTarget.getBoundingClientRect();
      setAt({ x: box.left, y: box.bottom });
    }
  }, []);
  const close = useCallback(() => setAt(null), []);
  const afterClose = useCallback((action: () => void) => {
    next.current = action;
  }, []);
  return { at, open, close, origin, afterClose, props: { at, onClose: close, origin, next } };
}
