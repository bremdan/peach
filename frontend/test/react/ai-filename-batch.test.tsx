import { QueryClientProvider } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';

import * as legacyUi from '@peach/legacy/ui';
import { AiFilenameBatchPage } from '../../src/react/ai-filename-guess/batch-page';
import { queryClient } from '../../src/react/query';
import { buttonNamed, click, mount } from './render';

afterEach(() => queryClient.clear());

const item = (asset_id: number, name: string) => ({ asset_id, name });

function payload(overrides: Record<string, unknown> = {}) {
  return {
    total: 3, pending_total: 4,
    items: [item(1, 'a.mp4'), item(2, 'b.mp4'), item(3, 'c.mp4')],
    limit: 200, interval: 2, batch: null,
    ...overrides,
  };
}

function serve(initial: Record<string, unknown>) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      const body = JSON.parse(String(init.body));
      calls.push({ url, body });
      return { ok: true, json: async () => ({ ok: true, total: 3, pending_total: 4, batch: initial.batch }) };
    }
    return { ok: true, json: async () => ({ ...initial }) };
  }));
  return calls;
}

it('待补全列表显示待处理件数，确认后按件数与间隔发起批量', async () => {
  const calls = serve(payload());
  const confirm = vi.spyOn(legacyUi, 'confirmModal')
    .mockResolvedValue({ confirmed: true } as never);
  const toast = vi.fn();
  const host = await mount(<QueryClientProvider client={queryClient}>
    <AiFilenameBatchPage toast={toast} />
  </QueryClientProvider>);
  await vi.waitFor(() => expect(host.textContent).toContain('3 部作品仍需要猜测'));
  expect(host.textContent).toContain('a.mp4');
  await click(buttonNamed('AI 批量猜测', host));
  await vi.waitFor(() => expect(calls).toHaveLength(1));

  expect(confirm.mock.calls[0][0].body).toContain('3 部作品');
  expect(calls).toEqual([{
    url: '/api/ai-filename-guess/batch', body: { action: 'start' },
  }]);
  expect(toast).toHaveBeenCalledWith('批量猜测已开始');
});

it('限流停批后显示停止原因，不再提供继续运行', async () => {
  serve(payload({
    total: 2, batch: {
      batch_id: 'b1', status: 'rate_limited', total: 3, pending_total: 4,
      processed: 2, succeeded: 1, skipped: 0, failed: 1, last_error: 'rate_limited',
      current_asset_id: null, current_filename: '', started_at: 1, finished_at: 2,
    },
  }));
  const host = await mount(<QueryClientProvider client={queryClient}>
    <AiFilenameBatchPage toast={vi.fn()} />
  </QueryClientProvider>);
  await vi.waitFor(() => expect(host.textContent).toContain('批量已停止：触发限流'));
  expect(host.textContent).toContain('API 已限流');
  expect(buttonNamed('取消', host)).toBeNull();
});
