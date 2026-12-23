import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Search } from "lucide-react";

export default function CommandPalette({ open, onClose, actions }) {
  const [query, setQuery] = useState("");

  const filtered = actions.filter(
    (a) =>
      a.label.toLowerCase().includes(query.trim().toLowerCase()) ||
      (a.hint || "").toLowerCase().includes(query.trim().toLowerCase())
  );

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="modal-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          onClick={onClose}
        >
          <motion.div
            className="cmd-modal"
            initial={{ opacity: 0, y: -16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -12, scale: 0.96 }}
            transition={{ type: "spring", stiffness: 420, damping: 32 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="cmd-input-row">
              <Search size={16} className="muted-icon" />
              <input
                autoFocus
                className="cmd-input"
                placeholder="Jump to a tab or run an action..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && onClose()}
              />
              <kbd className="cmd-esc">ESC</kbd>
            </div>
            <div className="cmd-list">
              {filtered.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="cmd-item"
                  onClick={() => {
                    setQuery("");
                    onClose();
                    item.run();
                  }}
                >
                  <span>{item.label}</span>
                  {item.hint && <span className="cmd-hint">{item.hint}</span>}
                </button>
              ))}
              {filtered.length === 0 && (
                <p className="meta" style={{ padding: "14px" }}>
                  No matching commands.
                </p>
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
