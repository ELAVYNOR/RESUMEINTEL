import { BrowserRouter } from "react-router-dom";
import { AppProvider } from "./context/AppContext";
import { ThemeProvider } from "./context/ThemeContext";
import { ToastProvider } from "./context/ToastContext";
import AuthGate from "./components/AuthGate";
import Dashboard from "./pages/Dashboard";

function App() {
  return (
    <BrowserRouter>
      <AuthGate>
        <ThemeProvider>
          <ToastProvider>
            <AppProvider>
              <Dashboard />
            </AppProvider>
          </ToastProvider>
        </ThemeProvider>
      </AuthGate>
    </BrowserRouter>
  );
}

export default App;
