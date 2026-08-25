import type { ReactNode } from "react";

export type IconName =
  | "network" | "plus" | "compose" | "star" | "plan" | "database"
  | "plug" | "shield" | "upload" | "brain" | "chart" | "insight"
  | "source" | "link" | "paperclip" | "globe" | "send" | "spark"
  | "thumb-up" | "thumb-down" | "copy" | "refresh" | "expand" | "chevron";

export default function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const common = {
    width: size, height: size, viewBox: "0 0 24 24", fill: "none",
    stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const, "aria-hidden": true,
  };
  const drawings: Record<IconName, ReactNode> = {
    network: <><circle cx="12" cy="4" r="2.2"/><circle cx="5" cy="9" r="2.2"/><circle cx="19" cy="9" r="2.2"/><circle cx="8" cy="19" r="2.2"/><circle cx="16" cy="19" r="2.2"/><path d="m10.3 5.3-3.5 2.4m6.9-2.4 3.5 2.4M6.1 11l1.2 5.8M17.9 11l-1.2 5.8M10.2 19h3.6M7.2 10.1l9.6 0M12 6.2v9.6"/></>,
    plus: <path d="M12 5v14M5 12h14"/>,
    compose: <><rect x="5" y="5" width="12" height="14" rx="2"/><path d="m12 12 7-7m-3 0h3v3"/></>,
    star: <path d="m12 3 2.6 5.25 5.8.85-4.2 4.1 1 5.8-5.2-2.75L6.8 19l1-5.8-4.2-4.1 5.8-.85L12 3Z"/>,
    plan: <><path d="M6 4h12v16H6z"/><path d="M9 2v4m6-4v4M9 10h6m-6 4h4"/></>,
    database: <><ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v6c0 1.7 3.1 3 7 3s7-1.3 7-3V5M5 11v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/></>,
    plug: <path d="M9 3v6m6-6v6m-8 0h10v2a5 5 0 0 1-5 5v5m0 0H9m3 0h3"/>,
    shield: <><path d="M12 3 5 6v5c0 4.6 2.8 8 7 10 4.2-2 7-5.4 7-10V6l-7-3Z"/><path d="m9 12 2 2 4-5"/></>,
    upload: <><path d="M7 18H5a4 4 0 0 1-.5-8A6 6 0 0 1 16 7.5a4.5 4.5 0 0 1 1.5 8.75"/><path d="M12 20V10m-4 4 4-4 4 4"/></>,
    brain: <><path d="M9.5 4a3 3 0 0 0-4.7 3.3A3.5 3.5 0 0 0 4 14a3 3 0 0 0 5.5 2M14.5 4a3 3 0 0 1 4.7 3.3A3.5 3.5 0 0 1 20 14a3 3 0 0 1-5.5 2"/><path d="M9.5 4v16m5-16v16M7 10h2.5m5 0H17M7 15h2.5m5 0H17"/></>,
    chart: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 16 3-4 3 2 4-6m0 0v4m0-4h-4"/></>,
    insight: <><circle cx="12" cy="7" r="3"/><circle cx="5.5" cy="15" r="2.5"/><circle cx="18.5" cy="15" r="2.5"/><path d="M9.5 9 7 13m7.5-4 2.5 4M8 17h8"/></>,
    source: <><circle cx="8" cy="8" r="3"/><circle cx="16.5" cy="7" r="2.5"/><circle cx="16" cy="17" r="3"/><path d="m10.5 9.5 3.7-1m-4.1 2 4 4.1M5.2 11l-1.7 5h7"/></>,
    link: <><path d="M9.5 14.5 14.5 9"/><path d="M7.5 17H6a4 4 0 0 1 0-8h3m7.5-2H18a4 4 0 0 1 0 8h-3"/></>,
    paperclip: <path d="m9 12 5.5-5.5a3 3 0 0 1 4.2 4.2L11 18.4a5 5 0 0 1-7.1-7.1l7.4-7.4M7 14l7-7"/>,
    globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></>,
    send: <path d="m5 12 13-7-4 14-3-6-6-1Zm6 1 7-8"/>,
    spark: <><path d="m12 3 1.2 4.8L18 9l-4.8 1.2L12 15l-1.2-4.8L6 9l4.8-1.2L12 3Z"/><path d="m18.5 15 .6 2.4 2.4.6-2.4.6-.6 2.4-.6-2.4-2.4-.6 2.4-.6.6-2.4Z"/></>,
    "thumb-up": <path d="M7 10v10H3V10h4Zm0 9h9.5a2 2 0 0 0 2-1.6l1.2-6A2 2 0 0 0 17.8 9H14l.7-3.1A2.4 2.4 0 0 0 12.3 3L7 10"/>,
    "thumb-down": <path d="M7 14V4H3v10h4Zm0-9h9.5a2 2 0 0 1 2 1.6l1.2 6a2 2 0 0 1-1.9 2.4H14l.7 3.1a2.4 2.4 0 0 1-2.4 2.9L7 14"/>,
    copy: <><rect x="8" y="8" width="11" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h2"/></>,
    refresh: <path d="M20 6v5h-5M4 18v-5h5m9.3-4A7 7 0 0 0 6 6.8L4 11m16 2-2 4.2A7 7 0 0 1 5.7 15"/>,
    expand: <path d="M8 3H3v5m13-5h5v5M8 21H3v-5m13 5h5v-5"/>,
    chevron: <path d="m8 10 4 4 4-4"/>,
  };
  return <svg {...common}>{drawings[name]}</svg>;
}
