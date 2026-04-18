"use client";

import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  CheckCircle2,
  XCircle,
  FileText,
  Globe,
  Server,
  ArrowRight,
  MessageSquare,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useStore, API_BASE } from "@/lib/store";

export function PlanReview() {
  const { pendingPlan, showPlanReview, dismissPlanReview, projectId, addLog } =
    useStore();
  const [feedback, setFeedback] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  if (!showPlanReview || !pendingPlan) return null;

  const plan = pendingPlan as Record<string, unknown>;
  const projectName = (plan.project_name as string) || "Untitled";
  const description = (plan.description as string) || "";
  const techStack = (plan.tech_stack as Record<string, Record<string, string>>) || {};
  const fileStructure =
    (plan.file_structure as Record<string, string[]>) || {};
  const apiEndpoints =
    (plan.api_endpoints as Array<Record<string, string>>) || [];
  const implementationOrder = (plan.implementation_order as string[]) || [];

  const handleAction = async (action: "approve" | "reject") => {
    if (!projectId) {
      setErrorMsg("No active project. Please start a new generation first.");
      return;
    }

    setIsSubmitting(true);
    setErrorMsg("");
    try {
      const res = await fetch(`${API_BASE}/api/approve/${projectId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          feedback: action === "reject" ? feedback : "",
        }),
      });

      if (res.ok) {
        addLog({
          status: action === "approve" ? "INFO" : "FAIL",
          agent: "USER",
          message:
            action === "approve"
              ? "Plan approved ✅. Starting code generation..."
              : `Plan rejected. Feedback: ${feedback}`,
          timestamp: new Date().toISOString(),
        });
        dismissPlanReview();
      } else {
        const body = await res.text();
        // If the backend says the project is no longer awaiting approval
        // (e.g. a stale modal surfaced from an SSE replay after completion),
        // just dismiss the modal — there's nothing left for the user to act on.
        if (/not awaiting approval|already (completed|approved|rejected)/i.test(body)) {
          dismissPlanReview();
        } else {
          setErrorMsg(
            `Backend rejected the request (${res.status}). ${body.slice(0, 200)}`
          );
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setErrorMsg(`Could not reach backend: ${msg}`);
      console.error("Failed to send approval:", err);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.95, y: 20 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: 20 }}
          transition={{ duration: 0.3, ease: "easeOut" }}
          className="w-full max-w-2xl max-h-[85vh] overflow-y-auto"
        >
          <Card className="border-primary/20 shadow-2xl shadow-primary/10">
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <Badge
                    variant="thinking"
                    className="mb-2 gap-1"
                  >
                    <FileText className="h-3 w-3" />
                    Plan Review
                  </Badge>
                  <CardTitle className="text-xl">{projectName}</CardTitle>
                  <p className="text-sm text-muted-foreground mt-1">
                    {description}
                  </p>
                </div>
              </div>
            </CardHeader>

            <CardContent className="space-y-5 pt-2">
              {/* Tech Stack */}
              <div>
                <h4 className="text-sm font-bold text-foreground mb-2 flex items-center gap-2">
                  <Globe className="h-4 w-4 text-primary" />
                  Tech Stack
                </h4>
                <div className="grid grid-cols-2 gap-3">
                  {Object.entries(techStack).map(([side, techs]) => (
                    <div
                      key={side}
                      className="rounded-xl bg-secondary/50 border border-border/30 p-3"
                    >
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        {side}
                      </span>
                      <div className="mt-1.5 space-y-0.5">
                        {Object.entries(techs || {}).map(([key, val]) => (
                          <div
                            key={key}
                            className="text-sm flex justify-between"
                          >
                            <span className="text-muted-foreground">{key}</span>
                            <span className="font-medium text-foreground">
                              {val}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* File Structure */}
              <div>
                <h4 className="text-sm font-bold text-foreground mb-2 flex items-center gap-2">
                  <Server className="h-4 w-4 text-primary" />
                  File Structure
                </h4>
                <div className="grid grid-cols-2 gap-3">
                  {Object.entries(fileStructure).map(([side, files]) => (
                    <div
                      key={side}
                      className="rounded-xl bg-secondary/50 border border-border/30 p-3"
                    >
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        {side} ({files?.length || 0} files)
                      </span>
                      <ul className="mt-1.5 space-y-0.5">
                        {(files || []).map((f) => (
                          <li
                            key={f}
                            className="text-xs font-mono text-muted-foreground truncate"
                          >
                            {f}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </div>

              {/* API Endpoints */}
              {apiEndpoints.length > 0 && (
                <div>
                  <h4 className="text-sm font-bold text-foreground mb-2">
                    API Endpoints
                  </h4>
                  <div className="space-y-1.5">
                    {apiEndpoints.map((ep, i) => (
                      <div
                        key={i}
                        className="flex items-center gap-2 text-xs rounded-lg bg-secondary/50 px-3 py-2"
                      >
                        <Badge variant="secondary" className="text-[10px] px-1.5">
                          {ep.method}
                        </Badge>
                        <span className="font-mono text-foreground">
                          {ep.path}
                        </span>
                        <span className="text-muted-foreground ml-auto truncate max-w-[200px]">
                          {ep.description}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Implementation Order */}
              {implementationOrder.length > 0 && (
                <div>
                  <h4 className="text-sm font-bold text-foreground mb-2 flex items-center gap-2">
                    <ArrowRight className="h-4 w-4 text-primary" />
                    Implementation Steps
                  </h4>
                  <ol className="space-y-1">
                    {implementationOrder.map((step, i) => (
                      <li
                        key={i}
                        className="text-sm text-muted-foreground flex gap-2"
                      >
                        <span className="text-primary font-bold shrink-0">
                          {i + 1}.
                        </span>
                        {step.replace(/^Step \d+:\s*/, "")}
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              {/* Feedback (for rejection) */}
              <div>
                <h4 className="text-sm font-bold text-foreground mb-2 flex items-center gap-2">
                  <MessageSquare className="h-4 w-4 text-muted-foreground" />
                  Feedback (optional, used if rejecting)
                </h4>
                <Textarea
                  value={feedback}
                  onChange={(e) => setFeedback(e.target.value)}
                  placeholder="Add specific changes you'd like to see..."
                  rows={3}
                  className="min-h-[80px]"
                />
              </div>

              {/* Error banner */}
              {errorMsg && (
                <p className="text-sm text-destructive bg-destructive/10 border border-destructive/20 rounded-lg px-4 py-2.5">
                  {errorMsg}
                </p>
              )}

              {/* Action Buttons */}
              <div className="flex gap-3 pt-2 border-t border-border/30">
                <Button
                  onClick={() => handleAction("approve")}
                  disabled={isSubmitting}
                  className="flex-1 gap-2"
                  size="lg"
                >
                  {isSubmitting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4" />
                  )}
                  Approve & Generate
                </Button>
                <Button
                  onClick={() => handleAction("reject")}
                  disabled={isSubmitting}
                  variant="outline"
                  className="flex-1 gap-2 border-destructive/30 text-destructive hover:bg-destructive/10"
                  size="lg"
                >
                  <XCircle className="h-4 w-4" />
                  Reject & Revise
                </Button>
              </div>
            </CardContent>
          </Card>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
}
