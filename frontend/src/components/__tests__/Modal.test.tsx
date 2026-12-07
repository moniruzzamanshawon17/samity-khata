import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../../lib/i18n";
import { Modal } from "../ui";

function Harness({ onClose }: { onClose: () => void }) {
  const [text, setText] = useState("");
  return (
    <Modal title="Delete member?" onClose={() => onClose()} footer={<button type="button">Keep</button>}>
      <label>
        Reason
        <input value={text} onChange={(e) => setText(e.target.value)} />
      </label>
    </Modal>
  );
}

describe("Modal", () => {
  it("keeps focus where the user is typing (an inline onClose used to steal it)", () => {
    render(<I18nProvider><Harness onClose={() => {}} /></I18nProvider>);
    const input = screen.getByLabelText("Reason");
    input.focus();
    fireEvent.change(input, { target: { value: "moved away" } }); // re-renders with a new onClose
    expect(document.activeElement).toBe(input);
  });

  it("closes on Escape and is labelled by its title", () => {
    const onClose = vi.fn();
    render(<I18nProvider><Harness onClose={onClose} /></I18nProvider>);
    expect(screen.getByRole("dialog", { name: "Delete member?" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps Tab inside the dialog", () => {
    render(<I18nProvider><Harness onClose={() => {}} /></I18nProvider>);
    const keep = screen.getByRole("button", { name: "Keep" });
    keep.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(screen.getByLabelText("Reason"));
  });
});
