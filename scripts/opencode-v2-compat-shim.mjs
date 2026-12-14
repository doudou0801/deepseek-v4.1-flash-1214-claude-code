#!/usr/bin/env node
/**
 * opencode-v2-compat-shim.mjs
 *
 * Drop-in PATH compatibility wrapper for running OpenCode 2.5.1+ under
 * Cline CLI 3.0.76 (or any client bundling `@opencode-ai/sdk@1.19.6` /
 * `ai-sdk-provider-opencode-sdk@3.0.8`).
 *
 * Fixes `cline/cline#16103`:
 *   1. OpenCode 2.5.1 renamed its stdout banner from
 *      `opencode server listening on http://...` to
 *      `server listening on http://...` (+ `server password <secret>`),
 *      causing `@opencode-ai/sdk@1.19.6` to hang for 10s and throw:
 *      `OpenCode request timed out after 10000ms during server startup`.
 *   2. OpenCode 2.5.1 enforces mandatory HTTP Basic Auth (`opencode:<password>`,
 *      `packages/cli/src/server-process.ts#L92-L98`) on `/api/*`, while
 *      `@opencode-ai/sdk@1.19.6` sends no `Authorization` header (and probes
 *      unauthenticated `/health` in `isServerRunning`).
 *
 * Install (zero edits to Cline or OpenCode):
 *   mkdir -p ~/.local/opencode-shim
 *   cp scripts/opencode-v2-compat-shim.mjs ~/.local/opencode-shim/opencode
 *   chmod +x ~/.local/opencode-shim/opencode
 *   PATH="$HOME/.local/opencode-shim:$PATH" cline --provider=opencode --model=deepseek-v4.1-flash "hi"
 */

import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SELF_PATH = fs.realpathSync(fileURLToPath(import.meta.url));
const SELF_DIR = path.dirname(SELF_PATH);

function findRealOpencode() {
  if (process.env.REAL_OPENCODE_BIN) {
    return process.env.REAL_OPENCODE_BIN;
  }
  const exeNames = process.platform === "win32" ? ["opencode.exe", "opencode.cmd", "opencode"] : ["opencode"];
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    try {
      if (fs.realpathSync(dir) === SELF_DIR) continue;
    } catch {
      continue;
    }
    for (const name of exeNames) {
      const candidate = path.join(dir, name);
      try {
        fs.accessSync(candidate, fs.constants.X_OK);
        if (fs.realpathSync(candidate) !== SELF_PATH) {
          return candidate;
        }
      } catch {
        // continue scanning PATH
      }
    }
  }
  throw new Error("Could not find real `opencode` binary on PATH (set REAL_OPENCODE_BIN=/path/to/opencode).");
}

function getFreePort(hostname) {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, hostname, () => {
      const addr = srv.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
  });
}

async function main() {
  const realBin = findRealOpencode();
  const args = process.argv.slice(2);

  // Pass all non-`serve` commands (`--version`, TUI, `pair`, etc.) straight through.
  if (args[0] !== "serve") {
    const child = spawn(realBin, args, { stdio: "inherit" });
    child.on("exit", (code, signal) => {
      if (signal) process.kill(process.pid, signal);
      else process.exit(code ?? 0);
    });
    return;
  }

  let requestedHost = "127.0.0.1";
  let requestedPort = 4096;
  const forwardedArgs = ["serve"];

  for (let i = 1; i < args.length; i++) {
    const a = args[i];
    if (a.startsWith("--hostname=")) {
      requestedHost = a.slice("--hostname=".length);
    } else if (a === "--hostname" && args[i + 1]) {
      requestedHost = args[++i];
    } else if (a.startsWith("--port=")) {
      requestedPort = Number(a.slice("--port=".length)) || 4096;
    } else if (a === "--port" && args[i + 1]) {
      requestedPort = Number(args[++i]) || 4096;
    } else {
      forwardedArgs.push(a);
    }
  }

  const upstreamPort = await getFreePort(requestedHost);
  const password = process.env.OPENCODE_PASSWORD || randomBytes(24).toString("base64url");
  const basicAuth = "Basic " + Buffer.from(`opencode:${password}`).toString("base64");

  forwardedArgs.push(`--hostname=${requestedHost}`, `--port=${upstreamPort}`);

  const child = spawn(realBin, forwardedArgs, {
    env: {
      ...process.env,
      OPENCODE_PASSWORD: password,
    },
    stdio: ["ignore", "pipe", "pipe"],
  });

  let proxyServer = null;
  let announced = false;
  let stdoutBuf = "";

  const cleanup = (signal = "SIGTERM") => {
    if (proxyServer) {
      try {
        proxyServer.close();
      } catch {}
    }
    if (!child.killed) {
      try {
        child.kill(signal);
      } catch {}
    }
  };

  process.on("SIGTERM", () => cleanup("SIGTERM"));
  process.on("SIGINT", () => cleanup("SIGINT"));

  child.stderr.on("data", (chunk) => process.stderr.write(chunk));

  child.stdout.on("data", (chunk) => {
    stdoutBuf += chunk.toString("utf8");
    if (announced) return;

    const match = stdoutBuf.match(/(?:opencode\s+)?server listening on\s+(https?:\/\/[^\s]+)/i);
    if (!match) return;

    announced = true;
    const upstreamUrl = new URL(match[1]);

    proxyServer = http.createServer((req, res) => {
      // `ai-sdk-provider-opencode-sdk@3.0.8` probes `/health` unauthenticated; map to `/api/health`.
      const targetPath = req.url === "/health" ? "/api/health" : req.url;
      const headers = {
        ...req.headers,
        host: `${upstreamUrl.hostname}:${upstreamUrl.port}`,
        authorization: basicAuth,
      };

      const upstreamReq = http.request(
        {
          hostname: upstreamUrl.hostname,
          port: Number(upstreamUrl.port),
          method: req.method,
          path: targetPath,
          headers,
        },
        (upstreamRes) => {
          res.writeHead(upstreamRes.statusCode || 502, upstreamRes.headers);
          upstreamRes.pipe(res);
        }
      );

      upstreamReq.on("error", (err) => {
        if (!res.headersSent) {
          res.writeHead(502, { "content-type": "application/json" });
        }
        res.end(JSON.stringify({ error: String(err.message || err) }));
      });

      req.pipe(upstreamReq);
    });

    proxyServer.on("upgrade", (req, clientSocket, head) => {
      const upstreamSocket = net.connect(Number(upstreamUrl.port), upstreamUrl.hostname, () => {
        const lines = [`${req.method} ${req.url} HTTP/${req.httpVersion}`];
        for (let i = 0; i < req.rawHeaders.length; i += 2) {
          const k = req.rawHeaders[i];
          const v = req.rawHeaders[i + 1];
          if (k.toLowerCase() === "authorization" || k.toLowerCase() === "host") continue;
          lines.push(`${k}: ${v}`);
        }
        lines.push(`Host: ${upstreamUrl.hostname}:${upstreamUrl.port}`);
        lines.push(`Authorization: ${basicAuth}`);
        lines.push("", "");
        upstreamSocket.write(lines.join("\r\n"));
        if (head && head.length) upstreamSocket.write(head);
        clientSocket.pipe(upstreamSocket).pipe(clientSocket);
      });
      upstreamSocket.on("error", () => clientSocket.destroy());
      clientSocket.on("error", () => upstreamSocket.destroy());
    });

    proxyServer.listen(requestedPort, requestedHost, () => {
      // Emit the exact legacy banner expected by `@opencode-ai/sdk@1.19.6`!
      process.stdout.write(`opencode server listening on http://${requestedHost}:${requestedPort}\n`);
    });
  });

  child.on("exit", (code) => {
    if (proxyServer) {
      try {
        proxyServer.close();
      } catch {}
    }
    process.exit(code ?? 0);
  });
}

main().catch((err) => {
  process.stderr.write(`[opencode-v2-compat-shim] ${err.stack || err}\n`);
  process.exit(1);
});
