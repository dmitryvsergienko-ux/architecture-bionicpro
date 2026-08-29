import React, { useCallback, useEffect, useState } from 'react';
import {
  Report,
  Session,
  downloadReportCsv,
  fetchReport,
  fetchSession,
  loginUrl,
  logout,
} from '../api';

const REQUIRED_ROLE = 'prothetic_user';
const PERIODS = [7, 30, 90];

const Metric: React.FC<{ label: string; value: string | number; hint?: string }> = ({
  label,
  value,
  hint,
}) => (
  <div className="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3">
    <div className="text-xs uppercase tracking-wide text-gray-500">{label}</div>
    <div className="mt-1 text-2xl font-semibold text-gray-900">{value}</div>
    {hint && <div className="mt-1 text-xs text-gray-500">{hint}</div>}
  </div>
);

const ReportPage: React.FC = () => {
  const [session, setSession] = useState<Session | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [days, setDays] = useState(30);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchSession()
      .then(setSession)
      .catch(() => setSession({ authenticated: false }));
  }, []);

  const handleReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setReport(await fetchReport(days));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось получить отчёт');
    } finally {
      setLoading(false);
    }
  }, [days]);

  const handleDownload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await downloadReportCsv(days);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось скачать отчёт');
    } finally {
      setLoading(false);
    }
  }, [days]);

  const handleLogout = useCallback(async () => {
    try {
      window.location.href = await logout();
    } catch {
      window.location.reload();
    }
  }, []);

  if (session === null) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-100 text-gray-600">
        Проверяем сессию…
      </div>
    );
  }

  if (!session.authenticated) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-gray-100">
        <h1 className="text-2xl font-bold text-gray-900">BionicPRO — отчёты о работе протеза</h1>
        <p className="max-w-md text-center text-sm text-gray-600">
          Вход выполняется через Auth BFF: токены остаются на сервере, браузер получает
          только сессионную cookie.
        </p>
        <a
          href={loginUrl()}
          className="rounded bg-blue-600 px-5 py-2 font-medium text-white hover:bg-blue-700"
        >
          Войти
        </a>
      </div>
    );
  }

  const allowed = (session.roles || []).includes(REQUIRED_ROLE);

  return (
    <div className="min-h-screen bg-gray-100 p-6">
      <div className="mx-auto max-w-5xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-white p-5 shadow">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Отчёты о работе протеза</h1>
            <p className="text-sm text-gray-500">
              Пользователь: <span className="font-medium">{session.username}</span> · роли:{' '}
              {(session.roles || []).join(', ') || '—'}
            </p>
          </div>
          <button
            onClick={handleLogout}
            className="rounded border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
          >
            Выйти
          </button>
        </header>

        {!allowed && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-5 text-amber-900">
            У вашей учётной записи нет роли <code>{REQUIRED_ROLE}</code>, поэтому отчёты
            недоступны. Сервис отчётов отклонит запрос с кодом 403 даже при прямом обращении.
          </div>
        )}

        {allowed && (
          <div className="rounded-lg bg-white p-5 shadow">
            <div className="flex flex-wrap items-center gap-3">
              <label className="text-sm text-gray-600">Период:</label>
              <select
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
                className="rounded border border-gray-300 px-3 py-2 text-sm"
              >
                {PERIODS.map((p) => (
                  <option key={p} value={p}>
                    последние {p} дней
                  </option>
                ))}
              </select>

              <button
                onClick={handleReport}
                disabled={loading}
                className={`rounded bg-blue-600 px-4 py-2 font-medium text-white hover:bg-blue-700 ${
                  loading ? 'cursor-not-allowed opacity-50' : ''
                }`}
              >
                {loading ? 'Готовим отчёт…' : 'Сформировать отчёт'}
              </button>

              <button
                onClick={handleDownload}
                disabled={loading}
                className={`rounded border border-blue-600 px-4 py-2 font-medium text-blue-700 hover:bg-blue-50 ${
                  loading ? 'cursor-not-allowed opacity-50' : ''
                }`}
              >
                Скачать CSV
              </button>
            </div>

            {error && (
              <div className="mt-4 rounded bg-red-100 p-4 text-red-700">{error}</div>
            )}
          </div>
        )}

        {report && (
          <div className="space-y-6">
            <div className="rounded-lg bg-white p-5 shadow">
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-lg font-semibold text-gray-900">
                  {report.user.full_name || report.user.username}
                </h2>
                <span className="text-sm text-gray-500">
                  {report.period.from} — {report.period.to}
                  {report.data_ready_through && (
                    <span className="ml-2 text-gray-400">
                      · витрина готова по {report.data_ready_through}
                    </span>
                  )}
                </span>
              </div>

              {report.notice && (
                <div className="mb-4 rounded border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
                  {report.notice}
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Metric
                  label="Событий"
                  value={(report.totals.events_total ?? 0).toLocaleString('ru-RU')}
                />
                <Metric
                  label="Средняя задержка"
                  value={`${report.totals.avg_latency_ms ?? 0} мс`}
                  hint={`p95 ${report.totals.p95_latency_ms ?? 0} мс`}
                />
                <Metric
                  label="Медленнее 100 мс"
                  value={`${((report.totals.slow_events_share ?? 0) * 100).toFixed(1)} %`}
                  hint={`${(report.totals.slow_events ?? 0).toLocaleString('ru-RU')} событий`}
                />
                <Metric
                  label="Средняя уверенность"
                  value={report.totals.avg_confidence ?? 0}
                  hint={`ошибок: ${report.totals.errors_total ?? 0}`}
                />
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg bg-white p-5 shadow">
              <h3 className="mb-3 text-base font-semibold text-gray-900">Протезы</h3>
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-gray-500">
                    <th className="py-2 pr-4">Серийный номер</th>
                    <th className="py-2 pr-4">Модель</th>
                    <th className="py-2 pr-4">Дней</th>
                    <th className="py-2 pr-4">Событий</th>
                    <th className="py-2 pr-4">Ср. задержка</th>
                    <th className="py-2 pr-4">p95</th>
                    <th className="py-2 pr-4">Мин. заряд</th>
                    <th className="py-2">Ошибок</th>
                  </tr>
                </thead>
                <tbody>
                  {report.prosthetics.map((item) => (
                    <tr key={item.prosthetic_id} className="border-b last:border-0">
                      <td className="py-2 pr-4 font-medium">{item.serial_number}</td>
                      <td className="py-2 pr-4">{item.model}</td>
                      <td className="py-2 pr-4">{item.days}</td>
                      <td className="py-2 pr-4">{item.events_total.toLocaleString('ru-RU')}</td>
                      <td className="py-2 pr-4">{item.avg_latency_ms} мс</td>
                      <td className="py-2 pr-4">{item.p95_latency_ms} мс</td>
                      <td className="py-2 pr-4">{item.min_battery_pct} %</td>
                      <td className="py-2">{item.errors_total}</td>
                    </tr>
                  ))}
                  {report.prosthetics.length === 0 && (
                    <tr>
                      <td colSpan={8} className="py-4 text-center text-gray-500">
                        За выбранный период данных нет — проверьте, отработал ли DAG в Airflow
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default ReportPage;
