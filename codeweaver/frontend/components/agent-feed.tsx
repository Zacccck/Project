"use client";

import { useEffect, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Radio } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { useStore, type AgentLog } from "@/lib/store";

const STATUS_LABELS: Record<string, string> = {
  THINKING: "Thinking",
  STREAMING: "Streaming",
  PASS: "Pass",
  FAIL: "Fail",
  INFO: "Info",
  COMPLETE: "Complete",
  ERROR: "Error",
  PLAN_REVIEW: "Review",
};

const AGENT_COLORS: Record<string, string> = {
  PM: "text-sky-400",
  FRONTEND: "text-violet-400",
  BACKEND: "text-orange-400",
  INTEGRATOR: "text-teal-400",
  QA: "text-emerald-400",
  SYSTEM: "text-muted-foreground",
};

function LogEntry({ log, index }: { log: AgentLog; index: number }) {
  const statusKey = log.status?.toLowerCase() || "info";
  const variant = statusKey as
    | "thinking"
    | "streaming"
    | "pass"
    | "fail"
    | "info"
    | "complete"
    | "error";

  return (
    <motion.div
      initial={{ opacity: 0, y: 8, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.3, delay: Math.min(index * 0.03, 0.3) }}
      className="flex gap-3 p-3 rounded-xl bg-card/50 border border-border/30 hover:bg-card/80 transition-colors"
    >
      <Badge variant={variant} className="h-6 min-w-[70px] justify-center shrink-0">
        {STATUS_LABELS[log.status] ?? "Info"}
      </Badge>

      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground mb-1">
          <span className={`font-bold ${AGENT_COLORS[log.agent] ?? ""}`}>
            {log.agent}
          </span>
          <span className="font-mono tabular-nums">
            {new Date(log.timestamp).toLocaleTimeString()}
          </span>
        </div>
        <p className="text-sm text-foreground/90 break-words leading-relaxed">
          {log.message}
        </p>
      </div>
    </motion.div>
  );
}

export function AgentFeed() {
  const { logs, projectId } = useStore();
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [logs]);

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, delay: 0.25 }}
    >
      <Card className="flex flex-col h-full">
        <CardHeader>
          <div className="flex items-start justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Radio className="h-4 w-4 text-primary" />
                Live Agent Feed
              </CardTitle>
              <CardDescription>
                Streaming updates from PM, Frontend, Backend, Integrator, QA.
              </CardDescription>
            </div>
            {projectId && (
              <div className="text-right shrink-0">
                <span className="text-xs text-muted-foreground block">Project</span>
                <span className="text-xs font-mono font-bold text-foreground truncate max-w-[140px] block">
                  {projectId.slice(0, 8)}...
                </span>
              </div>
            )}
          </div>
        </CardHeader>

        <CardContent className="flex-1 pt-0">
          <div
            ref={scrollRef}
            className="flex flex-col gap-2.5 max-h-[440px] overflow-y-auto pr-1"
          >
            {logs.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-48 text-center text-muted-foreground border border-dashed border-border/40 rounded-xl">
                <h3 className="font-semibold text-base mb-1">No updates yet</h3>
                <p className="text-sm">
                  Start a run to watch agents collaborate in real time.
                </p>
              </div>
            ) : (
              <AnimatePresence mode="popLayout">
                {logs.map((log, i) => (
                  <LogEntry
                    key={`${log.timestamp}-${i}`}
                    log={log}
                    index={i}
                  />
                ))}
              </AnimatePresence>
            )}
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
