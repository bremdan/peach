/* The data contract for the item detail AI filename guess panel. */
import { apiGet, apiSend } from '../../api';

export const AI_GUESS_URL = '/api/item-ai-guess';
export const AI_GUESS_ROLLBACK_URL = '/api/item-ai-guess/rollback';

/** The query key includes the asset id so opening another detail starts fresh. */
export const aiGuessKey = (id: number) => ['item-ai-guess', id] as const;

export interface AiGuessReview {
  id: number;
  status: string;
  note: string;
  updated_at: string;
}

export interface AiGuessRecord {
  id: number;
  filename: string;
  provider: string;
  model: string;
  prompt_version: string;
  created_at: string;
  /** The provider returned this text; show it verbatim. */
  raw_response: string;
  /** Parsed JSON object, or an empty object when the response was invalid. */
  parsed_result: Record<string, unknown>;
  confidence: number | null;
  basis: string;
  route: Record<string, unknown>;
  review: AiGuessReview | null;
  can_rollback: boolean;
}

export interface AiGuessPayload {
  asset_id: number;
  auto_ingest: boolean;
  records: AiGuessRecord[];
}

export const fetchAiGuess = (id: number, signal?: AbortSignal) =>
  apiGet<AiGuessPayload>(`${AI_GUESS_URL}?id=${id}`, signal);

/** Restore the values from before the automatic ingest. The server records the rollback. */
export const rollbackAiGuess = (id: number, guessId: number) =>
  apiSend<{ ok: boolean; asset_id: number; restored: string[] }>(
    AI_GUESS_ROLLBACK_URL, { id, guess_id: guessId });
