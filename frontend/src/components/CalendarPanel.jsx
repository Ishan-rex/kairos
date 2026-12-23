import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { CalendarClock, MapPin, Plus, Trash2 } from "lucide-react";
import SpotlightCard from "./SpotlightCard";

export default function CalendarPanel({ events, onCreate, onDelete }) {
  const [title, setTitle] = useState("");
  const [startTime, setStartTime] = useState("");
  const [endTime, setEndTime] = useState("");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");

  async function handleAdd(e) {
    e.preventDefault();
    setError("");
    try {
      await onCreate({
        title,
        start_time: new Date(startTime).toISOString(),
        end_time: endTime ? new Date(endTime).toISOString() : null,
        location,
        description,
      });
      setTitle("");
      setStartTime("");
      setEndTime("");
      setLocation("");
      setDescription("");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="panel-scroll">
      {error && <div className="banner error">{error}</div>}

      <form className="form-grid" onSubmit={handleAdd}>
        <input
          className="input"
          placeholder="Event title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
        />
        <input
          className="input"
          placeholder="Location (optional)"
          value={location}
          onChange={(e) => setLocation(e.target.value)}
        />
        <div className="field" style={{ margin: 0 }}>
          <label>Start time</label>
          <input
            className="input"
            type="datetime-local"
            value={startTime}
            onChange={(e) => setStartTime(e.target.value)}
            required
          />
        </div>
        <div className="field" style={{ margin: 0 }}>
          <label>End time (optional)</label>
          <input
            className="input"
            type="datetime-local"
            value={endTime}
            onChange={(e) => setEndTime(e.target.value)}
          />
        </div>
        <textarea
          className="textarea full"
          rows={2}
          placeholder="Description (optional)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
        <div>
          <motion.button
            className="btn-vibrant btn-sm"
            type="submit"
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.96 }}
          >
            <Plus size={15} /> Schedule event
          </motion.button>
        </div>
      </form>

      {events.length === 0 ? (
        <p className="meta">No events scheduled. Create one here or ask KAIROS in chat.</p>
      ) : (
        <div className="cards-grid">
          <AnimatePresence>
            {events.map((ev) => (
              <motion.div
                key={ev.id}
                layout
                initial={{ opacity: 0, scale: 0.96 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.92 }}
                transition={{ duration: 0.25 }}
              >
                <SpotlightCard
                  className="card"
                  spotlightColor="rgba(56, 189, 248, 0.2)"
                  style={{ height: "100%" }}
                >
                  <div className="card-top">
                    <h4>{ev.title}</h4>
                    <button
                      type="button"
                      className="btn-icon"
                      title="Delete event"
                      onClick={() => onDelete(ev.id)}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                  <span className="meta icon-line">
                    <CalendarClock size={13} />
                    {new Date(ev.start_time).toLocaleString()}
                    {ev.end_time ? ` — ${new Date(ev.end_time).toLocaleTimeString()}` : ""}
                  </span>
                  {ev.location && (
                    <span className="meta icon-line">
                      <MapPin size={13} /> {ev.location}
                    </span>
                  )}
                  {ev.description && <p>{ev.description}</p>}
                  <span className="meta">Event #{ev.id}</span>
                </SpotlightCard>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
