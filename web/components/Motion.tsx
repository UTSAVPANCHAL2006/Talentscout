"use client";

// Two small motion helpers, no animation library:
//  <Reveal>  adds the class "in" the first time the element scrolls into view (CSS does the rest)
//  <CountUp> counts a number up from 0 when it scrolls into view
// Both respect "reduce motion": the content simply appears.

import { useEffect, useRef, useState } from "react";

function useInView<T extends Element>(): [React.RefObject<T | null>, boolean] {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } },
                                        { rootMargin: "0px 0px -8% 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [seen]);
  return [ref, seen];
}

export function Reveal({ children, className = "", delay = 0, as: Tag = "div" }:
  { children: React.ReactNode; className?: string; delay?: number; as?: "div" | "section" | "li" }) {
  const [ref, seen] = useInView<HTMLDivElement>();
  return (
    <Tag ref={ref as React.Ref<never>} className={`reveal ${seen ? "in" : ""} ${className}`}
         style={{ "--d": `${delay}ms` } as React.CSSProperties}>
      {children}
    </Tag>
  );
}

export function CountUp({ to, suffix = "", ms = 1100 }: { to: number; suffix?: string; ms?: number }) {
  const [ref, seen] = useInView<HTMLSpanElement>();
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!seen) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(to); return; }
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / ms);
      setN(Math.round(to * (1 - Math.pow(1 - p, 3))));   // ease-out
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [seen, to, ms]);
  return <span ref={ref}>{n}{suffix}</span>;
}
