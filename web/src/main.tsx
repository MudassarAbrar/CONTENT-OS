import React from "react";
import { createRoot } from "react-dom/client";
import "./theme/tokens.css";
import "./theme/base.css";
import "./theme/tokens.css";
import "./theme/base.css";
import "./theme/background.css";
import "./theme/ui.css";
import "./theme/shell.css";
import "./landing/Landing.css";
import "./landing/RobotCircle.css";
import App from "./App";
import { initBackend } from "./lib/api";

initBackend();

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
