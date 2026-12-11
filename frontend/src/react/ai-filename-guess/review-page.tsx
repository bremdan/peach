/* AI filename guess review queue.
 *
 * Pending guesses between the review and automatic confidence thresholds are listed
 * with the original filename, the guessed code/title/performers, the basis and the
 * confidence. Each row can be accepted as-is, accepted after editing, or rejected.
 * The server applies metadata only on acceptance and records the decision against
 * the guess; low-confidence guesses and refusals never reach this page.
 */
import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { RiCheckLine, RiCloseLine, RiEditLine, RiInboxLine, RiRefreshLine } from '@remixicon/react';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';

import { errorMessage } from '../../api';
import { EmptyState } from '../components/empty-state';
import { Note } from '../components/note';
import { Page } from '../components/page';
import { queryClient } from '../query';
import { localTime } from '../time';
import { t } from '../../i18n';
import {
  decideReview, fetchReviewQueue, REVIEW_QUEUE_KEY, splitPerformers,
  type ReviewDecision, type ReviewQueueItem,
} from './review';

interface DecideInput {
  item: ReviewQueueItem;
  decision: ReviewDecision;
  code?: string;
  title?: string;
  performers?: string[];
}

const percent = (value: number) => Math.round(value * 100);

const decisionReceipt = (decision: ReviewDecision): string => {
  switch (decision) {
    case 'accepted': return t('settings:aiFilenameReview.acceptDone');
    case 'modified_accepted': return t('settings:aiFilenameReview.acceptChangesDone');
    default: return t('settings:aiFilenameReview.rejectDone');
  }
};

function ReviewCard({ item, busy, onDecide }: {
  item: ReviewQueueItem; busy: boolean; onDecide(input: DecideInput): void;
}) {
  const [code, setCode] = useState(item.code ?? '');
  const [title, setTitle] = useState(item.title ?? '');
  const [performers, setPerformers] = useState(item.performers.join(', '));
  const edited = splitPerformers(performers);
  return (
    <section data-ai-review-item={item.guess_id}
      className="flex flex-col gap-4 rounded-floating border border-separator-border bg-background-secondary-default p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-caption-1-regular text-text-tertiary">{t('settings:aiFilenameReview.originalFilename')}</p>
          <p className="font-mono text-body-medium wrap-anywhere text-text-primary">{item.filename}</p>
        </div>
        <span className="rounded-sm bg-background-primary-hover px-2 py-1 text-caption-1-regular text-text-secondary">
          {t('settings:aiFilenameReview.confidenceValue', { percent: percent(item.confidence) })}
        </span>
      </div>
      <p className="text-caption-1-regular text-text-tertiary">
        {t('settings:aiFilenameReview.guessMeta', {
          provider: item.provider, model: item.model, time: localTime(item.created_at),
        })}
      </p>
      <div className="flex flex-wrap gap-3">
        <label className="flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary">
          {t('settings:aiFilenameReview.code')}
          <Input aria-label={t('settings:aiFilenameReview.code')} value={code} onChange={setCode} />
        </label>
        <label className="flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary">
          {t('settings:aiFilenameReview.titleField')}
          <Input aria-label={t('settings:aiFilenameReview.titleField')} value={title} onChange={setTitle} />
        </label>
        <label className="flex min-w-56 flex-1 flex-col gap-1 text-caption-1-regular text-text-tertiary">
          {t('settings:aiFilenameReview.performers')}
          <Input aria-label={t('settings:aiFilenameReview.performers')} value={performers}
            onChange={setPerformers} placeholder={t('settings:aiFilenameReview.performersHint')} />
        </label>
      </div>
      <p className="text-body-2-regular text-text-secondary wrap-anywhere">
        <b className="text-text-primary">{t('settings:aiFilenameReview.basis')}</b>{' '}
        {item.basis || t('settings:aiFilenameReview.unknown')}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="small" disabled={busy}
          onClick={() => onDecide({ item, decision: 'accepted', code: item.code ?? '', title: item.title ?? '',
            performers: item.performers })}>
          <RiCheckLine aria-hidden />
          {t('settings:aiFilenameReview.accept')}
        </Button>
        <Button size="small" variant="secondary" disabled={busy}
          onClick={() => onDecide({ item, decision: 'modified_accepted', code, title, performers: edited })}>
          <RiEditLine aria-hidden />
          {t('settings:aiFilenameReview.acceptChanges')}
        </Button>
        <Button size="small" variant="secondary" disabled={busy}
          onClick={() => onDecide({ item, decision: 'rejected' })}>
          <RiCloseLine aria-hidden />
          {t('settings:aiFilenameReview.reject')}
        </Button>
      </div>
    </section>
  );
}

export function AiFilenameReviewPage({ toast }: { toast(message: string): void }) {
  const query = useQuery({
    queryKey: REVIEW_QUEUE_KEY,
    queryFn: ({ signal }) => fetchReviewQueue(signal),
  });
  const decide = useMutation({
    mutationFn: (input: DecideInput) => decideReview({
      guess_id: input.item.guess_id,
      decision: input.decision,
      ...(input.code === undefined ? {} : { code: input.code }),
      ...(input.title === undefined ? {} : { title: input.title }),
      ...(input.performers === undefined ? {} : { performers: input.performers }),
    }),
    onSuccess: (result, input) => {
      void queryClient.invalidateQueries({ queryKey: REVIEW_QUEUE_KEY });
      toast(decisionReceipt(result.status || input.decision));
    },
  });
  const items = query.data?.items ?? [];
  return (
    <Page>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex max-w-board flex-col gap-1">
          <h2 className="text-title-3-semibold text-text-primary">{t('settings:aiFilenameReview.title')}</h2>
          <p className="text-body-2-regular text-text-secondary">{t('settings:aiFilenameReview.description')}</p>
        </div>
        <Button size="small" variant="secondary" disabled={query.isFetching}
          onClick={() => { void query.refetch() }}>
          <RiRefreshLine aria-hidden />
          {t('settings:aiFilenameReview.refresh')}
        </Button>
      </header>
      {decide.isError ? <Note tone="error" title={t('settings:aiFilenameReview.decisionFailed')}>
        {errorMessage(decide.error)}
      </Note> : null}
      {query.isError ? <Note tone="error" title={t('settings:aiFilenameReview.loadFailed')}>
        {errorMessage(query.error)}
      </Note> : null}
      {query.isPending ? <p role="status" className="text-body-2-regular text-text-tertiary">
        {t('settings:aiFilenameReview.loading')}
      </p> : null}
      {query.data && items.length === 0 ? (
        <EmptyState icon={RiInboxLine} title={t('settings:aiFilenameReview.empty')}>
          {t('settings:aiFilenameReview.emptyHint')}
        </EmptyState>
      ) : null}
      <div className="flex flex-col gap-4">
        {items.map((item) => (
          <ReviewCard key={item.guess_id} item={item} busy={decide.isPending}
            onDecide={(input) => decide.mutate(input)} />
        ))}
      </div>
    </Page>
  );
}
