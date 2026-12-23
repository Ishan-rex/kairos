import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.7/full/pyodide.mjs";

const INDEX_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.7/full/";
let pyodidePromise = null;

async function ensurePyodide(runId) {
  if (!pyodidePromise) {
    self.postMessage({
      id: runId,
      type: "status",
      message: "Downloading Python 3.14 WebAssembly runtime (first run only)...",
    });
    pyodidePromise = loadPyodide({ indexURL: INDEX_URL });
  }
  const py = await pyodidePromise;
  return py;
}

self.onmessage = async (event) => {
  const { id: runId, code, stdin = "" } = event.data || {};
  const started = performance.now();

  try {
    const py = await ensurePyodide(runId);

    py.setStdout({
      batched: (line) => self.postMessage({ id: runId, type: "stdout", text: line }),
    });
    py.setStderr({
      batched: (line) => self.postMessage({ id: runId, type: "stderr", text: line }),
    });

    try {
      self.postMessage({ id: runId, type: "status", message: "Checking imports..." });
      await py.loadPackagesFromImports(code);
    } catch (pkgErr) {
      self.postMessage({
        id: runId,
        type: "stderr",
        text: `[Note] Some imports could not be auto-loaded in browser WASM: ${pkgErr?.message || pkgErr}`,
      });
    }

    py.globals.set("_agentdesk_stdin", String(stdin).replace(/\r\n/g, "\n"));
    py.runPython("import io as _ad_io, sys as _ad_sys\n_ad_sys.stdin = _ad_io.StringIO(_agentdesk_stdin)\ndel _ad_io, _ad_sys, _agentdesk_stdin\n");

    self.postMessage({ id: runId, type: "status", message: "Executing Python in browser..." });
    const result = await py.runPythonAsync(code);
    if (result !== undefined && result !== null) {
      const repr = typeof result === "object" && result.toString ? result.toString() : String(result);
      if (repr && repr !== "None") {
        self.postMessage({ id: runId, type: "stdout", text: `=> ${repr}` });
      }
      if (typeof result === "object" && typeof result.destroy === "function") {
        result.destroy();
      }
    }

    self.postMessage({
      id: runId,
      type: "done",
      ok: true,
      elapsedMs: Math.round(performance.now() - started),
    });
  } catch (err) {
    self.postMessage({
      id: runId,
      type: "stderr",
      text: (() => { const m = err?.message || String(err); return m.includes('EOFError') || m.includes('Errno 29') || m.includes('I/O error') ? m + '\n[Hint] Script called input() / sys.stdin and ran out of input lines. Enter one value per line in the Stdin Input box in Studio, then click Run Python again.' : m; })(),
    });
    self.postMessage({
      id: runId,
      type: "done",
      ok: false,
      elapsedMs: Math.round(performance.now() - started),
    });
  }
};
