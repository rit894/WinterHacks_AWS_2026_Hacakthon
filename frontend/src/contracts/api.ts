/**
 * Exact TypeScript contracts derived from Rith's OpenAPI specification
 * (`rith` branch: `openapi.yaml` v0.1.0-draft).
 *
 * Do not invent extra mutation fields or recreate backend business rules here.
 */

export type ItemKind = "blanket" | "jacket";
export type PlaceRole = "collection" | "shelter";
export type BundleStatus = "available" | "reserved" | "in_transit" | "delivered";
export type Urgency = "normal" | "high" | "critical";
export type AssignmentStatus = "reserved" | "in_transit" | "cancelled" | "delivered";
export type UserRole = "coordinator" | "volunteer" | "shelter_manager";

export interface Place {
  readonly id: string;
  readonly name: string;
  readonly role: PlaceRole;
}

export interface Bundle {
  readonly id: string;
  readonly pointId: string;
  readonly item: ItemKind;
  readonly quantity: number;
  readonly status: BundleStatus;
  readonly version: number;
}

export interface ShelterRequest {
  readonly id: string;
  readonly shelterId: string;
  readonly item: ItemKind;
  readonly target: number;
  readonly allocated: number;
  readonly delivered: number;
  readonly urgency: Urgency;
  readonly version: number;
}

export interface AssignmentStop {
  readonly requestId: string;
  readonly quantity: number;
  readonly delivered: number;
}

export interface Assignment {
  readonly id: string;
  readonly bundleId: string;
  readonly volunteerId: string;
  readonly status: AssignmentStatus;
  readonly needsReview: boolean;
  readonly version: number;
  readonly stops: readonly AssignmentStop[];
}

export interface Receipt {
  readonly id: string;
  readonly assignmentId: string;
  readonly requestId: string;
  readonly receivedBy: string;
  readonly quantity: number;
  readonly receivedAt: string;
}

export interface InventorySummary {
  readonly item: ItemKind;
  readonly available: number;
  readonly reserved: number;
  readonly inTransit: number;
  readonly delivered: number;
}

export interface Board {
  readonly places: readonly Place[];
  readonly bundles: readonly Bundle[];
  readonly requests: readonly ShelterRequest[];
  readonly assignments: readonly Assignment[];
  readonly inventory: readonly InventorySummary[];
}

export interface ApiErrorBody {
  readonly code: string;
  readonly message: string;
}

export interface CreateBundleInput {
  readonly pointId: string;
  readonly item: ItemKind;
  readonly quantity: number;
}

export interface CreateRequestInput {
  readonly shelterId: string;
  readonly item: ItemKind;
  readonly target: number;
  readonly urgency: Urgency;
}

export interface ChangeNeedInput {
  readonly target: number;
  readonly expectedVersion: number;
}

export interface ClaimBundleInput {
  readonly requestId: string;
  readonly expectedBundleVersion: number;
  readonly expectedRequestVersion: number;
}

export interface AssignmentVersionInput {
  readonly expectedVersion: number;
}

export interface ReallocateStopInput {
  readonly requestId: string;
  readonly quantity: number;
  readonly expectedRequestVersion: number;
}

export interface ReallocateInput {
  readonly removedVersions?: Readonly<Record<string, number>>;
  readonly expectedVersion: number;
  readonly stops: readonly ReallocateStopInput[];
}

export interface ReceiveInput {
  readonly expectedVersion: number;
  readonly requestId: string;
  readonly quantity: number;
}

export interface ReceiveResult {
  readonly assignment: Assignment;
  readonly receipt: Receipt;
}

export const ITEM_KINDS: readonly ItemKind[] = ["blanket", "jacket"] as const;
export const URGENCY_LEVELS: readonly Urgency[] = ["normal", "high", "critical"] as const;

export function isPositiveInteger(value: number): boolean {
  return Number.isInteger(value) && value >= 1;
}

export function isNonNegativeInteger(value: number): boolean {
  return Number.isInteger(value) && value >= 0;
}

export function getOutstandingStopQuantity(stop: AssignmentStop): number {
  return Math.max(0, stop.quantity - stop.delivered);
}

export function getAssignmentOutstandingLoad(assignment: Assignment): number {
  return assignment.stops.reduce((sum, stop) => sum + getOutstandingStopQuantity(stop), 0);
}

export function getRequestRemainingNeed(request: ShelterRequest): number {
  return Math.max(0, request.target - request.delivered - request.allocated);
}
