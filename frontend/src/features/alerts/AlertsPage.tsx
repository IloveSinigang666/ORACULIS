/** Alert inbox + notification channels (#110–#112). */

import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type AlertInfo, type NotificationChannelInfo } from '../../lib/api'
import {
  browserNotificationsSupported,
  browserNotifyEnabled,
  setBrowserNotifyEnabled,
} from '../../lib/browserNotify'

const SEVERITIES = ['info', 'minor', 'moderate', 'severe', 'critical'] as const
const SEVERITY_LABEL: Record<string, string> = {
  info: 'Info',
  minor: 'Minor',
  moderate: 'Moderate',
  severe: 'Severe',
  critical: 'Critical',
}

function Panel({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#1b1b1b]">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
        <h2 className="text-sm font-semibold text-slate-200">{title}</h2>
        {actions}
      </div>
      <div className="p-4">{children}</div>
    </div>
  )
}

const inputCls = 'rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200'

export function AlertsPage() {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({
    name: '',
    kind: 'ntfy' as 'ntfy' | 'webhook',
    target: '',
    secret: '',
    min_severity: 1,
  })
  const [notifyOn, setNotifyOn] = useState(browserNotifyEnabled())
  const [permissionMsg, setPermissionMsg] = useState<string | null>(null)

  const { data: alerts, isLoading } = useQuery({
    queryKey: ['alerts-full'],
    queryFn: () => api.alerts(),
    refetchInterval: 10_000,
  })
  const { data: channels } = useQuery({
    queryKey: ['notify-channels'],
    queryFn: api.notifyChannels,
    refetchInterval: 15_000,
  })
  const { data: deliveries } = useQuery({
    queryKey: ['notify-deliveries'],
    queryFn: api.notifyDeliveries,
    refetchInterval: 15_000,
  })
  const { data: stats } = useQuery({
    queryKey: ['notify-stats'],
    queryFn: api.notifyStats,
    refetchInterval: 15_000,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['notify-channels'] })
    queryClient.invalidateQueries({ queryKey: ['notify-deliveries'] })
    queryClient.invalidateQueries({ queryKey: ['notify-stats'] })
    queryClient.invalidateQueries({ queryKey: ['alerts-full'] })
  }

  const acknowledge = useMutation({ mutationFn: api.acknowledgeAlert, onSuccess: invalidate })
  const createChannel = useMutation({
    mutationFn: () =>
      api.createNotifyChannel({
        name: form.name,
        kind: form.kind,
        target: form.target,
        secret: form.secret || null,
        min_severity: form.min_severity,
      }),
    onSuccess: () => {
      setForm({ name: '', kind: 'ntfy', target: '', secret: '', min_severity: 1 })
      invalidate()
    },
  })
  const toggleChannel = useMutation({
    mutationFn: (channel: NotificationChannelInfo) =>
      api.updateNotifyChannel(channel.id, { enabled: !channel.enabled }),
    onSuccess: invalidate,
  })
  const testChannel = useMutation({ mutationFn: api.testNotifyChannel, onSuccess: invalidate })
  const removeChannel = useMutation({ mutationFn: api.deleteNotifyChannel, onSuccess: invalidate })

  const openAlerts = alerts?.filter((alert) => !alert.acknowledged) ?? []
  const acknowledged = alerts?.filter((alert) => alert.acknowledged) ?? []

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Alerts</h1>
          <p className="text-xs text-slate-500">
            Alert inbox (#110) · desktop notifications (#111) · ntfy + webhook delivery (#111, #112)
          </p>
        </div>
        <div className="flex items-center gap-3">
          {permissionMsg && <span className="text-[10px] text-slate-500">{permissionMsg}</span>}
          <button
            disabled={!browserNotificationsSupported()}
            onClick={async () => {
              const enabled = await setBrowserNotifyEnabled(!notifyOn)
              setNotifyOn(enabled)
              setPermissionMsg(
                enabled
                  ? 'Desktop notifications enabled'
                  : Notification.permission === 'denied'
                    ? 'Desktop notifications blocked by the browser'
                    : 'Desktop notifications disabled',
              )
            }}
            className={`rounded-md px-3 py-1.5 text-xs ${
              notifyOn
                ? 'bg-slate-200 text-slate-900 hover:bg-white'
                : 'border border-slate-700 text-slate-300 hover:border-slate-500'
            } disabled:opacity-40`}
          >
            {notifyOn ? 'Desktop alerts: ON' : 'Enable desktop alerts'}
          </button>
        </div>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="grid gap-3 sm:grid-cols-4">
          {[
            { label: 'Open alerts', value: openAlerts.length },
            { label: 'Acknowledged', value: acknowledged.length },
            { label: 'Channels', value: `${stats?.enabled ?? 0}/${stats?.channels ?? 0}` },
            { label: 'Deliveries', value: `${stats?.sent ?? 0} sent · ${stats?.failed ?? 0} failed` },
          ].map((card) => (
            <div key={card.label} className="rounded-lg border border-slate-800 bg-[#1b1b1b] px-4 py-3">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">{card.label}</div>
              <div className="mt-1 text-xl font-semibold text-slate-100">{card.value}</div>
            </div>
          ))}
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Panel title={`Alert inbox (${openAlerts.length} open)`}>
            {isLoading && <p className="text-xs text-slate-500">Loading…</p>}
            {!isLoading && openAlerts.length === 0 && (
              <p className="text-xs text-slate-500">No open alerts.</p>
            )}
            <ul className="space-y-2">
              {openAlerts.map((alert: AlertInfo) => (
                <li key={alert.id} className="rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-200/10 px-1.5 py-0.5 text-[10px] uppercase tracking-widest text-slate-300">
                      {SEVERITY_LABEL[alert.severity] ?? alert.severity}
                    </span>
                    <span className="text-[10px] text-slate-500">{new Date(alert.created_at).toLocaleString()}</span>
                    <span className="flex-1" />
                    <button
                      onClick={() => acknowledge.mutate(alert.id)}
                      className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                    >
                      acknowledge
                    </button>
                  </div>
                  <p className="mt-1 text-slate-200">{alert.message}</p>
                </li>
              ))}
            </ul>
            {acknowledged.length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] uppercase tracking-widest text-slate-500">
                  Acknowledged ({acknowledged.length})
                </summary>
                <ul className="mt-2 space-y-1">
                  {acknowledged.slice(0, 20).map((alert) => (
                    <li key={alert.id} className="truncate text-[11px] text-slate-500">
                      {new Date(alert.created_at).toLocaleTimeString()} · {alert.message}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Panel>

          <Panel title="Notification channels (#111, #112)">
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Name"
                className={inputCls}
              />
              <select
                value={form.kind}
                onChange={(e) => setForm({ ...form, kind: e.target.value as 'ntfy' | 'webhook' })}
                className={inputCls}
              >
                <option value="ntfy">ntfy</option>
                <option value="webhook">webhook</option>
              </select>
              <input
                value={form.target}
                onChange={(e) => setForm({ ...form, target: e.target.value })}
                placeholder={form.kind === 'ntfy' ? 'topic or https://ntfy.sh/topic' : 'https://host/hook'}
                className={inputCls + ' flex-1'}
              />
              <select
                value={form.min_severity}
                onChange={(e) => setForm({ ...form, min_severity: Number(e.target.value) })}
                className={inputCls}
              >
                {SEVERITIES.map((severity, rank) => (
                  <option key={severity} value={rank}>
                    ≥ {SEVERITY_LABEL[severity]}
                  </option>
                ))}
              </select>
              <input
                value={form.secret}
                onChange={(e) => setForm({ ...form, secret: e.target.value })}
                placeholder={form.kind === 'ntfy' ? 'token (optional)' : 'HMAC secret (optional)'}
                className={inputCls}
              />
              <button
                onClick={() => createChannel.mutate()}
                disabled={createChannel.isPending || !form.name || !form.target}
                className="rounded-md bg-slate-200 px-3 py-1 text-xs font-medium text-slate-900 hover:bg-white disabled:opacity-40"
              >
                Add
              </button>
            </div>

            <ul className="mt-3 divide-y divide-slate-800/60">
              {channels?.map((channel) => (
                <li key={channel.id} className="flex flex-wrap items-center gap-2 py-2 text-xs">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                      channel.enabled
                        ? 'bg-emerald-500/10 text-emerald-400'
                        : 'bg-slate-700/40 text-slate-500'
                    }`}
                  >
                    {channel.kind}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-slate-200">{channel.name}</div>
                    <div className="truncate font-mono text-[10px] text-slate-500">{channel.target}</div>
                    {channel.last_error && (
                      <div className="truncate text-[10px] text-red-400">{channel.last_error}</div>
                    )}
                  </div>
                  <span className="text-[10px] text-slate-500">≥ {SEVERITY_LABEL[SEVERITIES[channel.min_severity]]}</span>
                  <button
                    onClick={() => testChannel.mutate(channel.id)}
                    className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                  >
                    test
                  </button>
                  <button
                    onClick={() => toggleChannel.mutate(channel)}
                    className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                  >
                    {channel.enabled ? 'disable' : 'enable'}
                  </button>
                  <button
                    onClick={() => removeChannel.mutate(channel.id)}
                    className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300 hover:bg-red-900/60"
                  >
                    delete
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <Panel title="Delivery log">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[10px] uppercase tracking-widest text-slate-500">
                <th className="pb-2 pr-3">Time</th>
                <th className="pb-2 pr-3">Channel</th>
                <th className="pb-2 pr-3">Status</th>
                <th className="pb-2">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {deliveries?.map((delivery) => (
                <tr key={delivery.id}>
                  <td className="py-1.5 pr-3 text-slate-500">
                    {new Date(delivery.created_at).toLocaleTimeString()}
                  </td>
                  <td className="py-1.5 pr-3 text-slate-300">{delivery.channel}</td>
                  <td
                    className={`py-1.5 pr-3 ${
                      delivery.status === 'sent' ? 'text-emerald-400' : 'text-red-400'
                    }`}
                  >
                    {delivery.status}
                  </td>
                  <td className="max-w-[28rem] truncate py-1.5 font-mono text-[10px] text-slate-500">
                    {delivery.detail}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {deliveries?.length === 0 && <p className="text-xs text-slate-500">No deliveries yet.</p>}
        </Panel>
      </div>
    </div>
  )
}
