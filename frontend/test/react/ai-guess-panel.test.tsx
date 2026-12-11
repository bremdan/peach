/* Item detail AI filename guess panel: lazy loading, trace rendering, and marker. */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AiGuessPanel } from '../../src/react/item-detail/ai-guess-panel';
import type { ItemDetailActions } from '../../src/react/item-detail/item-detail';
import { t } from '../../src/i18n';
import { mount, settle } from './render';

const record = {
  id: 7,
  filename: 'ABP-123.mp4',
  provider: 'deepseek',
  model: 'deepseek-flash',
  prompt_version: 'filename-guess-v2',
  created_at: '2026-12-01T12:00:00Z',
  raw_response: '{"code":"ABP-123"}',
  parsed_result: { code: 'ABP-123', title: 'Example', confidence: 0.9, basis: 'Matched the filename' },
  confidence: 0.9,
  basis: 'Matched the filename',
  route: { tier: 'auto' },
  review: null,
  can_rollback: true,
};

const actions = { toast: vi.fn(), failure: vi.fn() } as unknown as ItemDetailActions;

function serve(body: unknown) {
  const fetcher = vi.fn(async (_url: string) => ({ ok: true, status: 200, json: async () => body }));
  vi.stubGlobal('fetch', fetcher);
  return fetcher;
}

function mountPanel(summary: { auto_ingest?: boolean; count?: number } | undefined) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return mount(
    <QueryClientProvider client={client}>
      <AiGuessPanel id={1} summary={summary} actions={actions} />
    </QueryClientProvider>,
  );
}

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() });

describe('作品详情的 AI 猜测记录', () => {
  it('没有猜测时整块不出现，也不发请求', async () => {
    const fetcher = serve({});
    const host = await mountPanel(undefined);
    expect(host.querySelector('[data-item-ai-guess]')).toBeNull();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('先显示自动入库标记与条数，展开时才读全文', async () => {
    const fetcher = serve({ asset_id: 1, auto_ingest: true, records: [record] });
    const host = await mountPanel({ auto_ingest: true, count: 1 });
    expect(fetcher).not.toHaveBeenCalled();
    expect(host.textContent).toContain(t('catalog:detailAiGuess.autoIngested'));

    const details = host.querySelector('details')!;
    await act(async () => {
      details.open = true;
      details.dispatchEvent(new Event('toggle'));
    });
    await settle();

    expect(fetcher.mock.calls[0]?.[0]).toBe('/api/item-ai-guess?id=1');
    await vi.waitFor(() => expect(host.textContent).toContain('Matched the filename'));
    expect(host.textContent).toContain(`${Math.round(record.confidence * 100)}%`);
    expect(host.textContent).toContain(t('catalog:detailAiGuess.routeAuto'));
    expect(host.textContent).toContain(t('catalog:detailAiGuess.rollback'));
  });
});
