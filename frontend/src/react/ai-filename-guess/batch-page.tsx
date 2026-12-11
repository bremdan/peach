/* AI filename guess pending list with a manual batch rerun.
 *
 * The page lists the videos still waiting in the library's pending collection and
 * starts a serial batch after the user confirms the count. Progress stays visible
 * while the batch runs; cancel only stops calls that have not been sent yet. A 429
 * stops the batch and leaves a status message here and on the settings page. */
import { useMutation, useQuery } from '@tanstack/react-query';
import { RiInboxLine, RiPlayLine, RiRefreshLine, RiStopLine } from '@remixicon/react';
import { confirmModal } from '@peach/legacy/ui';

import { Button } from '@/components/base/buttons/button';
import { LinkButton } from '@/components/base/buttons/link-button';

import { errorMessage } from '../../api';
import { EmptyState } from '../components/empty-state';
import { Note } from '../components/note';
import { Page } from '../components/page';
import { queryClient } from '../query';
import { t } from '../../i18n';
import {
  batchActive, batchErrorText, batchStatusText, BATCH_KEY, cancelBatch, fetchBatch,
  startBatch, type BatchPayload, type BatchSnapshot,
} from './batch';

const outcomeTone = (batch: BatchSnapshot): 'success' | 'warning' | 'error' | 'neutral' => {
  if (batch.status === 'rate_limited') return 'warning';
  if (batch.status === 'failed') return 'error';
  if (batch.status === 'complete') return 'success';
  return 'neutral';
};

function BatchProgress({ batch, busy, onCancel }: {
  batch: BatchSnapshot; busy: boolean; onCancel(): void;
}) {
  return (
    <section data-ai-batch-progress={batch.batch_id}
      className="flex flex-col gap-3 rounded-floating border border-separator-border bg-background-secondary-default p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <p className="text-body-medium text-text-primary">{batchStatusText(batch)}</p>
          <p className="text-caption-1-regular text-text-secondary tabular-nums">
            {t('settings:aiFilenameBatch.progress', {
              processed: batch.processed, total: batch.total,
            })}
          </p>
          {batch.current_filename ? <p className="font-mono text-caption-1-regular wrap-anywhere text-text-tertiary">
            {t('settings:aiFilenameBatch.current', { name: batch.current_filename })}
          </p> : null}
        </div>
        <Button size="small" variant="secondary" leadingIcon={RiStopLine}
          disabled={busy || batch.status === 'cancelling'} onClick={onCancel}>
          {t('settings:aiFilenameBatch.cancel')}
        </Button>
      </div>
    </section>
  );
}

function BatchOutcome({ batch }: { batch: BatchSnapshot }) {
  const error = batch.last_error
    ? batchErrorText(batch.last_error)
    : '';
  return (
    <Note tone={outcomeTone(batch)} title={batchStatusText(batch)}>
      <p className="tabular-nums">{t('settings:aiFilenameBatch.summary', {
        succeeded: batch.succeeded, skipped: batch.skipped, failed: batch.failed,
      })}</p>
      {error ? <p role="alert">{error}</p> : null}
    </Note>
  );
}

export function AiFilenameBatchPage({ toast }: { toast(message: string): void }) {
  const query = useQuery({
    queryKey: BATCH_KEY,
    queryFn: ({ signal }) => fetchBatch(signal),
    refetchInterval: (current) => batchActive(current.state.data?.batch) ? 1000 : false,
  });
  const refresh = () => { void query.refetch() };
  const start = useMutation({
    mutationFn: startBatch,
    onSuccess: (result) => {
      queryClient.setQueryData<BatchPayload | undefined>(BATCH_KEY,
        current => current ? { ...current, batch: result.batch } : current);
      void queryClient.invalidateQueries({ queryKey: BATCH_KEY });
      toast(t('settings:aiFilenameBatch.startDone'));
    },
  });
  const cancel = useMutation({
    mutationFn: cancelBatch,
    onSuccess: (result) => {
      queryClient.setQueryData<BatchPayload | undefined>(BATCH_KEY,
        current => current ? { ...current, batch: result.batch } : current);
      void queryClient.invalidateQueries({ queryKey: BATCH_KEY });
      toast(t('settings:aiFilenameBatch.cancelDone'));
    },
  });
  const payload = query.data;
  const batch = payload?.batch ?? null;
  const active = batchActive(batch);
  const busy = start.isPending || cancel.isPending;
  const confirmStart = async () => {
    if (!payload || !payload.total || active || busy) return;
    const over = payload.total > payload.limit;
    const { confirmed } = await confirmModal({
      title: t('settings:aiFilenameBatch.startTitle'),
      body: t(over ? 'settings:aiFilenameBatch.startOverLimit'
        : 'settings:aiFilenameBatch.startBody', {
        count: payload.total, interval: payload.interval, limit: payload.limit,
      }),
      confirmLabel: t('settings:aiFilenameBatch.start'),
    });
    if (confirmed) start.mutate();
  };
  const confirmCancel = async () => {
    if (!batch || busy) return;
    const { confirmed } = await confirmModal({
      title: t('settings:aiFilenameBatch.cancelTitle'),
      body: t('settings:aiFilenameBatch.cancelBody'),
      confirmLabel: t('settings:aiFilenameBatch.cancel'),
      danger: true,
    });
    if (confirmed) cancel.mutate(batch.batch_id);
  };
  const actionError = start.error || cancel.error;
  return (
    <Page>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex max-w-board flex-col gap-1">
          <h2 className="text-title-3-semibold text-text-primary">{t('settings:aiFilenameBatch.title')}</h2>
          <p className="text-body-2-regular text-text-secondary">{t('settings:aiFilenameBatch.description')}</p>
        </div>
        <Button size="small" variant="secondary" disabled={query.isFetching || busy}
          onClick={refresh}>
          <RiRefreshLine aria-hidden />
          {t('settings:aiFilenameBatch.refresh')}
        </Button>
      </header>
      {actionError ? <Note tone="error" title={t('settings:aiFilenameBatch.actionFailed')}>
        {errorMessage(actionError)}
      </Note> : null}
      {query.isError ? <Note tone="error" title={t('settings:aiFilenameBatch.loadFailed')}>
        {errorMessage(query.error)}
      </Note> : null}
      {query.isPending ? <p role="status" className="text-body-2-regular text-text-tertiary">
        {t('settings:aiFilenameBatch.loading')}
      </p> : null}
      {payload ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-floating border border-separator-border bg-background-secondary-default p-5">
            <div className="flex flex-col gap-1">
              <p className="text-body-medium text-text-primary tabular-nums">
                {t('settings:aiFilenameBatch.eligibleTotal', { count: payload.total })}
              </p>
              <p className="text-caption-1-regular text-text-secondary tabular-nums">
                {t('settings:aiFilenameBatch.pendingTotal', { count: payload.pending_total })}
                {' · '}
                {t('settings:aiFilenameBatch.limitLine', {
                  limit: payload.limit, interval: payload.interval,
                })}
              </p>
            </div>
            <Button size="small" leadingIcon={RiPlayLine}
              disabled={!payload.total || active || busy || query.isFetching}
              onClick={() => { void confirmStart() }}>
              {t('settings:aiFilenameBatch.start')}
            </Button>
          </div>
          {active && batch ? <BatchProgress batch={batch} busy={busy} onCancel={() => { void confirmCancel() }} /> : null}
          {!active && batch ? <BatchOutcome batch={batch} /> : null}
          {!active && payload.total === 0 ? (
            <EmptyState icon={RiInboxLine} title={t('settings:aiFilenameBatch.emptyTitle')}>
              {t('settings:aiFilenameBatch.emptyHint')}
              <div className="mt-3">
                <LinkButton href="/settings/ai_filename_guess" size="small">
                  {t('settings:aiFilenameBatch.backToSettings')}
                </LinkButton>
              </div>
            </EmptyState>
          ) : null}
          {payload.items.length ? <section className="flex flex-col gap-2">
            <h3 className="text-body-medium text-text-primary">{t('settings:aiFilenameBatch.listTitle')}</h3>
            <p className="text-caption-1-regular text-text-tertiary">{t('settings:aiFilenameBatch.listHint')}</p>
            <ul className="flex max-h-96 flex-col gap-1 overflow-y-auto rounded-floating border border-separator-border bg-background-secondary-default p-3">
              {payload.items.map(item => (
                <li key={item.asset_id} className="font-mono text-caption-1-regular wrap-anywhere text-text-secondary">
                  {item.name}
                </li>
              ))}
            </ul>
          </section> : null}
        </>
      ) : null}
    </Page>
  );
}
