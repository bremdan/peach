/* AI filename guess pending list and manual batch rerun data contract.
 *
 * The server owns the pending collection, the configured interval and the per-batch
 * limit. One batch call still sends a single filename per request; this module only
 * carries the shapes and the start/cancel calls. */
import { apiGet, apiSend } from '../../api';
import { t } from '../../i18n';

export const BATCH_URL = '/api/ai-filename-guess/batch';
export const BATCH_KEY = ['ai-filename-guess', 'batch'] as const;

export type BatchStatus = 'running' | 'cancelling' | 'complete' | 'cancelled' | 'rate_limited' | 'failed';

export interface BatchPendingItem {
  asset_id: number;
  name: string;
}

export interface BatchSnapshot {
  batch_id: string;
  status: BatchStatus;
  total: number;
  pending_total: number;
  processed: number;
  succeeded: number;
  skipped: number;
  failed: number;
  last_error: string;
  current_asset_id: number | null;
  current_filename: string;
  started_at: number;
  finished_at: number | null;
}

export interface BatchPayload {
  total: number;
  pending_total: number;
  items: BatchPendingItem[];
  limit: number;
  interval: number;
  batch: BatchSnapshot | null;
}

export interface BatchCommandResult {
  ok: boolean;
  total?: number;
  pending_total?: number;
  batch: BatchSnapshot | null;
}

export const fetchBatch = (signal?: AbortSignal) =>
  apiGet<BatchPayload>(BATCH_URL, signal);

export const startBatch = () =>
  apiSend<BatchCommandResult>(BATCH_URL, { action: 'start' });

export const cancelBatch = (batch_id?: string) =>
  apiSend<BatchCommandResult>(BATCH_URL, { action: 'cancel', batch_id });

export const batchActive = (batch?: BatchSnapshot | null): boolean =>
  batch?.status === 'running' || batch?.status === 'cancelling';

const BATCH_ERRORS: Record<string, string> = {
  rate_limited: 'rateLimited',
  insufficient_balance: 'insufficientBalance',
  invalid_key: 'invalidKey',
  timeout: 'timeout',
  unavailable: 'unavailable',
  invalid_api_response: 'invalidResponse',
  missing_key: 'missingKey',
  unexpected: 'unexpected',
};

export const batchErrorKey = (kind: string): string => BATCH_ERRORS[kind] || 'unknown';

export const batchStatusText = (batch: BatchSnapshot): string => {
  switch (batch.status) {
    case 'running': return t('settings:aiFilenameBatch.statusRunning');
    case 'cancelling': return t('settings:aiFilenameBatch.statusCancelling');
    case 'cancelled': return t('settings:aiFilenameBatch.statusCancelled');
    case 'rate_limited': return t('settings:aiFilenameBatch.statusRateLimited');
    case 'failed': return t('settings:aiFilenameBatch.statusFailed');
    default: return t('settings:aiFilenameBatch.statusComplete');
  }
};

export const batchErrorText = (kind: string): string =>
  t(`settings:aiFilenameBatch.errors.${batchErrorKey(kind)}`);
