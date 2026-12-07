import { useId, useMemo, useState, type KeyboardEvent } from "react";
import { Icon } from "./Icon";
import { initials, phone } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Member } from "../lib/types";

/**
 * Search-and-pick a member: the ARIA combobox pattern. Typing filters the
 * list; ↑/↓ move through it, Enter picks, Escape clears. The active option is
 * announced through aria-activedescendant, so focus stays in the input.
 */
export function MemberPicker({
  members,
  value,
  onChange,
  label,
}: {
  members: Member[];
  value: Member | null;
  onChange: (m: Member | null) => void;
  label: string;
}) {
  const { t } = useI18n();
  const id = useId();
  const listId = `${id}-list`;
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const matches = useMemo(() => {
    const s = q.trim().toLowerCase();
    const list = s
      ? members.filter((m) => m.name.toLowerCase().includes(s) || m.member_no.toLowerCase().includes(s) || m.phone.includes(s))
      : members;
    return list.slice(0, 6);
  }, [q, members]);

  if (value)
    return (
      <div>
        <span className="lbl" id={`${id}-label`}>{label}</span>
        <div
          aria-labelledby={`${id}-label`}
          style={{ display: "flex", alignItems: "center", gap: 12, border: "1px solid var(--control)", borderRadius: 10, padding: "10px 12px" }}
        >
          <span className="avatar" style={{ width: 40, height: 40, background: "#d7ebe1", color: "var(--ok)" }} aria-hidden="true">
            {initials(value.name)}
          </span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 600 }}>{value.name}</div>
            <div className="mut" style={{ fontSize: 13 }}>
              {value.member_no} · {phone(value.phone)}
            </div>
          </div>
          <button type="button" className="quick" onClick={() => onChange(null)} aria-label={t("Change member")}>
            {t("Change")}
          </button>
        </div>
      </div>
    );

  const pick = (m: Member | undefined) => {
    if (m) {
      onChange(m);
      setQ("");
    }
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, matches.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault(); // don't submit the form
      pick(matches[active]);
    } else if (e.key === "Escape") {
      setQ("");
    }
  };

  return (
    <div>
      <label className="lbl" htmlFor={id}>{label}</label>
      <div className="search" style={{ maxWidth: "none", height: 44 }}>
        <Icon name="search" size={16} color="var(--muted)" />
        <input
          id={id}
          role="combobox"
          aria-expanded={matches.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={matches[active] ? `${id}-opt-${matches[active].id}` : undefined}
          placeholder={t("Name, phone or member no.")}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setActive(0);
          }}
          onKeyDown={onKey}
        />
      </div>
      <ul
        id={listId}
        role="listbox"
        aria-label={t("Matching members")}
        style={{ listStyle: "none", padding: 0, marginTop: 8, border: "1px solid var(--line)", borderRadius: 10, overflow: "hidden" }}
      >
        {matches.map((m, i) => (
          // Keyboard users pick with ↑/↓/Enter in the input (aria-activedescendant), so the
          // option itself only needs a pointer handler.
          // eslint-disable-next-line jsx-a11y/click-events-have-key-events
          <li
            key={m.id}
            id={`${id}-opt-${m.id}`}
            role="option"
            aria-selected={i === active}
            onMouseDown={(e) => e.preventDefault() /* keep focus in the input */}
            onClick={() => pick(m)}
            style={{
              display: "flex", alignItems: "center", gap: 10, padding: "10px 12px", borderBottom: "1px solid var(--line-2)",
              background: i === active ? "var(--line-2, #f1f5f3)" : "#fff", cursor: "pointer", minHeight: 44,
            }}
          >
            <b style={{ fontSize: 13, minWidth: 76 }}>{m.member_no}</b>
            <span style={{ flex: 1 }}>{m.name}</span>
            <span className="mut" style={{ fontSize: 13 }}>{phone(m.phone)}</span>
          </li>
        ))}
        {matches.length === 0 && (
          <li className="mut" style={{ padding: 12, fontSize: 14 }}>{t("No member matches “{q}”.", { q })}</li>
        )}
      </ul>
    </div>
  );
}
