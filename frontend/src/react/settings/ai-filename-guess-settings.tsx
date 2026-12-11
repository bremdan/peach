/* 「AI 猜文件名」的本机设置：服务商预设、endpoint 与模型、API key、两档置信线、
 * 批量补跑节奏和总开关。数据只走 `/api/configuration/ai-filename-guess`；key 永远只在
 * 系统凭据库里，这一页只显示「已保存」，不回显任何字符。
 *
 * 总开关只有在本机测试连接通过后才会解锁；换服务商、地址或模型都会重新上锁。阈值每次
 * 保存都会在服务端留痕，这里只把最近几次调整列出来。 */
import { useEffect, useState } from 'react';
import { Button } from '@/components/base/buttons/button';
import { LinkButton } from '@/components/base/buttons/link-button';
import { Input } from '@/components/base/input/input';
import { Switch } from '@/components/base/switch/switch';
import { SettingsRow } from '@/components/application/settings/settings-rows';

import { apiGet, apiSend, errorMessage } from '../../api';
import type { AiFilenameGuessState } from '../bundle';
import { AiFilenameBatchStatus } from '../ai-filename-guess/batch-status';
import { Select, SelectItem } from '../components/select';
import { serverLabel } from '../../core/server-text';
import { ErrorText, Footer, Help, Rows, Section, Stack } from './section';
import { busyProps, useAction } from './use-action';
import { t } from '../../i18n';

const URL = '/api/configuration/ai-filename-guess';
const TEST_URL = `${URL}/test`;

interface Form {
  provider: string;
  endpoint: string;
  model: string;
  timeout: string;
  auto_threshold: string;
  review_threshold: string;
  batch_interval: string;
  batch_limit: string;
  enabled: boolean;
  api_key: string;
  clear_key: boolean;
}

const asForm = (state: AiFilenameGuessState): Form => ({
  provider: state.provider || 'stone',
  endpoint: state.endpoint || '',
  model: state.model || '',
  timeout: String(state.timeout ?? 30),
  auto_threshold: String(state.auto_threshold ?? 0.8),
  review_threshold: String(state.review_threshold ?? 0.4),
  batch_interval: String(state.batch_interval ?? 2),
  batch_limit: String(state.batch_limit ?? 200),
  enabled: state.enabled === true,
  api_key: '',
  clear_key: false,
});

const number = (value: string) => (value.trim() ? Number(value) : 0);

function bodyOf(form: Form, includeKey: boolean): Record<string, unknown> {
  const body: Record<string, unknown> = {
    provider: form.provider,
    endpoint: form.endpoint,
    model: form.model,
    timeout: number(form.timeout),
    enabled: form.enabled,
    auto_threshold: number(form.auto_threshold),
    review_threshold: number(form.review_threshold),
    batch_interval: number(form.batch_interval),
    batch_limit: number(form.batch_limit),
    clear_key: form.clear_key,
  };
  if (includeKey && form.api_key.trim()) body.api_key = form.api_key.trim();
  return body;
}

const presetLabel = (provider: string) =>
  serverLabel(`labels.aiFilenameGuess.preset.${provider}`, provider);

export function AiFilenameGuessSettings({ receipt }: { receipt(message: string): void }) {
  const [state, setState] = useState<AiFilenameGuessState | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [loadError, setLoadError] = useState('');
  const [tested, setTested] = useState(false);
  const action = useAction();

  useEffect(() => {
    const controller = new AbortController();
    void apiGet<AiFilenameGuessState>(URL, controller.signal).then((next) => {
      if (controller.signal.aborted) return;
      if (!next || !Array.isArray(next.presets) || !next.defaults) {
        setLoadError(t('settings:aiFilenameGuess.loadFailed'));
        return;
      }
      setState(next);
      setForm(asForm(next));
      setTested(next.connection_test_passed);
    }).catch((cause) => {
      if (!controller.signal.aborted) setLoadError(errorMessage(cause));
    });
    return () => controller.abort();
  }, []);

  if (!form || !state) {
    return (
      <Section title={t('settings:aiFilenameGuess.title')}>
        <Stack><ErrorText>{loadError || t('settings:aiFilenameGuess.loadFailed')}</ErrorText></Stack>
      </Section>
    );
  }

  const settle = (next: AiFilenameGuessState, message: string) => {
    setState(next);
    setForm(asForm(next));
    setTested(next.connection_test_passed);
    receipt(message);
  };
  const update = (patch: Partial<Form>) => setForm((current) => current ? { ...current, ...patch } : current);
  const editCoordinates = (patch: Partial<Form>) => {
    update(patch);
    setTested(false);
    action.setError('');
  };
  const canEnable = Boolean(form.endpoint.trim()) && (state.key_present || Boolean(form.api_key.trim()))
    && state.credential_available && tested;

  const save = () => {
    void action.run('save',
      (signal) => apiSend<AiFilenameGuessState>(URL, bodyOf({ ...form, clear_key: false }, true), 'POST', signal),
      (next) => settle(next, t('settings:aiFilenameGuess.saved')));
  };
  const test = () => {
    void action.run('test',
      (signal) => apiSend<AiFilenameGuessState>(TEST_URL, bodyOf({ ...form, clear_key: false }, true), 'POST', signal),
      (next) => settle(next, t('settings:aiFilenameGuess.testPassed')));
  };

  return (
    <Section id="aiFilenameGuess" title={t('settings:aiFilenameGuess.title')} onSubmit={(event) => {
      event.preventDefault();
      save();
    }}>
      <Rows>
        <SettingsRow label={t('settings:aiFilenameGuess.preset')} description={t('settings:aiFilenameGuess.presetHelp')}>
          <Select aria-label={t('settings:aiFilenameGuess.preset')} selectedKey={form.provider}
            isDisabled={Boolean(action.busy)}
            onSelectionChange={(key) => { if (key !== null) editCoordinates({ provider: String(key) }); }}>
            {state.presets.map((preset) => <SelectItem key={preset} id={preset}>{presetLabel(preset)}</SelectItem>)}
          </Select>
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.endpoint')} description={t('settings:aiFilenameGuess.endpointHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.endpoint')} className="w-full max-w-xl"
            autoComplete="off" placeholder={t('settings:aiFilenameGuess.endpoint')}
            value={form.endpoint} onChange={(endpoint) => editCoordinates({ endpoint })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.model')} description={t('settings:aiFilenameGuess.modelHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.model')} className="w-60"
            autoComplete="off" placeholder={state.defaults.model}
            value={form.model} onChange={(model) => editCoordinates({ model })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.apiKey')} description={t('settings:aiFilenameGuess.apiKeyHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.apiKey')} type="password" className="w-72"
            autoComplete="new-password"
            placeholder={state.key_present ? t('settings:aiFilenameGuess.apiKeyMask') : t('settings:aiFilenameGuess.apiKey')}
            value={form.api_key} onChange={(api_key) => { update({ api_key }); setTested(false); }}
            isDisabled={Boolean(action.busy) || !state.credential_available} />
        </SettingsRow>
        {state.key_present ? (
          <SettingsRow label={t('settings:aiFilenameGuess.clearKey')} description={t('settings:aiFilenameGuess.apiKeySaved')}>
            <Switch aria-label={t('settings:aiFilenameGuess.clearKey')} isSelected={form.clear_key}
              isDisabled={Boolean(action.busy) || !state.credential_available}
              onChange={(clear_key) => { update({ clear_key }); setTested(false); }} />
          </SettingsRow>
        ) : null}
        <SettingsRow label={t('settings:aiFilenameGuess.autoThreshold')} description={t('settings:aiFilenameGuess.autoThresholdHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.autoThreshold')} inputMode="decimal"
            className="w-32" value={form.auto_threshold}
            onChange={(auto_threshold) => update({ auto_threshold })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.reviewThreshold')} description={t('settings:aiFilenameGuess.reviewThresholdHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.reviewThreshold')} inputMode="decimal"
            className="w-32" value={form.review_threshold}
            onChange={(review_threshold) => update({ review_threshold })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.batchInterval')} description={t('settings:aiFilenameGuess.batchIntervalHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.batchInterval')} inputMode="numeric"
            className="w-32" value={form.batch_interval}
            onChange={(batch_interval) => update({ batch_interval })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.batchLimit')} description={t('settings:aiFilenameGuess.batchLimitHelp')}>
          <Input aria-label={t('settings:aiFilenameGuess.batchLimit')} inputMode="numeric"
            className="w-32" value={form.batch_limit}
            onChange={(batch_limit) => update({ batch_limit })}
            isDisabled={Boolean(action.busy)} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameGuess.featureSwitch')} description={t('settings:aiFilenameGuess.featureSwitchHelp')}>
          <Switch aria-label={t('settings:aiFilenameGuess.featureSwitch')} isSelected={form.enabled}
            isDisabled={Boolean(action.busy) || (!form.enabled && !canEnable)}
            onChange={(enabled) => update({ enabled })} />
        </SettingsRow>
        <SettingsRow label={t('settings:aiFilenameReview.title')} description={t('settings:aiFilenameReview.openHint')}>
          <LinkButton size="small" href="/settings/ai_filename_guess/review">
            {t('settings:aiFilenameReview.openQueue')}
          </LinkButton>
        </SettingsRow>
        <AiFilenameBatchStatus />
      </Rows>
      <Stack divided>
        <Help>{t('settings:aiFilenameGuess.disclosure')}</Help>
        {!tested ? <Help>{t('settings:aiFilenameGuess.testRequired')}</Help> : null}
        {!state.credential_available ? <ErrorText>{t('settings:aiFilenameGuess.credentialUnavailable')}</ErrorText> : null}
        {state.threshold_history.length ? (
          <div className="flex flex-col gap-1">
            <p className="text-body-medium text-text-primary">{t('settings:aiFilenameGuess.thresholdHistory')}</p>
            {state.threshold_history.slice(-5).reverse().map((entry, index) => (
              <p key={`${entry.at}-${index}`} className="text-body-2-regular text-text-secondary">
                {t('settings:aiFilenameGuess.thresholdHistoryEntry', {
                  time: entry.at, auto: entry.auto_threshold, review: entry.review_threshold,
                })}
              </p>
            ))}
          </div>
        ) : null}
        {action.error ? <ErrorText>{action.error}</ErrorText> : null}
      </Stack>
      <Footer>
        <Button variant="secondary" onClick={test}
          disabled={Boolean(action.busy) || !state.credential_available || !form.endpoint.trim()}
          {...busyProps(action.busy === 'test')}>{t('settings:aiFilenameGuess.testConnection')}</Button>
        <Button type="submit" {...busyProps(action.busy === 'save')}>{t('settings:shared.saveSettings')}</Button>
      </Footer>
    </Section>
  );
}
