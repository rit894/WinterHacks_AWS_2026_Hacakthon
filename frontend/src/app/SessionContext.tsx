import {
  useCallback,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { UserRole } from "../contracts/api.ts";
import {
  getDemoIdentity,
  getSessionIdentityKey,
  getSessionRole,
  resolveAppMode,
  type AuthSession,
  type LocalDemoUserId,
} from "../services/auth.ts";
import {
  createAttemptRecord,
  markAttemptOutcome,
  prepareAttemptRetry,
  type IdempotentAttempt,
  type MutationMethod,
} from "../services/idempotency.ts";
import { ApiError, executeIdempotentMutation } from "../services/api.ts";

import { SessionContext, type DataSourceMode, type ReceiptLogEntry, type SessionContextValue } from "./useSession.ts";

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const appMode = resolveAppMode(import.meta.env.VITE_APP_MODE);

  const [session, setSession] = useState<AuthSession>(() => ({
    mode: appMode,
    localIdentity: getDemoIdentity("demo-coordinator"),
    bearerToken: null,
    productionRoleHint: "coordinator",
  }));

  const defaultDataSource: DataSourceMode = import.meta.env.VITE_USE_HASH_ROUTER === "1" ? "seed_fixture" :
    import.meta.env.VITE_DEFAULT_DATA_SOURCE === "seed_fixture" ||
    import.meta.env.VITE_DEFAULT_DATA_SOURCE === "review_fixture"
      ? import.meta.env.VITE_DEFAULT_DATA_SOURCE
      : "live";
  const [dataSourceMode, setDataSourceMode] = useState<DataSourceMode>(defaultDataSource);
  const [attempts, setAttempts] = useState<readonly IdempotentAttempt[]>([]);
  const [receiptHistory, setReceiptHistory] = useState<readonly ReceiptLogEntry[]>([]);
  const [announcement, setAnnouncement] = useState<string>("");

  const announce = useCallback((message: string) => {
    setAnnouncement(message);
  }, []);

  const isolateOnIdentityChange = useCallback(async () => {
    // Cancel in-flight reads and discard all cached data from the previous identity.
    await queryClient.cancelQueries();
    queryClient.clear();
  }, [queryClient]);

  const switchLocalIdentity = useCallback(
    async (id: LocalDemoUserId) => {
      const next = getDemoIdentity(id);
      await isolateOnIdentityChange();
      setSession((prev) => ({
        ...prev,
        localIdentity: next,
      }));
      announce(`Switched local identity to ${next.label} (${next.id}). Previous cache cleared.`);
    },
    [isolateOnIdentityChange, announce],
  );

  const setProductionToken = useCallback(
    async (token: string | null, roleHint: UserRole) => {
      await isolateOnIdentityChange();
      setSession((prev) => ({
        ...prev,
        bearerToken: token,
        productionRoleHint: roleHint,
      }));
      announce(
        token
          ? `Session token updated for ${roleHint} workspace. Cache cleared.`
          : "Session token cleared.",
      );
    },
    [isolateOnIdentityChange, announce],
  );

  const identityKey = getSessionIdentityKey(session);
  const role = getSessionRole(session);

  const runTrackedMutation = useCallback(
    async <T,>(params: {
      label: string;
      method: MutationMethod;
      path: string;
      payload: unknown;
      idempotencyKey?: string;
      onSuccess?: (result: T, attempt: IdempotentAttempt) => void;
    }): Promise<{ data: T; attempt: IdempotentAttempt }> => {
      const attempt = createAttemptRecord({
        label: params.label,
        identityId: identityKey,
        method: params.method,
        path: params.path,
        payload: params.payload,
        idempotencyKey: params.idempotencyKey,
      });

      setAttempts((prev) => [attempt, ...prev].slice(0, 30));

      try {
        const data = await executeIdempotentMutation<T>({
          session,
          method: attempt.method,
          path: attempt.path,
          payload: attempt.payload,
          idempotencyKey: attempt.idempotencyKey,
        });
        const succeeded = markAttemptOutcome(attempt, "succeeded", { status: 200 });
        setAttempts((prev) => prev.map((a) => (a.id === attempt.id ? succeeded : a)));
        params.onSuccess?.(data, succeeded);
        await queryClient.invalidateQueries({ queryKey: ["board"] });
        announce(`${params.label} confirmed by backend.`);
        return { data, attempt: succeeded };
      } catch (err) {
        const apiErr = err instanceof ApiError ? err : null;
        const isUncertain = apiErr ? apiErr.isUncertainOutcome : true;
        const failed = markAttemptOutcome(attempt, isUncertain ? "uncertain" : "failed", {
          status: apiErr?.status ?? 0,
          error: err instanceof Error ? err.message : "Request failed",
        });
        setAttempts((prev) => prev.map((a) => (a.id === attempt.id ? failed : a)));
        if (apiErr?.status === 409 || apiErr?.status === 404) {
          await queryClient.invalidateQueries({ queryKey: ["board"] });
        }
        announce(
          isUncertain
            ? `${params.label}: connection interrupted. Saved retry key ${attempt.idempotencyKey} so you can retry safely.`
            : `${params.label} rejected: ${failed.lastError ?? "error"}`,
        );
        throw err;
      }
    },
    [identityKey, session, queryClient, announce],
  );

  const retryUncertainAttempt = useCallback(
    async (attemptId: string) => {
      const existing = attempts.find((a) => a.id === attemptId);
      if (!existing) return;

      // Enforce exact same identity when retrying an uncertain mutation.
      if (existing.identityId !== identityKey) {
        announce(
          `Switch back to ${existing.identityId} before retrying attempt ${existing.idempotencyKey}.`,
        );
        return;
      }

      const retried = prepareAttemptRetry(existing);
      setAttempts((prev) => prev.map((a) => (a.id === attemptId ? retried : a)));

      try {
        await executeIdempotentMutation<unknown>({
          session,
          method: retried.method,
          path: retried.path,
          payload: retried.payload,
          idempotencyKey: retried.idempotencyKey,
        });
        const succeeded = markAttemptOutcome(retried, "succeeded", { status: 200 });
        setAttempts((prev) => prev.map((a) => (a.id === attemptId ? succeeded : a)));
        await queryClient.invalidateQueries({ queryKey: ["board"] });
        announce(`Retry succeeded using saved duplicate-protection key ${retried.idempotencyKey}.`);
      } catch (err) {
        const apiErr = err instanceof ApiError ? err : null;
        const isUncertain = apiErr ? apiErr.isUncertainOutcome : true;
        const updated = markAttemptOutcome(retried, isUncertain ? "uncertain" : "failed", {
          status: apiErr?.status ?? 0,
          error: err instanceof Error ? err.message : "Retry failed",
        });
        setAttempts((prev) => prev.map((a) => (a.id === attemptId ? updated : a)));
        if (apiErr?.status === 409) {
          await queryClient.invalidateQueries({ queryKey: ["board"] });
        }
      }
    },
    [attempts, identityKey, session, queryClient, announce],
  );

  const dismissAttempt = useCallback((attemptId: string) => {
    setAttempts((prev) => prev.filter((a) => a.id !== attemptId));
  }, []);

  const recordReceiptConfirmation = useCallback(
    (entry: Omit<ReceiptLogEntry, "replayCount">) => {
      setReceiptHistory((prev) => {
        const existingIdx = prev.findIndex((r) => r.receipt.id === entry.receipt.id);
        if (existingIdx >= 0) {
          return prev.map((r, idx) =>
            idx === existingIdx ? { ...r, replayCount: r.replayCount + 1 } : r,
          );
        }
        return [{ ...entry, replayCount: 0 }, ...prev];
      });
    },
    [],
  );

  const incrementReceiptReplay = useCallback((receiptId: string) => {
    setReceiptHistory((prev) =>
      prev.map((r) =>
        r.receipt.id === receiptId ? { ...r, replayCount: r.replayCount + 1 } : r,
      ),
    );
  }, []);

  const uncertainAttempts = useMemo(
    () => attempts.filter((a) => a.outcome === "uncertain"),
    [attempts],
  );

  const value = useMemo<SessionContextValue>(
    () => ({
      session,
      identityKey,
      role,
      dataSourceMode,
      setDataSourceMode,
      switchLocalIdentity,
      setProductionToken,
      attempts,
      uncertainAttempts,
      runTrackedMutation,
      retryUncertainAttempt,
      dismissAttempt,
      receiptHistory,
      recordReceiptConfirmation,
      incrementReceiptReplay,
      announcement,
      announce,
    }),
    [
      session,
      identityKey,
      role,
      dataSourceMode,
      switchLocalIdentity,
      setProductionToken,
      attempts,
      uncertainAttempts,
      runTrackedMutation,
      retryUncertainAttempt,
      dismissAttempt,
      receiptHistory,
      recordReceiptConfirmation,
      incrementReceiptReplay,
      announcement,
      announce,
    ],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
