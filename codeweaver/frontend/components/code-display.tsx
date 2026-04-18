"use client";

import { useState, useMemo, useCallback } from "react";
import dynamic from "next/dynamic";
import { motion } from "framer-motion";
import {
  Download,
  Copy,
  Check,
  FileCode2,
  FolderOpen,
  Loader2,
} from "lucide-react";
import JSZip from "jszip";
import { saveAs } from "file-saver";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { useStore, type GeneratedCode } from "@/lib/store";

// Lazy-load Monaco Editor to avoid SSR issues
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => (
    <div className="flex items-center justify-center h-full text-muted-foreground">
      <Loader2 className="h-5 w-5 animate-spin mr-2" />
      Loading editor...
    </div>
  ),
});

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function getLanguage(filename: string): string {
  if (filename.endsWith(".tsx") || filename.endsWith(".ts")) return "typescript";
  if (filename.endsWith(".jsx") || filename.endsWith(".js")) return "javascript";
  if (filename.endsWith(".java")) return "java";
  if (filename.endsWith(".css")) return "css";
  if (filename.endsWith(".json")) return "json";
  if (filename.endsWith(".html")) return "html";
  if (filename.endsWith(".xml") || filename.endsWith(".pom")) return "xml";
  if (filename.endsWith(".properties") || filename.endsWith(".yml") || filename.endsWith(".yaml"))
    return "yaml";
  return "plaintext";
}

function getBasename(filepath: string): string {
  return filepath.split("/").pop() || filepath;
}

// ---------------------------------------------------------------------------
// FileTree
// ---------------------------------------------------------------------------

function FileTree({
  files,
  selectedFile,
  onSelect,
}: {
  files: GeneratedCode;
  selectedFile: string | null;
  onSelect: (key: string, code: string) => void;
}) {
  const sections = useMemo(() => {
    const result: { label: string; icon: string; files: [string, string][] }[] =
      [];

    const fe = Object.entries(files.frontend || {});
    if (fe.length > 0) result.push({ label: "Frontend", icon: "🎨", files: fe });

    const be = Object.entries(files.backend || {});
    if (be.length > 0) result.push({ label: "Backend", icon: "⚙️", files: be });

    return result;
  }, [files]);

  return (
    <div className="flex flex-col gap-1 h-full overflow-y-auto overflow-x-hidden pr-1">
      {sections.map((section) => (
        <div key={section.label} className="mb-2 last:mb-0">
          <div className="flex items-center gap-1.5 px-2 py-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/80 sticky top-0 bg-card/95 backdrop-blur-sm z-10">
            <FolderOpen className="h-3 w-3" />
            {section.label}
          </div>
          {section.files.map(([path, code]) => {
            const key = `${section.label.toLowerCase()}:${path}`;
            const isSelected = selectedFile === key;

            return (
              <button
                key={key}
                onClick={() => onSelect(key, code)}
                title={path}
                className={cn(
                  "w-full flex items-center gap-2 px-2.5 py-1.5 text-[13px] rounded-md transition-colors duration-150 text-left",
                  isSelected
                    ? "bg-primary/15 text-primary font-medium"
                    : "text-muted-foreground hover:bg-card hover:text-foreground"
                )}
              >
                <FileCode2 className="h-3.5 w-3.5 shrink-0 opacity-60" />
                <span className="truncate">{getBasename(path)}</span>
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// CodeViewer (Monaco)
// ---------------------------------------------------------------------------

function CodeViewer({
  filename,
  code,
}: {
  filename: string;
  code: string;
}) {
  const [copied, setCopied] = useState(false);

  const language = getLanguage(filename);

  const handleCopy = useCallback(() => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }, [code]);

  return (
    <div className="flex flex-col h-full">
      {/* Tab bar */}
      <div className="flex items-center justify-between px-4 py-2.5 bg-[hsl(224_22%_8%)] border-b border-border/30">
        <span className="text-xs font-mono text-muted-foreground truncate">
          {filename}
        </span>
        <Button
          variant="ghost"
          size="sm"
          className="h-7 px-2 text-xs gap-1.5 text-muted-foreground hover:text-foreground"
          onClick={handleCopy}
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-400" /> Copied
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" /> Copy
            </>
          )}
        </Button>
      </div>

      {/* Editor */}
      <div className="flex-1 min-h-0">
        <MonacoEditor
          height="100%"
          language={language}
          value={code}
          theme="vs-dark"
          options={{
            readOnly: true,
            minimap: { enabled: false },
            fontSize: 13,
            fontFamily: "var(--font-mono), 'JetBrains Mono', monospace",
            lineNumbers: "on",
            scrollBeyondLastLine: false,
            wordWrap: "on",
            padding: { top: 12 },
            renderLineHighlight: "none",
            guides: { indentation: true },
          }}
        />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// ZIP Download
// ---------------------------------------------------------------------------

function useDownloadZip() {
  const [downloading, setDownloading] = useState(false);

  const download = useCallback(
    async (
      files: GeneratedCode,
      projectId: string
    ) => {
      setDownloading(true);
      try {
        const zip = new JSZip();

        // Frontend files + scaffolding
        if (files.frontend && Object.keys(files.frontend).length > 0) {
          const feFolder = zip.folder("frontend")!;
          Object.entries(files.frontend).forEach(([fp, code]) =>
            feFolder.file(fp, code)
          );

          // Scaffolding
          const isTS = Object.keys(files.frontend).some(
            (f) => f.endsWith(".tsx") || f.endsWith(".ts")
          );
          const ext = isTS ? "tsx" : "jsx";

          feFolder.file(
            "index.html",
            `<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/><title>Generated App</title></head>\n<body><div id="root"></div><script type="module" src="/src/main.${ext}"></script></body>\n</html>`
          );

          feFolder.file(
            `src/main.${ext}`,
            `import React from 'react';\nimport ReactDOM from 'react-dom/client';\nimport App from './App';\n\nReactDOM.createRoot(document.getElementById('root')${isTS ? "!" : ""}).render(\n  <React.StrictMode><App /></React.StrictMode>\n);`
          );

          feFolder.file(
            "package.json",
            JSON.stringify(
              {
                name: "generated-frontend",
                private: true,
                version: "1.0.0",
                type: "module",
                scripts: {
                  dev: "vite",
                  build: "vite build",
                  preview: "vite preview",
                },
                dependencies: { react: "^18.3.1", "react-dom": "^18.3.1" },
                devDependencies: {
                  "@vitejs/plugin-react": "^4.3.1",
                  vite: "^5.4.0",
                  ...(isTS
                    ? {
                        typescript: "^5.4.0",
                        "@types/react": "^18.3.0",
                        "@types/react-dom": "^18.3.0",
                      }
                    : {}),
                },
              },
              null,
              2
            )
          );

          feFolder.file(
            "vite.config.js",
            `import { defineConfig } from 'vite';\nimport react from '@vitejs/plugin-react';\n\nexport default defineConfig({\n  plugins: [react()],\n  server: {\n    port: 5173,\n    proxy: { '/api': { target: 'http://localhost:8080', changeOrigin: true } },\n  },\n});`
          );
        }

        // Backend files + scaffolding
        if (files.backend && Object.keys(files.backend).length > 0) {
          const beFolder = zip.folder("backend")!;
          Object.entries(files.backend).forEach(([fp, code]) =>
            beFolder.file(fp, code)
          );

          if (
            !Object.keys(files.backend).some(
              (f) =>
                f.includes("application.properties") ||
                f.includes("application.yml")
            )
          ) {
            beFolder.file(
              "src/main/resources/application.properties",
              "server.port=8080\nspring.application.name=generated-app"
            );
          }

          beFolder.file(
            "pom.xml",
            `<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">\n  <modelVersion>4.0.0</modelVersion>\n  <parent><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-parent</artifactId><version>3.2.5</version><relativePath/></parent>\n  <groupId>com.app</groupId><artifactId>generated-backend</artifactId><version>1.0.0</version>\n  <properties><java.version>17</java.version></properties>\n  <dependencies>\n    <dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId></dependency>\n    <dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-validation</artifactId></dependency>\n    <dependency><groupId>org.projectlombok</groupId><artifactId>lombok</artifactId><optional>true</optional></dependency>\n  </dependencies>\n  <build><plugins><plugin><groupId>org.springframework.boot</groupId><artifactId>spring-boot-maven-plugin</artifactId></plugin></plugins></build>\n</project>`
          );
        }

        // README
        zip.file(
          "README.md",
          `# Generated by CodeWeaver 2.0\n\n## Quick Start\n\n### Frontend\n\`\`\`bash\ncd frontend && npm install && npm run dev\n\`\`\`\n\n### Backend\n\`\`\`bash\ncd backend && mvn spring-boot:run\n\`\`\`\n`
        );

        const blob = await zip.generateAsync({ type: "blob" });
        saveAs(blob, `codeweaver-${projectId || "project"}.zip`);
      } catch (err) {
        console.error("ZIP generation failed:", err);
      } finally {
        setDownloading(false);
      }
    },
    []
  );

  return { download, downloading };
}

// ---------------------------------------------------------------------------
// Main CodeDisplay
// ---------------------------------------------------------------------------

export function CodeDisplay() {
  const { generatedCode, projectId, showCode, selectedFile, selectedCode, selectFile } =
    useStore();
  const { download, downloading } = useDownloadZip();

  const hasFiles =
    Object.keys(generatedCode.frontend).length > 0 ||
    Object.keys(generatedCode.backend).length > 0;

  if (!hasFiles && !showCode) return null;

  const fileCount =
    Object.keys(generatedCode.frontend).length +
    Object.keys(generatedCode.backend).length;

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5 }}
    >
      <Card className="overflow-hidden">
        <CardHeader>
          <div className="flex items-center justify-between gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <CardTitle>Generated Code</CardTitle>
              <Badge variant="secondary" className="text-xs">
                {fileCount} files
              </Badge>
            </div>
            <Button
              onClick={() => download(generatedCode, projectId)}
              disabled={downloading || !hasFiles}
              variant="outline"
              className="gap-2"
            >
              {downloading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Generating ZIP...
                </>
              ) : (
                <>
                  <Download className="h-4 w-4" />
                  Download ZIP
                </>
              )}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="pt-0">
          <div className="grid grid-cols-[240px_1fr] gap-4 h-[560px]">
            {/* File Tree */}
            <div className="bg-card/40 rounded-xl border border-border/30 p-2 min-h-0 overflow-hidden">
              <FileTree
                files={generatedCode}
                selectedFile={selectedFile}
                onSelect={selectFile}
              />
            </div>

            {/* Code Viewer */}
            <div className="rounded-xl overflow-hidden border border-border/30 bg-[hsl(224_22%_7%)] min-h-0">
              {selectedCode ? (
                <CodeViewer
                  filename={selectedFile?.split(":")[1] ?? "code"}
                  code={selectedCode}
                />
              ) : (
                <div className="flex items-center justify-center h-full text-muted-foreground text-sm">
                  <FileCode2 className="h-5 w-5 mr-2 opacity-50" />
                  Select a file to view its code
                </div>
              )}
            </div>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
