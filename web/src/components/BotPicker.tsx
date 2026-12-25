"use client";

import { useRef } from "react";
import type { Fighter } from "./Fight";

type Props = {
  side: 0 | 1;
  fighters: Fighter[];
  chosen: Fighter;
  disabled: boolean;
  onPick: (id: string) => void;
};

/** One corner of the ring. Its name opens all bots as cards. */
export function BotPicker({ side, fighters, chosen, disabled, onPick }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const color = side === 0 ? "Blue" : "Orange";
  const groups = [...new Set(fighters.map((fighter) => fighter.group))];

  const open = () => {
    dialog.current?.showModal();
    // Start at the current bot, also for the keyboard.
    dialog.current?.querySelector<HTMLElement>('[aria-pressed="true"]')?.focus();
  };
  return (
    <div className="corner" data-side={side}>
      <p className="corner-side">{color}</p>
      <button
        type="button"
        className="corner-name"
        disabled={disabled}
        aria-haspopup="dialog"
        aria-label={`${color}: ${chosen.name}. Choose another bot`}
        onClick={open}
      >
        <span>{chosen.name}</span>
        <i>Change</i>
      </button>
      <p className="corner-about">{chosen.about}</p>

      {/* A click on the dialog itself, and not on something in it, is a click next to it. */}
      <dialog
        ref={dialog}
        className="picker"
        data-side={side}
        aria-label={`Choose the ${color.toLowerCase()} bot`}
        onClick={(event) => event.target === dialog.current && dialog.current.close()}
      >
        <div className="picker-box">
          <header>
            <h2>Who plays {color.toLowerCase()}?</h2>
            <button type="button" className="picker-close" onClick={() => dialog.current?.close()}>
              Close
            </button>
          </header>
          {groups.map((group) => (
            <section key={group}>
              <h3>{group}</h3>
              <div className="picker-cards">
                {fighters
                  .filter((fighter) => fighter.group === group)
                  .map((fighter) => (
                    <button
                      key={fighter.id}
                      type="button"
                      aria-pressed={fighter.id === chosen.id}
                      onClick={() => {
                        onPick(fighter.id);
                        dialog.current?.close();
                      }}
                    >
                      <b>{fighter.name}</b>
                      <span>{fighter.about}</span>
                    </button>
                  ))}
              </div>
            </section>
          ))}
        </div>
      </dialog>
    </div>
  );
}
