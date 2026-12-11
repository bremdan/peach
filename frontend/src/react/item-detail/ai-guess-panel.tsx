/* Item detail AI filename guesses (ticket 3b).
 *
 * The panel stays hidden until the asset has at least one guess. Auto-ingested
 * guesses carry a badge, and only the active automatic guess offers rollback.
 * Each row shows the route, confidence, review decision, basis, parsed result,
 * and raw provider response from the data layer. */
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { RiArrowGoBackLine } from '@remixicon/react';
import { confirmModal } from '@peach/legacy/ui';

import { Button } from '@/components/base/buttons/button';
import { errorMessage } from '../../api';
import { queryClient } from '../query';
import { localTime } from '../time';
import { t } from '../../i18n';
import { itemKey, type ItemDetailActions } from './item-detail';
import {
  aiGuessKey, fetchAiGuess, rollbackAiGuess,
  type AiGuessRecord,
} from './ai-guess';
import './ai-guess-panel.css';

const routeName = (tier: unknown) => {
  switch (tier) {
    case 'auto': return t('catalog:detailAiGuess.routeAuto');
    case 'review': return t('catalog:detailAiGuess.routeReview');
    case 'unrecognized': return t('catalog:detailAiGuess.routeUnrecognized');
    case 'failed': return t('catalog:detailAiGuess.routeFailed');
    default: return t('catalog:detailAiGuess.unknown');
  }
};

const statusName = (status: string) => {
  switch (status) {
    case 'pending': return t('catalog:detailAiGuess.statusPending');
    case 'accepted': return t('catalog:detailAiGuess.statusAccepted');
    case 'modified_accepted': return t('catalog:detailAiGuess.statusModifiedAccepted');
    case 'rejected': return t('catalog:detailAiGuess.statusRejected');
    case 'rolled_back': return t('catalog:detailAiGuess.statusRolledBack');
    default: return t('catalog:detailAiGuess.unknown');
  }
};

const routeTier = (record: AiGuessRecord) =>
  typeof record.route.tier === 'string' ? record.route.tier : '';

const confidenceText = (record: AiGuessRecord) => record.confidence == null
  ? t('catalog:detailAiGuess.unknown')
  : t('catalog:detailAiGuess.confidenceValue', { percent: Math.round(record.confidence * 100) });

function RecordRow({ record, busy, onRollback }: {
  record: AiGuessRecord; busy: boolean; onRollback(record: AiGuessRecord): void;
}) {
  return (
    <article data-ai-guess-record={record.id}>
      <div data-ai-guess-meta="">
        <span data-ai-guess-time="">{localTime(record.created_at)}</span>
        <span data-ai-guess-provider="">{record.provider} / {record.model}</span>
        <span>{t('catalog:detailAiGuess.confidence')}<b>{confidenceText(record)}</b></span>
        <span>{t('catalog:detailAiGuess.route')}<b>{routeName(routeTier(record))}</b></span>
        <span>{t('catalog:detailAiGuess.decision')}<b>{record.review ? statusName(record.review.status) : t('catalog:detailAiGuess.noDecision')}</b></span>
      </div>
      <p data-ai-guess-basis="">
        <b>{t('catalog:detailAiGuess.basis')}</b>
        <span>{record.basis || t('catalog:detailAiGuess.unknown')}</span>
      </p>
      <div data-ai-guess-details="">
        <details>
          <summary>{t('catalog:detailAiGuess.parsedResult')}</summary>
          <pre>{JSON.stringify(record.parsed_result, null, 2)}</pre>
        </details>
        <details>
          <summary>{t('catalog:detailAiGuess.rawResponse')}</summary>
          <pre>{record.raw_response || t('catalog:detailAiGuess.unknown')}</pre>
        </details>
      </div>
      {record.can_rollback ? (
        <Button variant="secondary" size="small" disabled={busy} onClick={() => onRollback(record)}>
          <RiArrowGoBackLine aria-hidden />
          {t('catalog:detailAiGuess.rollback')}
        </Button>
      ) : null}
    </article>
  );
}

export function AiGuessPanel({ id, summary, actions }: {
  id: number; summary?: { auto_ingest?: boolean; count?: number }; actions: ItemDetailActions;
}) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const autoIngest = !!summary?.auto_ingest;
  const count = Number(summary?.count || 0);
  const query = useQuery({
    queryKey: aiGuessKey(id),
    queryFn: ({ signal }) => fetchAiGuess(id, signal),
    enabled: open,
  });
  if (!autoIngest && !count) return null;
  const data = query.data;
  const records = Array.isArray(data?.records) ? data.records : [];
  const rollback = (record: AiGuessRecord) => {
    if (busy) return;
    void confirmModal({
      title: t('catalog:detailAiGuess.rollbackTitle'),
      body: t('catalog:detailAiGuess.rollbackBody'),
      confirmLabel: t('catalog:detailAiGuess.rollbackConfirm'),
      danger: true,
      onConfirm: async () => {
        setBusy(true);
        try {
          await rollbackAiGuess(id, record.id);
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: aiGuessKey(id) }),
            queryClient.invalidateQueries({ queryKey: itemKey(id) }),
          ]);
          actions.toast(t('catalog:detailAiGuess.rollbackDone'));
        } finally {
          setBusy(false);
        }
      },
    });
  };
  return (
    <details data-item-ai-guess={autoIngest ? 'auto' : ''} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        <span data-ai-guess-title="">{t('catalog:detailAiGuess.title')}</span>
        {autoIngest ? <span data-ai-guess-badge="">{t('catalog:detailAiGuess.autoIngested')}</span> : null}
        <span data-ai-guess-count="">{t('catalog:detailAiGuess.count', { count: count || records.length })}</span>
        <svg data-ai-guess-chevron="" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <use href="#i-chevron-down" />
        </svg>
      </summary>
      <div data-ai-guess-body="">
        {data ? records.map((record) => (
          <RecordRow key={record.id} record={record} busy={busy} onRollback={rollback} />
        )) : query.isError ? <p data-ai-guess-error="">{errorMessage(query.error)}</p>
          : <p data-ai-guess-loading="">{t('catalog:detailAiGuess.loading')}</p>}
      </div>
    </details>
  );
}
