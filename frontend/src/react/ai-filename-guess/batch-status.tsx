/* Settings-page entry and status line for the AI filename guess batch.
 *
 * The pending list page owns the run controls; this row only shows the latest batch
 * state so a rate-limit or API error still has a visible message in settings. */
import { useQuery } from '@tanstack/react-query';
import { LinkButton } from '@/components/base/buttons/link-button';
import { SettingsRow } from '@/components/application/settings/settings-rows';

import { t } from '../../i18n';
import {
  batchActive, batchErrorText, batchStatusText, BATCH_KEY, fetchBatch, type BatchSnapshot,
} from './batch';

export const batchStatusLine = (batch: BatchSnapshot): string => {
  const status = batchStatusText(batch);
  const progress = batch.total
    ? t('settings:aiFilenameBatch.progress', { processed: batch.processed, total: batch.total })
    : '';
  const error = batch.last_error ? batchErrorText(batch.last_error) : '';
  return [status, progress, error].filter(Boolean).join(' · ');
};

export function AiFilenameBatchStatus() {
  const query = useQuery({
    queryKey: BATCH_KEY,
    queryFn: ({ signal }) => fetchBatch(signal),
    refetchInterval: (current) => batchActive(current.state.data?.batch) ? 2000 : false,
  });
  const batch = query.data?.batch;
  const description = batch ? batchStatusLine(batch) : t('settings:aiFilenameBatch.openHint');
  return (
    <SettingsRow label={t('settings:aiFilenameBatch.title')} description={description}>
      <LinkButton size="small" href="/settings/ai_filename_guess/pending">
        {t('settings:aiFilenameBatch.openList')}
      </LinkButton>
    </SettingsRow>
  );
}
