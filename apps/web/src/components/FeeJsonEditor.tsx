"use client";

import Editor, { loader } from "@monaco-editor/react";
import { useEffect, useState } from "react";

/**
 * Monaco, loaded from the local `monaco-editor` package (never a CDN) and only in the browser.
 * Validation is done by the caller against fee_rules.schema.json; this component only edits.
 */
let configured: Promise<void> | null = null;
function configure(): Promise<void> {
  // Monaco's language services run in web workers bundled from the local package.
  (self as unknown as { MonacoEnvironment: unknown }).MonacoEnvironment = {
    getWorker(_id: string, label: string) {
      if (label === "json") {
        return new Worker(new URL("monaco-editor/language/json/json.worker.js", import.meta.url), {
          type: "module",
        });
      }
      return new Worker(new URL("monaco-editor/editor/editor.worker.js", import.meta.url), { type: "module" });
    },
  };
  configured ??= import("monaco-editor").then((monaco) => {
    loader.config({ monaco });
  });
  return configured;
}

export default function FeeJsonEditor({
  value,
  onChange,
  readOnly,
}: {
  value: string;
  onChange: (v: string) => void;
  readOnly?: boolean;
}) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let live = true;
    configure().then(() => live && setReady(true));
    return () => {
      live = false;
    };
  }, []);
  if (!ready) return <div className="editor-loading">Loading editor…</div>;
  return (
    <div className="editor" data-testid="fee-editor">
      <Editor
        height="520px"
        defaultLanguage="json"
        value={value}
        onChange={(v) => onChange(v ?? "")}
        options={{ readOnly, minimap: { enabled: false }, fontSize: 13, tabSize: 2, scrollBeyondLastLine: false }}
      />
    </div>
  );
}
