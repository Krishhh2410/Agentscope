import { useEffect, useState } from "react";
import RunsList from "./RunsList";
import RunView from "./RunView";
import { QualityList, EvalView } from "./Quality";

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
  const evalId = hash.startsWith("#/quality/") ? hash.slice(10) : null;
  const quality = hash.startsWith("#/quality");
  return (
    <div className="shell">
      <header className="top">
        <a href="#/" className="brand"><span className="dot" />AgentScope</a>
        <span className="tag">flight recorder for AI agents</span>
        <nav className="nav">
          <a href="#/" className={!quality ? "on" : ""}>Runs</a>
          <a href="#/quality" className={quality ? "on" : ""}>Quality</a>
        </nav>
      </header>
      {evalId ? <EvalView id={evalId} /> : quality ? <QualityList /> : runId ? <RunView id={runId} /> : <RunsList />}
    </div>
  );
}
