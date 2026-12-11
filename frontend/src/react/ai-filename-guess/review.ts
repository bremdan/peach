/* AI filename guess review queue data contract.
 *
 * One row per pending guess whose confidence sits between the review and automatic
 * thresholds. The server owns the threshold filter; this module only carries the
 * shape and the decision call. */
import { apiGet, apiSend } from '../../api';

export const REVIEW_QUEUE_URL = '/api/ai-filename-guess/review-queue';
export const REVIEW_DECIDE_URL = '/api/ai-filename-guess/review-queue/decide';
export const REVIEW_QUEUE_KEY = ['ai-filename-guess', 'review-queue'] as const;

export type ReviewDecision = 'accepted' | 'modified_accepted' | 'rejected';

export interface ReviewQueueItem {
  guess_id: number;
  review_id: number;
  asset_id: number;
  filename: string;
  asset_name: string;
  provider: string;
  model: string;
  prompt_version: string;
  created_at: string;
  confidence: number;
  basis: string;
  code: string | null;
  title: string | null;
  performers: string[];
  review_note: string;
}

export interface ReviewQueuePayload {
  total: number;
  items: ReviewQueueItem[];
}

export interface DecisionBody {
  guess_id: number;
  decision: ReviewDecision;
  code?: string | null;
  title?: string | null;
  performers?: string[];
  note?: string;
}

export interface DecisionResult {
  ok: boolean;
  guess_id: number;
  status: ReviewDecision;
  written: string[];
  refused: string[];
}

export const fetchReviewQueue = (signal?: AbortSignal) =>
  apiGet<ReviewQueuePayload>(REVIEW_QUEUE_URL, signal);

export const decideReview = (body: DecisionBody) =>
  apiSend<DecisionResult>(REVIEW_DECIDE_URL, body);

/** Accept-with-changes sends the text fields back to the server as typed. */
export const splitPerformers = (value: string): string[] =>
  value.split(/[,\n]/).map((part) => part.trim()).filter(Boolean);
