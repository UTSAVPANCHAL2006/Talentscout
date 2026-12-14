// A small set of 16px line icons (inline SVG, no icon library), drawn on one grid
// with one stroke width so they read as a family.

const PATHS = {
  text: "M3 4h10M3 8h10M3 12h6",
  chat: "M3 3.5h10v7H7l-3 2.5v-2.5H3z",
  map: "M2.5 4 6 2.5l4 1.5 3.5-1.5v9.5L10 13.5 6 12l-3.5 1.5zM6 2.5V12M10 4v9.5",
  eye: "M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8zM8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  download: "M8 2.5v7.5M4.5 6.5 8 10l3.5-3.5M3 13.5h10",
  layers: "M8 2 14 5 8 8 2 5zM2 8l6 3 6-3M2 11l6 3 6-3",
  gauge: "M2.5 11a5.5 5.5 0 1 1 11 0M8 11l2.5-3.5",
  expand: "M9.5 2.5h4v4M6.5 13.5h-4v-4M13.5 2.5 9 7M2.5 13.5 7 9",
  merge: "M4 2.5v3a3 3 0 0 0 3 3h2a3 3 0 0 1 3 3v2M12 2.5v3a3 3 0 0 1-1 2.2M4 13.5v-2",
  sigma: "M12 3H4l4.5 5L4 13h8",
  doc: "M4 1.5h5.5L12.5 4.5V14.5h-8.5zM9.5 1.5v3h3M6 8h4.5M6 10.5h4.5",
  check: "M3.5 8.5 6.5 11.5 12.5 4.5",
  pause: "M6 4v8M10 4v8",
  spark: "M8 1.5v4M8 10.5v4M1.5 8h4M10.5 8h4M3.5 3.5l2 2M10.5 10.5l2 2M12.5 3.5l-2 2M5.5 10.5l-2 2",
  users: "M6 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM1.5 13.5c0-2.5 2-4 4.5-4s4.5 1.5 4.5 4M11 3a2.3 2.3 0 0 1 0 4.4M12.5 9.7c1.3.6 2 1.9 2 3.8",
  coin: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM10 5.8C9.6 5.2 8.9 5 8 5c-1.2 0-2 .6-2 1.5C6 8.6 10 7.4 10 9.5c0 .9-.8 1.5-2 1.5-1 0-1.7-.3-2.1-1M8 3.8V5M8 11v1.2",
  chart: "M2.5 13.5h11M4.5 11V8M8 11V4.5M11.5 11V6.5",
  building: "M3 14V2.5h6.5V14M9.5 6H13v8M5 5h2M5 7.5h2M5 10h2M2 14h12",
  info: "M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM8 7.5V11M8 5v.2",
  arrow: "M3 8h10M9 4l4 4-4 4",
} as const;

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 16, className }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5}
         strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  );
}
