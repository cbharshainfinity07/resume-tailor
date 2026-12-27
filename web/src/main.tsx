import "@fontsource-variable/geist";
import "@fontsource-variable/doto";
import "./styles.css";
import { MotionConfig } from "motion/react";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { AccountPanel } from "./AccountPanel";
import { Home } from "./Home";
import { KeyPanel } from "./KeyPanel";
import { Privacy } from "./Privacy";
import { StoreProvider } from "./store";
import { Studio } from "./Studio";

export function open(path: string) {
  history.pushState(null, "", path);
  dispatchEvent(new PopStateEvent("popstate"));
  scrollTo({ top: 0, behavior: "instant" });
}

function App() {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const change = () => setPath(location.pathname);
    addEventListener("popstate", change);
    return () => removeEventListener("popstate", change);
  }, []);
  const studio = path.startsWith("/studio"), privacy = path === "/privacy";
  useEffect(() => { document.title = studio ? "Studio | Resume Tailor" : privacy ? "Your data | Resume Tailor" : "Resume Tailor"; }, [studio, privacy]);
  return studio ? <Studio /> : privacy ? <Privacy /> : <Home />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <StoreProvider>
        <App />
        <KeyPanel />
        <AccountPanel />
      </StoreProvider>
    </MotionConfig>
  </StrictMode>,
);
