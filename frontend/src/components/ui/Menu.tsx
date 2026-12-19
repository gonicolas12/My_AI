import * as RadixMenu from '@radix-ui/react-dropdown-menu';
import { ChevronRight } from 'lucide-react';
import type { ReactNode, RefObject } from 'react';
import { createPortal } from 'react-dom';

import { isRtl, useLocale } from '../../i18n';
import { cn } from '../../lib/cn';
import type { MenuPoint } from './useContextMenu';

const CONTENT_CLASS =
  'fade-in-fast z-50 min-w-48 rounded-md border border-line bg-bg-2 p-1 text-sm text-fg shadow-lg';

const ITEM_CLASS =
  'flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-1.5 outline-none select-none data-[highlighted]:bg-hover data-[highlighted]:text-fg';

export const Menu = RadixMenu.Root;
export const MenuTrigger = RadixMenu.Trigger;

interface MenuContentProps {
  children: ReactNode;
  side?: 'top' | 'right' | 'bottom' | 'left';
  align?: 'start' | 'center' | 'end';
  label?: string;
  className?: string;
}

/** Menu déroulant (clavier, Échap et clic à l'extérieur gérés par Radix) */
export function MenuContent({
  children,
  side = 'bottom',
  align = 'start',
  label,
  className,
}: MenuContentProps) {
  return (
    <RadixMenu.Portal>
      <RadixMenu.Content
        side={side}
        align={align}
        sideOffset={6}
        aria-label={label}
        className={cn(CONTENT_CLASS, className)}
      >
        {children}
      </RadixMenu.Content>
    </RadixMenu.Portal>
  );
}

interface MenuItemProps {
  icon?: ReactNode;
  children: ReactNode;
  onSelect: () => void;
  disabled?: boolean;
  hint?: string;
}

export function MenuItem({ icon, children, onSelect, disabled, hint }: MenuItemProps) {
  return (
    <RadixMenu.Item
      onSelect={onSelect}
      disabled={disabled}
      className={cn(ITEM_CLASS, 'data-[disabled]:cursor-default data-[disabled]:text-fg-3')}
    >
      {icon ? <span className="flex w-4 shrink-0 justify-center text-fg-2">{icon}</span> : null}
      <span className="flex-1">{children}</span>
      {hint ? <span className="text-2xs text-fg-3">{hint}</span> : null}
    </RadixMenu.Item>
  );
}

/**
 * Lien du menu : un vrai lien, ouvert dans le navigateur du système par le
 * gardien de navigation (installNavigationGuard), au clic comme à Entrée.
 */
export function MenuLink({
  href,
  icon,
  children,
  title,
}: {
  href: string;
  icon?: ReactNode;
  children: ReactNode;
  title?: string;
}) {
  return (
    <RadixMenu.Item
      asChild
      className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-1.5 outline-none select-none data-[highlighted]:bg-hover"
    >
      <a href={href} target="_blank" rel="noreferrer noopener" title={title}>
        {icon ? <span className="flex shrink-0 justify-center">{icon}</span> : null}
        <span className="min-w-0 flex-1 truncate text-link underline decoration-link/45 underline-offset-2">
          {children}
        </span>
      </a>
    </RadixMenu.Item>
  );
}

export function MenuSeparator() {
  return <RadixMenu.Separator className="my-1 h-px bg-line" />;
}

/** Entrée qui ouvre un sous-menu sur le côté (survol, clic ou flèche) ; il défile s'il est long */
export function MenuSub({
  icon,
  label,
  children,
}: {
  icon?: ReactNode;
  label: string;
  children: ReactNode;
}) {
  return (
    <RadixMenu.Sub>
      <RadixMenu.SubTrigger className={cn(ITEM_CLASS, 'data-[state=open]:bg-hover')}>
        {icon ? <span className="flex w-4 shrink-0 justify-center text-fg-2">{icon}</span> : null}
        <span className="flex-1">{label}</span>
        <ChevronRight size={14} className="shrink-0 text-fg-3 rtl:-scale-x-100" />
      </RadixMenu.SubTrigger>
      <RadixMenu.Portal>
        <RadixMenu.SubContent
          sideOffset={4}
          collisionPadding={8}
          className={cn(
            CONTENT_CLASS,
            'max-h-[min(20rem,var(--radix-dropdown-menu-content-available-height))] overflow-y-auto',
          )}
        >
          {children}
        </RadixMenu.SubContent>
      </RadixMenu.Portal>
    </RadixMenu.Sub>
  );
}

/**
 * Menu du clic droit (position : useContextMenu) : le menu déroulant, ancré sur
 * un point invisible posé sous le pointeur (pas de @radix-ui/react-context-menu) ;
 * fermé, il rend le focus à l'élément cliqué, ou fait ce que le choix attendait
 * (next : afterClose de useContextMenu)
 */
export function ContextMenu({
  at,
  onClose,
  origin,
  next,
  label,
  children,
}: {
  at: MenuPoint | null;
  onClose: () => void;
  origin?: RefObject<HTMLElement | null>;
  next?: RefObject<(() => void) | null>;
  label?: string;
  children: ReactNode;
}) {
  const rtl = isRtl(useLocale());
  if (!at) return null;
  return createPortal(
    <RadixMenu.Root
      open
      // Côté des sous-menus et sens des flèches
      dir={rtl ? 'rtl' : 'ltr'}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <RadixMenu.Trigger asChild>
        <span
          aria-hidden="true"
          className="pointer-events-none fixed size-0"
          style={{ left: at.x, top: at.y }}
        />
      </RadixMenu.Trigger>
      <RadixMenu.Portal>
        <RadixMenu.Content
          side="bottom"
          align="start"
          sideOffset={2}
          aria-label={label}
          // Nommé par label, pas par l'ancre invisible et vide que Radix lui donnerait
          aria-labelledby={undefined}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (next?.current) next.current();
            else origin?.current?.focus();
          }}
          className={CONTENT_CLASS}
        >
          {children}
        </RadixMenu.Content>
      </RadixMenu.Portal>
    </RadixMenu.Root>,
    document.body,
  );
}
