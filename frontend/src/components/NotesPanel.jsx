import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Plus, Search, Trash2 } from "lucide-react";
import MarkdownView from "./MarkdownView";
import SpotlightCard from "./SpotlightCard";

export default function NotesPanel({ notes, onSearch, onCreate, onDelete }) {
  const [query, setQuery] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [error, setError] = useState("");

  async function handleAdd(e) {
    e.preventDefault();
    setError("");
    try {
      const tags = tagsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await onCreate({ title, content, tags });
      setTitle("");
      setContent("");
      setTagsText("");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="panel-scroll">
      <div className="toolbar">
        <div className="search-wrap">
          <Search size={14} className="muted-icon" />
          <input
            className="search-input"
            placeholder="Search notes..."
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              onSearch(e.target.value);
            }}
          />
        </div>
      </div>

      {error && <div className="banner error">{error}</div>}

      <form className="form-grid" onSubmit={handleAdd}>
        <input
          className="input"
          placeholder="Note title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
        />
        <input
          className="input"
          placeholder="Tags (comma-separated, e.g. fastapi, sql)"
          value={tagsText}
          onChange={(e) => setTagsText(e.target.value)}
        />
        <textarea
          className="textarea full"
          rows={3}
          placeholder="Note content (Markdown supported)..."
          value={content}
          onChange={(e) => setContent(e.target.value)}
          required
        />
        <div>
          <motion.button
            className="btn-vibrant btn-sm"
            type="submit"
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.96 }}
          >
            <Plus size={15} /> Add note
          </motion.button>
        </div>
      </form>

      {notes.length === 0 ? (
        <p className="meta">No notes yet. Add one here or ask the agent to save one from chat.</p>
      ) : (
        <div className="cards-grid">
          <AnimatePresence>
            {notes.map((note) => (
              <motion.div
                key={note.id}
                layout
                initial={{ opacity: 0, scale: 0.96 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.92 }}
                transition={{ duration: 0.25 }}
              >
                <SpotlightCard className="card" style={{ height: "100%" }}>
                  <div className="card-top">
                    <h4>{note.title}</h4>
                    <button
                      type="button"
                      className="btn-icon"
                      title="Delete note"
                      onClick={() => onDelete(note.id)}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                  <MarkdownView content={note.content} />
                  {note.tags?.length > 0 && (
                    <div className="tags">
                      {note.tags.map((tag) => (
                        <span key={tag} className="tag">
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                  <span className="meta">
                    #{note.id} · Updated {new Date(note.updated_at).toLocaleString()}
                  </span>
                </SpotlightCard>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
