import { useEffect, useState } from "react";

export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  return path;
}

export function campaignIdFromPath(path: string): string | null {
  const m = path.match(/^\/campaigns\/([^/]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}
