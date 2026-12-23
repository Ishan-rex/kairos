import { useRef } from "react";

export default function SpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(139, 92, 246, 0.22)",
  onClick,
  style,
  as: Tag = "div",
  ...rest
}) {
  const ref = useRef(null);

  function handleMove(e) {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    el.style.setProperty("--my", `${e.clientY - rect.top}px`);
    el.style.setProperty("--spot-color", spotlightColor);
  }

  return (
    <Tag
      ref={ref}
      className={`spotlight-card ${className}`}
      onMouseMove={handleMove}
      onClick={onClick}
      style={style}
      {...rest}
    >
      <div className="spotlight-glow" aria-hidden="true" />
      <div className="spotlight-content">{children}</div>
    </Tag>
  );
}
