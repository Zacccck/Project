"use client";

import { Hero } from "@/components/hero";
import { PromptPanel } from "@/components/prompt-panel";
import { AgentFeed } from "@/components/agent-feed";
import { CodeDisplay } from "@/components/code-display";
import { PlanReview } from "@/components/plan-review";
import { PreviewPanel } from "@/components/preview-panel";

export default function Home() {
  return (
    <>
      {/* HITL Plan Review Modal */}
      <PlanReview />

      <div className="max-w-[1200px] mx-auto px-6 pt-20 pb-16 sm:pt-28 sm:pb-20 flex flex-col gap-16">
        {/* Hero */}
        <Hero />

        {/* Workspace — Prompt + Agent Feed */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <PromptPanel />
          <AgentFeed />
        </div>

        {/* Generated Code */}
        <CodeDisplay />

        {/* Live Preview (shown after generation completes) */}
        <PreviewPanel />

        {/* Footer */}
        <footer className="text-center text-xs text-muted-foreground/60 pt-6 tracking-wide">
          Powered by LangGraph · GPT-5.4 · Gemini 3.1 Pro · Claude Opus 4.7
        </footer>
      </div>
    </>
  );
}
