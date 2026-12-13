import { useId } from "react";
import "./Brand.css";

export function InfinityMark({ className = "" }) {
  const gradientId = useId().replace(/:/g, "");
  return (
    <svg className={className} viewBox="0 0 72 40" role="img" aria-label="CONTENT OS infinity mark">
      <defs><linearGradient id={gradientId} x1="6" y1="8" x2="66" y2="32" gradientUnits="userSpaceOnUse"><stop stopColor="#19DCE8"/><stop offset=".5" stopColor="#1688F4"/><stop offset="1" stopColor="#7955E8"/></linearGradient></defs>
      <path d="M8 20c0-7 5-12 12-12 10 0 20 24 32 24 7 0 12-5 12-12S59 8 52 8C40 8 31 32 20 32 13 32 8 27 8 20Z" fill="none" stroke={`url(#${gradientId})`} strokeWidth="8" strokeLinecap="round" strokeLinejoin="round"/>
      <path d="M28 13.6c3.1 4.1 5.2 8 8 11.8" fill="none" stroke="#169AF1" strokeWidth="8" strokeLinecap="round"/>
    </svg>
  );
}

export function BrandLogo({ tone = "dark", compact = false }) {
  return <span className={`brand-logo brand-logo--${tone}${compact ? " brand-logo--compact" : ""}`}><InfinityMark /><span className="brand-wordmark"><strong>CONTENT</strong> <span>OS</span></span></span>;
}

export function PlatformIcon({ platform, className = "" }) {
  const gradientId = useId().replace(/:/g, "");
  if (platform === "LinkedIn") return (
    <svg className={className} viewBox="0 0 32 32" role="img" aria-label="LinkedIn"><rect width="32" height="32" rx="6" fill="#0A66C2"/><circle cx="8.2" cy="9.1" r="2.1" fill="#fff"/><path fill="#fff" d="M6.4 12.5H10V25H6.4zM12.4 12.5h3.5v1.7h.1c.5-.9 1.7-2.2 3.7-2.2 4 0 4.7 2.6 4.7 6V25h-3.7v-6.2c0-1.5 0-3.4-2.1-3.4s-2.4 1.6-2.4 3.3V25h-3.8z"/></svg>
  );
  return (
    <svg className={className} viewBox="0 0 32 32" role="img" aria-label="Instagram"><defs><linearGradient id={gradientId} x1="3" y1="29" x2="29" y2="3" gradientUnits="userSpaceOnUse"><stop stopColor="#FF9B32"/><stop offset=".45" stopColor="#F22D8D"/><stop offset="1" stopColor="#7047D7"/></linearGradient></defs><rect width="32" height="32" rx="7" fill={`url(#${gradientId})`}/><rect x="7.3" y="7.3" width="17.4" height="17.4" rx="5.2" fill="none" stroke="#fff" strokeWidth="2.3"/><circle cx="16" cy="16" r="4.2" fill="none" stroke="#fff" strokeWidth="2.3"/><circle cx="22.3" cy="9.9" r="1.35" fill="#fff"/></svg>
  );
}

const iconPaths = {
  Workspace: <><path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10.5V21h13V10.5M9.5 21v-6h5v6"/></>,
  "AI Crew": <><circle cx="12" cy="8" r="3"/><circle cx="6" cy="16" r="2.5"/><circle cx="18" cy="16" r="2.5"/><path d="M8 20c.8-3 7.2-3 8 0M9.5 10.5 7.3 14M14.5 10.5l2.2 3.5"/></>,
  "Content Studio": <><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/></>,
  Publishing: <><path d="m3 11 18-8-7.5 18-3-7Z"/><path d="m10.5 14 4-4"/></>,
  Analytics: <><path d="M4 20V12M10 20V7M16 20V10M22 20V4"/></>,
  Settings: <><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M19.1 4.9 17 7M7 17l-2.1 2.1"/></>,
  Calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 10h18"/></>,
  Bell: <><path d="M6 9a6 6 0 0 1 12 0c0 7 3 7 3 9H3c0-2 3-2 3-9"/><path d="M10 21h4"/></>,
};

export function NavIcon({ name, className = "" }) {
  return <svg className={className} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">{iconPaths[name] || iconPaths.Analytics}</svg>;
}
