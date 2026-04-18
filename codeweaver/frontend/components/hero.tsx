"use client";

import { motion } from "framer-motion";
import { Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export function Hero() {
  return (
    <motion.header
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
      className="max-w-3xl text-center mx-auto pt-4"
    >
      <Badge
        variant="outline"
        className="mb-6 gap-1.5 border-primary/25 bg-primary/5 text-primary/90 px-3 py-1 text-[11px] font-medium tracking-wide"
      >
        <Sparkles className="h-3 w-3" />
        CodeWeaver 2.0
      </Badge>

      <h1 className="text-[44px] sm:text-[64px] font-semibold tracking-[-0.035em] leading-[1.05] text-foreground">
        Weave a full-stack app
        <br />
        <span className="bg-gradient-to-r from-primary via-sky-300 to-violet-400 bg-clip-text text-transparent">
          from a single idea.
        </span>
      </h1>

      <p className="mt-6 text-muted-foreground text-[17px] sm:text-[19px] leading-[1.55] max-w-2xl mx-auto tracking-[-0.005em]">
        Five AI agents collaborate in real time — PM, Frontend, Backend,
        Integrator, QA — to design, build, and verify production-ready code.
      </p>
    </motion.header>
  );
}
