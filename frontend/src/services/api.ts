/**
 * Centralized typed API client matching Rith's nine-route `openapi.yaml` contract.
 *
 * Transport only — never recreates backend business logic or performs optimistic
 * inventory transfers. All mutations require a caller-supplied `Idempotency-Key`.
 */

import type {
  ApiErrorBody,
  Assignment,
  AssignmentVersionInput,
  Board,
  Bundle,
  ChangeNeedInput,
  ClaimBundleInput,
  CreateBundleInput,
  CreateRequestInput,
  ReallocateInput,
  ReceiveInput,
  ReceiveResult,
  ShelterRequest,
} from "../contracts/api.ts";
import { buildAuthHeaders, type AuthSession } from "./auth.ts";
import type { MutationMethod } from "./idempotency.ts";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string = "unknown_error",
    public readonly body?: unknown,
    public readonly isUncertainOutcome: boolean = false,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getConfiguredApiBase(): string {
  return (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
}

function parseErrorBody(raw: unknown): ApiErrorBody | undefined {
  if (
    raw &&
    typeof raw === "object" &&
    "code" in raw &&
    "message" in raw &&
    typeof (raw as Record<string, unknown>).code === "string" &&
    typeof (raw as Record<string, unknown>).message === "string"
  ) {
    return raw as ApiErrorBody;
  }
  return undefined;
}

export function describeApiError(error: unknown): {
  status: number;
  code: string;
  title: string;
  guidance: string;
  isUncertain: boolean;
} {
  if (!(error instanceof ApiError)) {
    return {
      status: 0,
      code: "network_error",
      title: "Connection failed",
      guidance:
        error instanceof Error
          ? error.message
          : "Unable to reach the WarmRoute API. Check that the local server is running.",
      isUncertain: true,
    };
  }

  switch (error.status) {
    case 400:
      return {
        status: 400,
        code: error.code,
        title: "Invalid input (400)",
        guidance: `${error.message} Verify positive integer quantities, versions, and Idempotency-Key.`,
        isUncertain: false,
      };
    case 401:
      return {
        status: 401,
        code: error.code,
        title: "Authentication required (401)",
        guidance: `${error.message} Select a recognized local demo identity or provide a valid Cognito access token.`,
        isUncertain: false,
      };
    case 403:
      return {
        status: 403,
        code: error.code,
        title: "Permission denied (403)",
        guidance: `${error.message} Verify role scope, assignment ownership, shelter assignment, and browser origin (http://localhost:5173).`,
        isUncertain: false,
      };
    case 404:
      return {
        status: 404,
        code: error.code,
        title: "Resource not found (404)",
        guidance: `${error.message} Refresh the board to clear stale selections.`,
        isUncertain: false,
      };
    case 409:
      return {
        status: 409,
        code: error.code,
        title: "Conflict or stale state (409)",
        guidance: `${error.message} Refresh the board, review updated versions or route-under-review status, and retry only with approved changes.`,
        isUncertain: false,
      };
    case 503:
      return {
        status: 503,
        code: error.code,
        title: "Service unavailable — outcome uncertain (503)",
        guidance:
          "The backend may have committed this operation before failing to respond. Retry with the exact same Idempotency-Key and payload.",
        isUncertain: true,
      };
    case 0:
      if (error.code === "missing_base_url") {
        return {
          status: 0, code: error.code, title: "API address missing",
          guidance: "Set VITE_API_BASE_URL in frontend/.env and restart Vite or rebuild. No request was sent.",
          isUncertain: false,
        };
      }
      return {
        status: 0,
        code: error.code,
        title: "Network error or timeout — outcome uncertain",
        guidance:
          "No response was received from the API. Preserve the original Idempotency-Key and retry the exact same intent.",
        isUncertain: true,
      };
    default:
      return {
        status: error.status,
        code: error.code,
        title: `Request failed (${error.status})`,
        guidance: error.message,
        isUncertain: error.status >= 500,
      };
  }
}

export interface ApiRequestOptions extends RequestInit {
  baseUrl?: string;
  session?: AuthSession;
  idempotencyKey?: string;
  timeoutMs?: number;
}

/** Transport only. Endpoint schemas follow Rith's openapi.yaml. */
export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const base = (options.baseUrl ?? getConfiguredApiBase()).replace(/\/$/, "");
  if (!base) {
    throw new ApiError(
      "API base URL is not configured (set VITE_API_BASE_URL).",
      0,
      "missing_base_url",
      undefined,
      false,
    );
  }

  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");

  if (options.session) {
    const authHeaders = buildAuthHeaders(options.session);
    for (const [key, value] of Object.entries(authHeaders)) {
      headers.set(key, value);
    }
  }

  if (options.idempotencyKey) {
    headers.set("Idempotency-Key", options.idempotencyKey);
  }

  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  const controller = new AbortController();
  const timeoutMs = options.timeoutMs ?? 15000;
  const externalSignal = options.signal;
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timer = setTimeout(() => controller.abort(), timeoutMs);

  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      method: options.method,
      body: options.body,
      headers,
      signal: controller.signal,
    });
  } catch (err) {
    if (externalSignal?.aborted) {
      throw new ApiError("Request cancelled.", 0, "aborted", undefined, false);
    }
    const isTimeout = err instanceof DOMException && err.name === "AbortError";
    throw new ApiError(
      isTimeout
        ? `Request timed out after ${timeoutMs}ms.`
        : "Network request failed (check API server and CORS origin).",
      0,
      isTimeout ? "timeout" : "network_error",
      undefined,
      true,
    );
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }

  const raw = await response.text();
  let body: unknown;
  try {
    body = raw ? JSON.parse(raw) : undefined;
  } catch {
    body = raw;
  }

  if (!response.ok) {
    const parsed = parseErrorBody(body);
    throw new ApiError(
      parsed?.message ?? `Request failed (${response.status}).`,
      response.status,
      parsed?.code ?? `http_${response.status}`,
      body,
      response.status === 503 || response.status >= 500,
    );
  }

  return body as T;
}

export async function executeIdempotentMutation<T>(params: {
  session: AuthSession;
  method: MutationMethod;
  path: string;
  payload: unknown;
  idempotencyKey: string;
  baseUrl?: string;
}): Promise<T> {
  return apiRequest<T>(params.path, {
    method: params.method,
    session: params.session,
    idempotencyKey: params.idempotencyKey,
    body: JSON.stringify(params.payload),
    baseUrl: params.baseUrl,
  });
}

// ============================================================================
// Nine OpenAPI operations (exact paths and request schemas from rith/openapi.yaml)
// ============================================================================

export function getBoard(session: AuthSession, signal?: AbortSignal): Promise<Board> {
  return apiRequest<Board>("/board", { method: "GET", session, signal });
}

export function createBundle(
  session: AuthSession,
  payload: CreateBundleInput,
  idempotencyKey: string,
): Promise<Bundle> {
  return executeIdempotentMutation<Bundle>({
    session,
    method: "POST",
    path: "/bundles",
    payload,
    idempotencyKey,
  });
}

export function createRequest(
  session: AuthSession,
  payload: CreateRequestInput,
  idempotencyKey: string,
): Promise<ShelterRequest> {
  return executeIdempotentMutation<ShelterRequest>({
    session,
    method: "POST",
    path: "/requests",
    payload,
    idempotencyKey,
  });
}

export function changeNeed(
  session: AuthSession,
  requestId: string,
  payload: ChangeNeedInput,
  idempotencyKey: string,
): Promise<ShelterRequest> {
  return executeIdempotentMutation<ShelterRequest>({
    session,
    method: "PATCH",
    path: `/requests/${encodeURIComponent(requestId)}`,
    payload,
    idempotencyKey,
  });
}

export function claimBundle(
  session: AuthSession,
  bundleId: string,
  payload: ClaimBundleInput,
  idempotencyKey: string,
): Promise<Assignment> {
  return executeIdempotentMutation<Assignment>({
    session,
    method: "POST",
    path: `/bundles/${encodeURIComponent(bundleId)}/claim`,
    payload,
    idempotencyKey,
  });
}

export function pickupAssignment(
  session: AuthSession,
  assignmentId: string,
  payload: AssignmentVersionInput,
  idempotencyKey: string,
): Promise<Assignment> {
  return executeIdempotentMutation<Assignment>({
    session,
    method: "POST",
    path: `/assignments/${encodeURIComponent(assignmentId)}/pickup`,
    payload,
    idempotencyKey,
  });
}

export function cancelAssignment(
  session: AuthSession,
  assignmentId: string,
  payload: AssignmentVersionInput,
  idempotencyKey: string,
): Promise<Assignment> {
  return executeIdempotentMutation<Assignment>({
    session,
    method: "POST",
    path: `/assignments/${encodeURIComponent(assignmentId)}/cancel`,
    payload,
    idempotencyKey,
  });
}

export function reallocateAssignment(
  session: AuthSession,
  assignmentId: string,
  payload: ReallocateInput,
  idempotencyKey: string,
): Promise<Assignment> {
  return executeIdempotentMutation<Assignment>({
    session,
    method: "POST",
    path: `/assignments/${encodeURIComponent(assignmentId)}/reallocate`,
    payload,
    idempotencyKey,
  });
}

export function receiveAssignment(
  session: AuthSession,
  assignmentId: string,
  payload: ReceiveInput,
  idempotencyKey: string,
): Promise<ReceiveResult> {
  return executeIdempotentMutation<ReceiveResult>({
    session,
    method: "POST",
    path: `/assignments/${encodeURIComponent(assignmentId)}/receive`,
    payload,
    idempotencyKey,
  });
}

export interface ClaimRaceParticipantResult {
  readonly actor: string;
  readonly idempotencyKey: string;
  readonly ok: boolean;
  readonly status: number;
  readonly assignment?: Assignment;
  readonly errorCode?: string;
  readonly errorMessage?: string;
  readonly durationMs: number;
}

/**
 * Fires two independent volunteer claim requests in parallel against the configured API
 * to demonstrate real DynamoDB transactional mutual exclusion (one 200, one 409).
 */
export async function runSimultaneousClaimRace(params: {
  sessionA: AuthSession;
  sessionB: AuthSession;
  bundleId: string;
  payload: ClaimBundleInput;
  keyA: string;
  keyB: string;
}): Promise<[ClaimRaceParticipantResult, ClaimRaceParticipantResult]> {
  const runOne = async (
    session: AuthSession,
    idempotencyKey: string,
  ): Promise<ClaimRaceParticipantResult> => {
    const started = performance.now();
    try {
      const assignment = await claimBundle(
        session,
        params.bundleId,
        params.payload,
        idempotencyKey,
      );
      return {
        actor: session.localIdentity.id,
        idempotencyKey,
        ok: true,
        status: 200,
        assignment,
        durationMs: Math.round(performance.now() - started),
      };
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : null;
      return {
        actor: session.localIdentity.id,
        idempotencyKey,
        ok: false,
        status: apiErr?.status ?? 0,
        errorCode: apiErr?.code ?? "network_error",
        errorMessage: err instanceof Error ? err.message : "Unknown error",
        durationMs: Math.round(performance.now() - started),
      };
    }
  };

  const [first, second] = await Promise.all([
    runOne(params.sessionA, params.keyA),
    runOne(params.sessionB, params.keyB),
  ]);
  return [first, second];
}
