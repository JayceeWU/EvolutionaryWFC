"use strict";
// Decode Go's JSON off the UI thread, streaming generations for the live comparisons.
const version = new URL(self.location.href).searchParams.get("v");
const assetURL = name => version ? `${name}?v=${encodeURIComponent(version)}` : name;

(async () => {
  importScripts(assetURL("wasm_exec.js"));
  const go = new Go();
  const response = await fetch(assetURL("ewfc.wasm"));
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  let result;
  if (WebAssembly.instantiateStreaming && response.headers.get("content-type") === "application/wasm") {
    result = await WebAssembly.instantiateStreaming(response, go.importObject);
  } else {
    result = await WebAssembly.instantiate(await response.arrayBuffer(), go.importObject);
  }
  const started = new Promise(resolve => self.addEventListener("ewfc-ready", resolve, { once: true }));
  const exited = go.run(result.instance).then(() => { throw new Error("the Go runtime stopped"); });
  await Promise.race([started, exited]);
  exited.catch(err => postMessage({ type: "worker-error", message: err.message }));
})().then(() => postMessage({ type: "ready" }),
  err => postMessage({ type: "worker-error", message: `Could not load ewfc.wasm (${err.message}). Serve this folder over HTTP; see README.` }));

self.onmessage = ({ data: params }) => {
  try {
    const reply = params.case === "e24" ? self.ewfcReplayE24(params.condition, params.seed) :
      self.ewfcRun(JSON.stringify(params), text =>
        postMessage({ type: "generation", generation: JSON.parse(text) }));
    const { run, error } = JSON.parse(reply);
    if (error) postMessage({ type: "error", message: error });
    else postMessage({ type: "result", run });
  } catch (err) {
    postMessage({ type: "error", message: err.message });
  }
};
