import { useState, useRef } from "react";
import { ArrowUp } from "lucide-react";
import "./Composer.css";

export default function Composer({ onSend, disabled }) {
  const [value, setValue] = useState("");
  const textareaRef = useRef(null);

  function handleInput(e) {
    setValue(e.target.value);
    const el = textareaRef.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = value.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setValue("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      handleSubmit(e);
    }
  }

  return (
    <form className="composer" onSubmit={handleSubmit}>
      <div className="composer-box">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleInput}
          onKeyDown={handleKeyDown}
          placeholder="Ask about your documents — e.g. “Show details of Ravi Kumar”"
          rows={1}
          disabled={disabled}
        />
        <button type="submit" className="composer-send" disabled={disabled || !value.trim()} aria-label="Send message">
          <ArrowUp size={16} />
        </button>
      </div>
      <p className="composer-hint">
        Answers are grounded only in your uploaded documents. If nothing matches, the assistant will say so.
      </p>
    </form>
  );
}
