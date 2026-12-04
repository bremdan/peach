import { QueryClientProvider } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';

import { queryClient } from '../../src/react/query';
import { AiFilenameGuessSettings } from '../../src/react/settings/ai-filename-guess-settings';
import { buttonNamed, click, mount, section, settle, submit, type } from './render';

afterEach(() => queryClient.clear());

function state(overrides: Record<string, unknown> = {}) {
  return {
    provider: 'stone', endpoint: '', model: 'deepseek-flash', timeout: 30, enabled: false,
    auto_threshold: 0.8, review_threshold: 0.4, batch_interval: 2, batch_limit: 200,
    key_present: false, credential_available: true, connection_test_passed: false,
    presets: ['deepseek', 'stone'],
    defaults: {
      provider: 'stone', model: 'deepseek-flash', auto_threshold: 0.8,
      review_threshold: 0.4, batch_interval: 2, batch_limit: 200,
    },
    min_auto_threshold: 0.8, min_batch_interval: 1, max_batch_interval: 3600,
    max_batch_limit: 200, threshold_history: [],
    ...overrides,
  };
}

function serve(initial: Record<string, unknown>) {
  const sent: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    let body: Record<string, unknown> = {};
    if (init?.method === 'POST') {
      body = JSON.parse(String(init.body));
      sent.push({ url, body });
      if (url.endsWith('/test')) {
        initial = { ...initial, ...body, key_present: true, connection_test_passed: true };
      } else {
        initial = { ...initial, ...body };
      }
    }
    return { ok: true, json: async () => ({ ...initial }) };
  }));
  return sent;
}

it('测试连接通过后才解锁功能开关，并把配置与阈值一起保存', async () => {
  const sent = serve(state());
  const receipt = vi.fn();
  const host = await mount(<QueryClientProvider client={queryClient}>
    <AiFilenameGuessSettings receipt={receipt} />
  </QueryClientProvider>);
  await settle();

  expect(section(host, 'AI 猜文件名')?.textContent)
    .toContain('启用后，采集失败作品的文件名将发送到所配置的 API 服务');
  const toggle = host.querySelector<HTMLInputElement>('input[role="switch"][aria-label="启用 AI 猜文件名"]')!;
  expect(toggle.disabled).toBe(true);

  await type(host.querySelector<HTMLInputElement>('[aria-label="API 地址"]'), 'https://relay.example/v1');
  await type(host.querySelector<HTMLInputElement>('[aria-label="API key"]'), 'sk-secret-value');
  await click(buttonNamed('测试连接', host));
  await settle();

  expect(sent[0]).toEqual({
    url: '/api/configuration/ai-filename-guess/test',
    body: expect.objectContaining({ endpoint: 'https://relay.example/v1', api_key: 'sk-secret-value' }),
  });
  expect(host.querySelector('input[aria-label="API key"]')?.getAttribute('value') ?? '').toBe('');
  const unlocked = host.querySelector<HTMLInputElement>('input[role="switch"][aria-label="启用 AI 猜文件名"]')!;
  expect(unlocked.disabled).toBe(false);

  await click(unlocked);
  await submit(section(host, 'AI 猜文件名'));
  await settle();

  expect(sent[1]?.url).toBe('/api/configuration/ai-filename-guess');
  expect(sent[1]?.body).toEqual(expect.objectContaining({
    endpoint: 'https://relay.example/v1', enabled: true, auto_threshold: 0.8, review_threshold: 0.4,
  }));
  expect(receipt).toHaveBeenCalledWith('AI 猜文件名设置已保存。');
});
