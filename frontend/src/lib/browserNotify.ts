/** Browser desktop notifications for alerts (#111 client half). */

const STORAGE_KEY = 'oraculis.browserNotifications'

export function browserNotificationsSupported(): boolean {
  return typeof window !== 'undefined' && 'Notification' in window
}

export function browserNotifyEnabled(): boolean {
  if (!browserNotificationsSupported()) return false
  return Notification.permission === 'granted' && localStorage.getItem(STORAGE_KEY) === 'on'
}

export async function setBrowserNotifyEnabled(enabled: boolean): Promise<boolean> {
  if (!browserNotificationsSupported()) return false
  if (!enabled) {
    localStorage.setItem(STORAGE_KEY, 'off')
    return false
  }
  const permission = await Notification.requestPermission()
  const granted = permission === 'granted'
  localStorage.setItem(STORAGE_KEY, granted ? 'on' : 'off')
  return granted
}

export function notifyAlert(alert: { severity?: string; message?: string }): void {
  if (!browserNotifyEnabled()) return
  try {
    new Notification(`ORACULIS · ${alert.severity ?? 'alert'}`, {
      body: alert.message ?? 'New intelligence alert',
      tag: 'oraculis-alert',
    })
  } catch {
    // Some browsers require a service worker; non-fatal.
  }
}
