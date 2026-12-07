import { useRef, type ReactNode, type RefObject } from "react";
import { useFocusTrap } from "./focusTrap";

/**
 * Slide-in panel over the page (phone navigation).
 * - dimmed backdrop; closes on backdrop click and Escape
 * - focus moves into the drawer, Tab is trapped inside it, and focus returns to `returnFocus` on close
 * - page scroll is locked while open
 */
export function Drawer({
  label,
  onClose,
  returnFocus,
  children,
}: {
  label: string;
  onClose: () => void;
  returnFocus?: RefObject<HTMLElement>;
  children: ReactNode;
}) {
  const panel = useRef<HTMLElement>(null);
  useFocusTrap(panel, onClose, returnFocus);

  return (
    <div className="drawer-root">
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside ref={panel} className="side drawer" role="dialog" aria-modal="true" aria-label={label}>
        {children}
      </aside>
    </div>
  );
}
