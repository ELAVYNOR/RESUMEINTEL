import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import axios from 'axios'
import './index.css'
import App from './App.tsx'

// Sent on every request; the server rejects cross-site form posts without it.
axios.defaults.headers.common['X-Requested-With'] = 'resumeai'

const params = new URLSearchParams(window.location.search);
if (params.get("signed_in") === "1") {
  try {
    sessionStorage.setItem("resumeai_local_entered", "1");
  } catch {}
  window.history.replaceState(null, "", "/");
}
if (params.get("auth_error")) {
  try {
    sessionStorage.setItem("resumeai_open_signin", "1");
  } catch {}
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
