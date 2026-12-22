import { useCallback, useEffect, useState } from "react";
import { getHealth, isAbort } from "../api/client";
import type { HealthResponse } from "../types/api";

export type WakePhase = "checking" | "waking" | "ready" | "failed";

export interface ServerWake {
  phase: WakePhase;
  health: HealthResponse | null;
  /** The API answered but the database (Neon, scale-to-zero) isn't reachable yet. */
  waitingForDb: boolean;
  elapsedS: number;
  retry: () => void;
}

const SHOW_SCREEN_AFTER_MS = 1200; // a warm server answers well before this: no flash
const POLL_EVERY_MS = 3000;
const GIVE_UP_AFTER_MS = 90_000;   // Render cold start is ~30s; leave room for Neon waking too

/**
 * W10 — poll /api/health until the backend and its database answer. The wake screen
 * appears only if that takes longer than a moment, so a warm server never flashes it.
 */
export function useServerWake(): ServerWake {
  const [phase, setPhase] = useState<WakePhase>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [elapsedS, setElapsedS] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const started = Date.now();
    let done = false;

    const showScreen = setTimeout(() => setPhase((p) => (p === "checking" ? "waking" : p)), SHOW_SCREEN_AFTER_MS);
    const tick = setInterval(() => setElapsedS(Math.round((Date.now() - started) / 1000)), 1000);
    const finish = (p: WakePhase) => {
      done = true;
      clearTimeout(showScreen);
      clearInterval(tick);
      setPhase(p);
    };

    (async () => {
      while (!controller.signal.aborted) {
        try {
          const h = await getHealth(controller.signal);
          setHealth(h);
          if (h.database) return finish("ready");
        } catch (e) {
          if (isAbort(e)) return;
          // Network error or timeout while the container boots — keep polling.
        }
        if (Date.now() - started > GIVE_UP_AFTER_MS) return finish("failed");
        await new Promise((r) => setTimeout(r, POLL_EVERY_MS));
      }
    })();

    return () => {
      controller.abort();
      if (!done) {
        clearTimeout(showScreen);
        clearInterval(tick);
      }
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setPhase("waking");
    setElapsedS(0);
    setAttempt((a) => a + 1);
  }, []);

  return { phase, health, waitingForDb: health !== null && !health.database, elapsedS, retry };
}
