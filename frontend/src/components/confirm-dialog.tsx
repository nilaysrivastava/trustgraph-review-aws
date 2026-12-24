"use client";

import { type ReactNode, useEffect, useRef } from "react";

/** Native modal: the browser traps focus, closes on Escape and restores focus to the opener. */
export function ConfirmDialog({ title, children, busy, onCancel, onConfirm }: { title: string; children: ReactNode; busy: boolean; onCancel: () => void; onConfirm: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="confirm-title" onCancel={(event) => { event.preventDefault(); if (!busy) onCancel(); }}>
      <p className="eyebrow">CONFIRM HUMAN DECISION</p>
      <h2 id="confirm-title">{title}</h2>
      {children}
      <div className="actions">
        <button className="button secondary" type="button" disabled={busy} onClick={onCancel}>Go back</button>
        <button className="button primary" type="button" disabled={busy} onClick={onConfirm}>{busy ? "Recording…" : "Confirm decision"}</button>
      </div>
    </dialog>
  );
}
