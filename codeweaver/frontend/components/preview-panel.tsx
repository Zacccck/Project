"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import {
  Play,
  Square,
  Loader2,
  ExternalLink,
  Monitor,
  AlertCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useStore, AI_ENGINE_BASE } from "@/lib/store";

export function PreviewPanel() {
  const { projectId, showCode } = useStore();
  const [url, setUrl] = useState<string | null>(null);
  const [backendRunning, setBackendRunning] = useState<boolean | null>(null);
  const [backendError, setBackendError] = useState("");
  const [isLaunching, setIsLaunching] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [error, setError] = useState("");

  // Hide the panel until we have a completed project with code.
  if (!showCode || !projectId) return null;

  const handleLaunch = async () => {
    setIsLaunching(true);
    setError("");
    setBackendError("");
    setBackendRunning(null);
    try {
      const res = await fetch(`${AI_ENGINE_BASE}/project/${projectId}/preview`, {
        method: "POST",
      });
      if (!res.ok) {
        const body = await res.text();
        setError(`Launch failed (${res.status}). ${body.slice(0, 200)}`);
        return;
      }
      const data = await res.json();
      setUrl(data.url || null);
      setBackendRunning(Boolean(data.backend_running));
      setBackendError(data.backend_error || "");
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(`Could not reach preview service: ${msg}`);
    } finally {
      setIsLaunching(false);
    }
  };

  const handleStop = async () => {
    setIsStopping(true);
    try {
      await fetch(`${AI_ENGINE_BASE}/project/${projectId}/preview`, {
        method: "DELETE",
      });
    } catch {
      /* ignore — local state will reset below */
    } finally {
      setUrl(null);
      setBackendRunning(null);
      setBackendError("");
      setIsStopping(false);
      setError("");
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
    >
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 pb-3">
          <div className="flex items-center gap-3">
            <CardTitle className="text-xl flex items-center gap-2">
              <Monitor className="h-5 w-5 text-primary" />
              Live Preview
            </CardTitle>
            {url && (
              <div className="flex items-center gap-2">
                <Badge variant="secondary" className="gap-1">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse-glow" />
                  Frontend
                </Badge>
                <Badge
                  variant="secondary"
                  className={
                    backendRunning
                      ? "gap-1"
                      : "gap-1 border-amber-400/30 bg-amber-400/10 text-amber-300"
                  }
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      backendRunning
                        ? "bg-emerald-400 animate-pulse-glow"
                        : "bg-amber-400"
                    }`}
                  />
                  {backendRunning ? "Backend" : "Backend offline"}
                </Badge>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            {url && (
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex"
              >
                <Button variant="outline" size="sm" className="gap-2">
                  <ExternalLink className="h-4 w-4" />
                  Open in tab
                </Button>
              </a>
            )}
            {url ? (
              <Button
                variant="outline"
                size="sm"
                onClick={handleStop}
                disabled={isStopping}
                className="gap-2 border-destructive/30 text-destructive hover:bg-destructive/10"
              >
                {isStopping ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Square className="h-4 w-4" />
                )}
                Stop
              </Button>
            ) : (
              <Button
                size="sm"
                onClick={handleLaunch}
                disabled={isLaunching}
                className="gap-2"
              >
                {isLaunching ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Starting sandbox…
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4" />
                    Launch preview
                  </>
                )}
              </Button>
            )}
          </div>
        </CardHeader>

        <CardContent className="pt-0">
          {error && (
            <div className="flex items-start gap-2 text-sm text-destructive bg-destructive/10 border border-destructive/20 rounded-lg px-4 py-3 mb-3">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {url && backendRunning === false && (
            <div className="flex items-start gap-2 text-sm text-amber-300 bg-amber-400/5 border border-amber-400/20 rounded-lg px-4 py-3 mb-3">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
              <div className="flex-1">
                <p className="font-medium">Backend did not start — API calls will fail.</p>
                {backendError && (
                  <p className="text-xs opacity-80 mt-1 font-mono break-words">
                    {backendError}
                  </p>
                )}
              </div>
            </div>
          )}

          {url ? (
            <div className="rounded-xl overflow-hidden border border-border/40 bg-background">
              <iframe
                src={url}
                title="Generated app preview"
                className="w-full h-[640px] bg-white"
                sandbox="allow-scripts allow-same-origin allow-forms allow-popups"
              />
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-border/40 bg-secondary/20 px-6 py-12 text-sm text-muted-foreground">
              {isLaunching ? (
                <div className="flex flex-col items-center gap-3">
                  <Loader2 className="h-5 w-5 animate-spin text-primary" />
                  <p className="font-medium text-foreground">
                    Spinning up sandbox with Vite + Spring Boot…
                  </p>
                  <p className="text-xs opacity-60 text-center max-w-sm">
                    Cold starts take 2–3 minutes. Maven downloads Spring
                    dependencies on first run; subsequent calls are warm.
                  </p>
                </div>
              ) : (
                <div className="text-center space-y-2">
                  <p className="font-medium text-foreground text-base">
                    Run the generated app live — frontend + backend.
                  </p>
                  <p className="text-xs opacity-70 max-w-md mx-auto leading-relaxed">
                    Launch spins up an isolated sandbox running{" "}
                    <code className="text-[11px]">vite dev</code> and{" "}
                    <code className="text-[11px]">mvn spring-boot:run</code>.
                    API calls from the iframe proxy to the sandbox-local
                    backend.
                  </p>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
