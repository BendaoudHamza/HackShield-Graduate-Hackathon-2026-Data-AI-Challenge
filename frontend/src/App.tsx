import { Link, Route, Routes } from "react-router-dom";
import { Header } from "./components/Header";
import ClaimDetail from "./pages/ClaimDetail";
import Dashboard from "./pages/Dashboard";
import Evaluation from "./pages/Evaluation";
import NewClaim from "./pages/NewClaim";

export default function App() {
  return (
    <div className="min-h-screen bg-panel">
      <Header />
      <main className="mx-auto max-w-[1376px] px-8 py-8">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/nouveau" element={<NewClaim />} />
          <Route path="/dossiers/:claimId" element={<ClaimDetail />} />
          <Route path="/evaluation" element={<Evaluation />} />
          <Route
            path="*"
            element={
              <p>
                Page introuvable. <Link to="/" className="text-primary underline">Retour aux dossiers</Link>
              </p>
            }
          />
        </Routes>
      </main>
      <footer className="mx-auto max-w-[1376px] px-8 pb-8 text-xs text-muted">
        VeriClaim — prototype d'aide à la décision. Toute décision reste validée par un gestionnaire AXA.
      </footer>
    </div>
  );
}
