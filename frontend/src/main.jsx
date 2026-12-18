import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import Login from './pages/Login.jsx';
import './styles/login.css';

function App() {
  if (window.location.pathname === '/login') {
    return <Login />;
  }

  return (
    <Login />
  );
}

const rootElement = document.getElementById('root');

if (rootElement) {
  createRoot(rootElement).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
