import { useEffect, useState } from "react";
import RunsList from "./RunsList";
import RunView from "./RunView";

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  const hash = useHash();
  const runId = hash.startsWith("#/run/") ? hash.slice(6) : null;
  return (
    <div className="shell">
      <header className="top">
        <a href="#/" className="brand"><span className="dot" />AgentScope</a>
        <span className="tag">flight recorder for AI agents</span>
      </header>
      {runId ? <RunView id={runId} /> : <RunsList />}
    </div>
  );
}
