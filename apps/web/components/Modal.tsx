"use client";

import { useEffect, useRef } from "react";

import { button, secondary } from "./ui";

/** A native modal dialog: it keeps the keyboard inside, closes on Escape and gives the
    keyboard back to whatever opened it. */
export function Modal({
  label,
  onClose,
  busy = false,
  wide = false,
  children,
}: {
  label: string;
  onClose: () => void;
  busy?: boolean;
  wide?: boolean;
  children: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const shown = dialog.current;
    if (shown && !shown.open) shown.showModal();
    return () => {
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      aria-label={label}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
      // A browser may close the dialog on a second Escape even so.
      onClose={() => {
        if (busy) dialog.current?.showModal();
        else onClose();
      }}
      className={`rise m-auto max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-card border border-line bg-surface p-0 text-ink shadow-pop ${
        wide ? "w-[min(52rem,calc(100vw-1.5rem))]" : "w-[min(30rem,calc(100vw-1.5rem))]"
      }`}
    >
      {children}
    </dialog>
  );
}

/** Asks before something that changes data or cannot be undone. */
export function ConfirmDialog({
  title,
  confirmLabel,
  busy,
  error,
  onConfirm,
  onCancel,
  children,
}: {
  title: string;
  confirmLabel: string;
  busy: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
  children: React.ReactNode;
}) {
  return (
    <Modal label={title} onClose={onCancel} busy={busy}>
      <div className="space-y-4 p-5">
        <h2 className="font-display text-xl font-extrabold tracking-tight">{title}</h2>
        <div className="space-y-2 text-sm text-muted">{children}</div>
        {error && (
          <p role="alert" className="rounded-xl bg-danger-soft p-3 text-sm text-danger">
            {error}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          {/* Cancel comes first, so the keyboard starts on the safe choice. */}
          <button type="button" className={secondary} disabled={busy} onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className={button} disabled={busy} onClick={onConfirm}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </Modal>
  );
}
