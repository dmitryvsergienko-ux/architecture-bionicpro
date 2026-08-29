import React from 'react';
import ReportPage from './components/ReportPage';

/**
 * Приложение не является OAuth-клиентом: вход и хранение токенов вынесены в Auth BFF,
 * поэтому здесь нет ни keycloak-js, ни провайдера с токенами.
 */
const App: React.FC = () => (
  <div className="App">
    <ReportPage />
  </div>
);

export default App;
