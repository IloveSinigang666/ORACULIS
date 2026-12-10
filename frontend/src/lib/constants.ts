/** Shared UI constants: severity palette, event type labels. */

export const SEVERITY_COLORS: Record<string, string> = {
  info: '#38bdf8', // sky
  minor: '#22c55e', // green
  moderate: '#eab308', // yellow
  severe: '#f97316', // orange
  critical: '#ef4444', // red
  alert: '#f43f5e', // rose
}

export const CAMERA_COLOR = '#e5e5e5' // light grey — pops on the greyscale globe

export function severityColor(severity: string): string {
  return SEVERITY_COLORS[severity] ?? '#64748b' // slate fallback
}

export const EVENT_TYPE_LABELS: Record<string, string> = {
  earthquake: 'Earthquake',
  weather: 'Weather',
  weather_observation: 'Weather obs',
  airspace_activity: 'Airspace',
  motion: 'Motion',
  object_detection: 'Objects',
  camera_status: 'Camera',
  camera_offline: 'Camera offline',
  alert: 'Alert',
}

export function eventTypeLabel(type: string): string {
  return EVENT_TYPE_LABELS[type] ?? type
}
