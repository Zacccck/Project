import { useState, useMemo } from "react";
import "./CodeDisplay.css";

/**
 * CodeDisplay component for showing generated code with syntax highlighting.
 * Uses Prism.js for highlighting (CDN loaded in index.html).
 */

// Simple syntax highlighting without external deps
const highlightCode = (code, language) => {
    // Basic keyword highlighting
    const keywords = {
        javascript: /\b(const|let|var|function|return|if|else|for|while|import|export|from|default|class|extends|new|this|async|await|try|catch)\b/g,
        java: /\b(public|private|protected|class|interface|extends|implements|return|if|else|for|while|import|package|void|static|final|new|this|try|catch|throw)\b/g,
        css: /\b(margin|padding|display|flex|grid|color|background|border|font|width|height|position|top|left|right|bottom)\b/g,
    };

    const strings = /(["'`])(?:(?!\1)[^\\]|\\.)*?\1/g;
    const comments = /(\/\/.*$|\/\*[\s\S]*?\*\/)/gm;

    let highlighted = code
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    // Highlight comments
    highlighted = highlighted.replace(comments, '<span class="comment">$1</span>');

    // Highlight strings
    highlighted = highlighted.replace(strings, '<span class="string">$&</span>');

    // Highlight keywords
    const langKeywords = keywords[language] || keywords.javascript;
    highlighted = highlighted.replace(langKeywords, '<span class="keyword">$&</span>');

    return highlighted;
};

const getLanguage = (filename) => {
    if (filename.endsWith(".java")) return "java";
    if (filename.endsWith(".css")) return "css";
    if (filename.endsWith(".json")) return "json";
    return "javascript";
};

const FileTree = ({ files, selectedFile, onSelect }) => {
    const tree = useMemo(() => {
        const result = { frontend: {}, backend: {} };

        Object.keys(files.frontend || {}).forEach(path => {
            result.frontend[path] = files.frontend[path];
        });

        Object.keys(files.backend || {}).forEach(path => {
            result.backend[path] = files.backend[path];
        });

        return result;
    }, [files]);

    return (
        <div className="file-tree">
            {Object.keys(tree.frontend).length > 0 && (
                <div className="folder">
                    <div className="folder-name">📁 Frontend</div>
                    <div className="folder-content">
                        {Object.keys(tree.frontend).map(path => (
                            <div
                                key={path}
                                className={`file-item ${selectedFile === `frontend:${path}` ? "selected" : ""}`}
                                onClick={() => onSelect(`frontend:${path}`, tree.frontend[path])}
                            >
                                📄 {path.split("/").pop()}
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {Object.keys(tree.backend).length > 0 && (
                <div className="folder">
                    <div className="folder-name">📁 Backend</div>
                    <div className="folder-content">
                        {Object.keys(tree.backend).map(path => (
                            <div
                                key={path}
                                className={`file-item ${selectedFile === `backend:${path}` ? "selected" : ""}`}
                                onClick={() => onSelect(`backend:${path}`, tree.backend[path])}
                            >
                                📄 {path.split("/").pop()}
                            </div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
};

const CodeViewer = ({ filename, code, onCopy }) => {
    const [copied, setCopied] = useState(false);

    const language = getLanguage(filename);
    const highlighted = highlightCode(code, language);

    const handleCopy = () => {
        navigator.clipboard.writeText(code);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
        onCopy?.();
    };

    return (
        <div className="code-viewer">
            <div className="code-header">
                <span className="filename">{filename}</span>
                <div className="code-actions">
                    <button onClick={handleCopy} className="copy-btn">
                        {copied ? "✓ Copied" : "📋 Copy"}
                    </button>
                </div>
            </div>
            <pre className="code-content">
                <code dangerouslySetInnerHTML={{ __html: highlighted }} />
            </pre>
        </div>
    );
};

export default function CodeDisplay({ files, projectId, onDownload }) {
    const [selectedFile, setSelectedFile] = useState(null);
    const [selectedCode, setSelectedCode] = useState("");

    const hasFiles =
        Object.keys(files?.frontend || {}).length > 0 ||
        Object.keys(files?.backend || {}).length > 0;

    const handleSelect = (fileKey, code) => {
        setSelectedFile(fileKey);
        setSelectedCode(code);
    };

    const handleDownloadAll = () => {
        // Create a simple text dump for now
        // In production, this would generate a ZIP file
        let content = "# Generated by CodeWeaver\n\n";

        if (files?.frontend) {
            content += "## Frontend Files\n\n";
            Object.entries(files.frontend).forEach(([path, code]) => {
                content += `### ${path}\n\`\`\`\n${code}\n\`\`\`\n\n`;
            });
        }

        if (files?.backend) {
            content += "## Backend Files\n\n";
            Object.entries(files.backend).forEach(([path, code]) => {
                content += `### ${path}\n\`\`\`\n${code}\n\`\`\`\n\n`;
            });
        }

        const blob = new Blob([content], { type: "text/markdown" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `codeweaver-${projectId || "project"}.md`;
        a.click();
        URL.revokeObjectURL(url);

        onDownload?.();
    };

    if (!hasFiles) {
        return (
            <div className="code-display empty">
                <div className="empty-state">
                    <h3>💻 No code generated yet</h3>
                    <p>Start a generation to see your code here.</p>
                </div>
            </div>
        );
    }

    return (
        <div className="code-display">
            <div className="code-display-header">
                <h2>Generated Code</h2>
                <button onClick={handleDownloadAll} className="download-btn">
                    ⬇️ Download All
                </button>
            </div>

            <div className="code-display-content">
                <FileTree
                    files={files}
                    selectedFile={selectedFile}
                    onSelect={handleSelect}
                />

                <div className="code-panel">
                    {selectedCode ? (
                        <CodeViewer
                            filename={selectedFile?.split(":")[1] || "code"}
                            code={selectedCode}
                        />
                    ) : (
                        <div className="no-file-selected">
                            <p>👈 Select a file to view its code</p>
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}
