"use client";

import { useRef } from "react";
import { motion } from "framer-motion";
import { Loader2, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { useStore, API_BASE } from "@/lib/store";

export function PromptPanel() {
  const {
    prompt,
    setPrompt,
    isLoading,
    setIsLoading,
    connectionState,
    setConnectionState,
    setErrorMessage,
    setProjectId,
    addLog,
    resetForNewGeneration,
  } = useStore();

  const eventSourceRef = useRef<EventSource | null>(null);
  // Track whether we've already seen a terminal event for this run. The backend
  // SSE re-streams the whole Redis history from id "0" on every reconnect, so
  // without this guard a transient network blip re-delivers old PLAN_REVIEW
  // events and reopens the modal for a project that's already completed.
  const hasTerminatedRef = useRef(false);
  const canSubmit = prompt.trim().length > 0 && !isLoading;

  const connectToProject = (id: string) => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    hasTerminatedRef.current = false;
    setConnectionState("connecting");
    const source = new EventSource(`${API_BASE}/api/stream/${id}`);

    source.addEventListener("agent_update", (event) => {
      let payload: Record<string, unknown> = { status: "INFO", agent: "SYSTEM", message: event.data };
      try {
        payload = JSON.parse(event.data);
      } catch {
        /* keep fallback */
      }

      // After a terminal event, anything arriving is a replay from SSE reconnect.
      // Log it for diagnostics but never act on it (no modal, no state changes).
      if (hasTerminatedRef.current) {
        return;
      }

      addLog({ ...payload as { status: string; agent: string; message: string }, timestamp: new Date().toISOString() });

      // HITL: When PM sends plan for review, show the plan review modal
      if (payload.status === "PLAN_REVIEW" && payload.data) {
        useStore.getState().setPendingPlan(payload.data as Record<string, unknown>);
      }

      if (payload.status === "COMPLETE" || payload.status === "ERROR") {
        setIsLoading(false);
        hasTerminatedRef.current = true;
        // Drop any lingering plan modal (e.g. user never approved before an error).
        useStore.getState().dismissPlanReview();
        // Close the stream so the browser doesn't auto-reconnect and replay events.
        source.close();
        setConnectionState("idle");
      }

      if (payload.status === "COMPLETE" || payload.status === "PASS") {
        // Fetch generated code
        const AI_BASE =
          process.env.NEXT_PUBLIC_AI_ENGINE_BASE || "http://localhost:8000";
        fetch(`${AI_BASE}/project/${id}/code`)
          .then((r) => r.json())
          .then((data) => {
            useStore.getState().setGeneratedCode({
              frontend: data.frontend_code || {},
              backend: data.backend_code || {},
            });
            useStore.getState().setShowCode(true);
          })
          .catch(console.error);
      }
    });

    source.onopen = () => setConnectionState("connected");

    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setConnectionState("idle");
      } else {
        setConnectionState("connecting");
      }
    };

    eventSourceRef.current = source;
  };

  const handleGenerate = async () => {
    resetForNewGeneration();
    setIsLoading(true);
    setErrorMessage("");

    try {
      const res = await fetch(`${API_BASE}/api/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt.trim() }),
      });

      if (!res.ok) throw new Error("Failed to start generation");

      const data = await res.json();
      setProjectId(data.projectId);
      connectToProject(data.projectId);

      addLog({
        status: "INFO",
        agent: "SYSTEM",
        message: "Generation started. Agents are warming up...",
        timestamp: new Date().toISOString(),
      });
    } catch {
      setConnectionState("error");
      setErrorMessage("Could not reach the backend. Check services and retry.");
      setIsLoading(false);
    }
  };

  const dotColor = {
    idle: "bg-muted-foreground/40",
    connecting: "bg-amber-400 animate-pulse",
    connected: "bg-emerald-400 animate-pulse-glow",
    error: "bg-red-400",
  }[connectionState];

  const dotLabel = {
    idle: "Idle",
    connecting: "Connecting...",
    connected: "Live",
    error: "Error",
  }[connectionState];

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, delay: 0.15 }}
    >
      <Card>
        <CardHeader>
          <CardTitle>Describe your app</CardTitle>
          <CardDescription>
            Be specific — mention users, workflows, and the data you care about.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Example: A hiring tracker that scores candidates, syncs with Slack, and exports weekly reports."
            rows={6}
          />

          <div className="flex items-center gap-4 flex-wrap">
            <Button
              size="lg"
              disabled={!canSubmit}
              onClick={handleGenerate}
              className="gap-2"
            >
              {isLoading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Generating...
                </>
              ) : (
                <>
                  <Zap className="h-4 w-4" />
                  Generate App
                </>
              )}
            </Button>

            <div className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <span className={`h-2.5 w-2.5 rounded-full ${dotColor}`} />
              {dotLabel}
            </div>
          </div>

          {useStore.getState().errorMessage && (
            <p className="text-sm text-destructive bg-destructive/10 border border-destructive/20 rounded-lg px-4 py-2.5">
              {useStore.getState().errorMessage}
            </p>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
