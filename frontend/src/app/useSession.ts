import { createContext, useContext } from "react";
import type { Receipt, UserRole } from "../contracts/api.ts";
import type { AuthSession, LocalDemoUserId } from "../services/auth.ts";
import type { IdempotentAttempt, MutationMethod } from "../services/idempotency.ts";

export type DataSourceMode = "live" | "seed_fixture" | "review_fixture";

export interface ReceiptLogEntry {
  readonly receipt: Receipt;
  readonly idempotencyKey: string;
  readonly identityId: string;
  readonly assignmentId: string;
  readonly payload: {
    readonly expectedVersion: number;
    readonly requestId: string;
    readonly quantity: number;
  };
  readonly confirmedAt: string;
  readonly replayCount: number;
}

export interface SessionContextValue {
  readonly session: AuthSession;
  readonly identityKey: string;
  readonly role: UserRole;
  readonly dataSourceMode: DataSourceMode;
  readonly setDataSourceMode: (mode: DataSourceMode) => void;
  readonly switchLocalIdentity: (id: LocalDemoUserId) => Promise<void>;
  readonly setProductionToken: (token: string | null, roleHint: UserRole) => Promise<void>;
  readonly attempts: readonly IdempotentAttempt[];
  readonly uncertainAttempts: readonly IdempotentAttempt[];
  readonly runTrackedMutation: <T>(params: {
    label: string;
    method: MutationMethod;
    path: string;
    payload: unknown;
    idempotencyKey?: string;
    onSuccess?: (result: T, attempt: IdempotentAttempt) => void;
  }) => Promise<{ data: T; attempt: IdempotentAttempt }>;
  readonly retryUncertainAttempt: (attemptId: string) => Promise<void>;
  readonly dismissAttempt: (attemptId: string) => void;
  readonly receiptHistory: readonly ReceiptLogEntry[];
  readonly recordReceiptConfirmation: (entry: Omit<ReceiptLogEntry, "replayCount">) => void;
  readonly incrementReceiptReplay: (receiptId: string) => void;
  readonly announcement: string;
  readonly announce: (message: string) => void;
}

export const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used inside SessionProvider.");
  }
  return ctx;
}
