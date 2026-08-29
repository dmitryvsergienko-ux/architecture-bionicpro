/**
 * Клиент Auth BFF.
 *
 * Ни access-, ни refresh-токен во фронтенд не попадают: браузер оперирует
 * только сессионной cookie, которую выставляет BFF, и CSRF-токеном.
 */

const BFF = process.env.REACT_APP_BFF_URL || 'http://localhost:8001';
const CSRF_COOKIE = process.env.REACT_APP_CSRF_COOKIE || '__Host-bp_csrf';

export interface Session {
  authenticated: boolean;
  username?: string;
  roles?: string[];
}

export interface ReportTotals {
  events_total: number;
  gestures_recognized: number;
  slow_events: number;
  errors_total: number;
  avg_latency_ms: number;
  avg_confidence: number;
  p95_latency_ms: number;
  max_latency_ms: number;
  min_battery_pct: number;
  slow_events_share: number;
}

export interface ProstheticSummary {
  prosthetic_id: string;
  model: string;
  serial_number: string;
  days: number;
  events_total: number;
  slow_events: number;
  errors_total: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  avg_confidence: number;
  max_latency_ms: number;
  min_battery_pct: number;
}

export interface Report {
  user: { username: string; full_name: string; country: string };
  /** Период, за который реально построен отчёт (усечён по готовности витрины). */
  period: { from: string; to: string };
  /** Период, который запросил пользователь. */
  requested_period?: { from: string; to: string };
  /** По какую дату ETL довёл витрину. */
  data_ready_through?: string;
  /** Пояснение, если период пришлось усечь. */
  notice?: string;
  generated_at: string;
  totals: Partial<ReportTotals>;
  prosthetics: ProstheticSummary[];
  daily: Array<Record<string, string | number>>;
}

function csrfToken(): string {
  const match = document.cookie.match(
    new RegExp('(?:^|;\\s*)' + CSRF_COOKIE.replace(/[-]/g, '\\$&') + '=([^;]*)')
  );
  return match ? decodeURIComponent(match[1]) : '';
}

export function loginUrl(): string {
  return `${BFF}/auth/login`;
}

export async function fetchSession(): Promise<Session> {
  const response = await fetch(`${BFF}/auth/session`, { credentials: 'include' });
  if (!response.ok) {
    return { authenticated: false };
  }
  return response.json();
}

export async function logout(): Promise<string> {
  const response = await fetch(`${BFF}/auth/logout`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'X-CSRF-Token': csrfToken() },
  });
  const body = await response.json();
  return body.logout_url as string;
}

async function callReports(params: Record<string, string>): Promise<Response> {
  const query = new URLSearchParams(params).toString();
  const response = await fetch(`${BFF}/api/reports?${query}`, {
    credentials: 'include',
    headers: { 'X-CSRF-Token': csrfToken() },
  });
  if (response.status === 401) {
    throw new Error('Сессия истекла, войдите заново');
  }
  if (response.status === 403) {
    throw new Error('Недостаточно прав: отчёт доступен только носителям роли prothetic_user');
  }
  if (!response.ok) {
    throw new Error(`Сервис отчётов вернул ${response.status}`);
  }
  return response;
}

export async function fetchReport(days: number): Promise<Report> {
  const response = await callReports({ format: 'json', days: String(days) });
  return response.json();
}

export async function downloadReportCsv(days: number): Promise<void> {
  const response = await callReports({ format: 'csv', days: String(days) });
  const blob = await response.blob();

  const disposition = response.headers.get('Content-Disposition') || '';
  const match = disposition.match(/filename="?([^";]+)"?/);
  const filename = match ? match[1] : 'bionicpro-report.csv';

  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
