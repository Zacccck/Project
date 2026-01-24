import { useEffect, useMemo, useRef, useState } from "react";
import { Client } from "@stomp/stompjs";
import SockJS from "sockjs-client/dist/sockjs";
import CodeDisplay from "./CodeDisplay";
import "./CodeDisplay.css";

const apiBase = import.meta.env.VITE_API_BASE || "http://localhost:8080";
const wsBase = import.meta.env.VITE_WS_BASE || "http://localhost:8080";
const aiEngineBase = import.meta.env.VITE_AI_ENGINE_BASE || "http://localhost:8000";

const statusLabels = {
  THINKING: "Thinking",
  PASS: "Pass",
  FAIL: "Fail",
  INFO: "Info",
  COMPLETE: "Complete",
  ERROR: "Error"
};

export default function App() {
  const [prompt, setPrompt] = useState("");
  const [logs, setLogs] = useState([]);
  const [projectId, setProjectId] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [connectionState, setConnectionState] = useState("idle");
  const [errorMessage, setErrorMessage] = useState("");
  const [generatedCode, setGeneratedCode] = useState({ frontend: {}, backend: {} });
  const [showCode, setShowCode] = useState(false);
  const clientRef = useRef(null);
  const logsEndRef = useRef(null);

  const canSubmit = prompt.trim().length > 0 && !isLoading;

  const connectionLabel = useMemo(() => {
    if (connectionState === "connected") return "Live";
    if (connectionState === "connecting") return "Connecting";
    if (connectionState === "error") return "Error";
    return "Idle";
  }, [connectionState]);

  // Auto-scroll logs
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs]);

  useEffect(() => {
    return () => {
      if (clientRef.current) {
        clientRef.current.deactivate();
      }
    };
  }, []);

  const fetchGeneratedCode = async (id) => {
    try {
      const response = await fetch(`${aiEngineBase}/project/${id}/code`);
      if (response.ok) {
        const data = await response.json();
        setGeneratedCode({
          frontend: data.frontend_code || {},
          backend: data.backend_code || {}
        });
        setShowCode(true);
      }
    } catch (err) {
      console.error("Failed to fetch generated code:", err);
    }
  };

  const connectToProject = (id) => {
    if (clientRef.current) {
      clientRef.current.deactivate();
    }

    const client = new Client({
      webSocketFactory: () => new SockJS(`${wsBase}/ws`),
      reconnectDelay: 5000,
      onConnect: () => {
        setConnectionState("connected");
        client.subscribe(`/topic/progress/${id}`, (message) => {
          let payload = { status: "INFO", agent: "SYSTEM", message: message.body };
          try {
            payload = JSON.parse(message.body);
          } catch (err) {
            // Keep fallback payload when non-JSON arrives.
          }

          setLogs((prev) => [
            ...prev,
            { ...payload, timestamp: new Date().toISOString() }
          ]);

          // When complete, fetch the generated code
          if (payload.status === "COMPLETE" || payload.status === "PASS") {
            setTimeout(() => fetchGeneratedCode(id), 500);
          }
        });
      },
      onStompError: () => {
        setConnectionState("error");
        setErrorMessage("WebSocket error. Please retry.");
      }
    });

    setConnectionState("connecting");
    client.activate();
    clientRef.current = client;
  };

  const handleGenerate = async () => {
    setErrorMessage("");
    setLogs([]);
    setProjectId("");
    setIsLoading(true);
    setGeneratedCode({ frontend: {}, backend: {} });
    setShowCode(false);

    try {
      const response = await fetch(`${apiBase}/api/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt.trim() })
      });

      if (!response.ok) {
        throw new Error("Failed to start generation");
      }

      const data = await response.json();
      setProjectId(data.projectId);
      connectToProject(data.projectId);
      setLogs((prev) => [
        ...prev,
        {
          status: "INFO",
          agent: "SYSTEM",
          message: "Generation started. Waiting for agents...",
          timestamp: new Date().toISOString()
        }
      ]);
    } catch (err) {
      setConnectionState("error");
      setErrorMessage("Could not reach the backend. Check services and retry.");
    } finally {
      setIsLoading(false);
    }
  };

  const hasCode =
    Object.keys(generatedCode.frontend).length > 0 ||
    Object.keys(generatedCode.backend).length > 0;

  return (
    <div className="app">
      <header className="hero">
        <div className="badge">CodeWeaver</div>
        <h1>Weave a full stack app from a single idea.</h1>
        <p>
          Multi-agent orchestration, real-time streaming, and a hybrid stack that
          stays transparent while it builds.
        </p>
      </header>

      <main className="workspace">
        <section className="panel input-panel">
          <h2>Describe your app</h2>
          <p className="hint">
            Be specific. Mention users, workflows, and the data you care about.
          </p>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Example: A hiring tracker that scores candidates, syncs with Slack, and exports weekly reports."
            rows={7}
          />
          <div className="actions">
            <button type="button" disabled={!canSubmit} onClick={handleGenerate}>
              {isLoading ? "Launching..." : "Generate App"}
            </button>
            <div className={`connection ${connectionState}`}>
              <span className="dot" />
              {connectionLabel}
            </div>
          </div>
          {errorMessage ? <div className="error">{errorMessage}</div> : null}
        </section>

        <section className="panel stream-panel">
          <div className="stream-header">
            <div>
              <h2>Live Agent Feed</h2>
              <p className="hint">Streaming updates from PM, Frontend, Backend, QA.</p>
            </div>
            <div className="project-id">
              <span>Project</span>
              <strong>{projectId || "-"}</strong>
            </div>
          </div>
          <div className="stream">
            {logs.length === 0 ? (
              <div className="empty">
                <h3>No updates yet</h3>
                <p>Start a run to watch agents collaborate in real time.</p>
              </div>
            ) : (
              <>
                {logs.map((log, index) => (
                  <div
                    key={`${log.timestamp}-${index}`}
                    className="log-item"
                    style={{ animationDelay: `${index * 0.04}s` }}
                  >
                    <div className={`status-chip ${log.status?.toLowerCase() || "info"}`}>
                      {statusLabels[log.status] || "Info"}
                    </div>
                    <div className="log-content">
                      <div className="log-meta">
                        <span>{log.agent}</span>
                        <span>{new Date(log.timestamp).toLocaleTimeString()}</span>
                      </div>
                      <div className="log-message">{log.message}</div>
                    </div>
                  </div>
                ))}
                <div ref={logsEndRef} />
              </>
            )}
          </div>
        </section>
      </main>

      {/* Code Display Section */}
      {(hasCode || showCode) && (
        <section className="panel code-section">
          <CodeDisplay
            files={generatedCode}
            projectId={projectId}
          />
        </section>
      )}

      <footer className="footer">
        <span>Built for rapid MVPs with Spring Boot, FastAPI, and LangGraph.</span>
      </footer>
    </div>
  );
}
