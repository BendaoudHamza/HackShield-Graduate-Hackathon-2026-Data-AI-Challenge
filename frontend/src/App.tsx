import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/layout/AppShell";
import { ClaimWorkspaceLayout } from "./components/workspace/ClaimWorkspaceLayout";
import { ClaimsPage } from "./pages/ClaimsPage";
import { NewClaimPage } from "./pages/NewClaimPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SettingsPage } from "./pages/SettingsPage";
import { AIAnalysisTab } from "./pages/workspace/AIAnalysisTab";
import { DecisionReviewTab } from "./pages/workspace/DecisionReviewTab";
import { EvidencePolicyTab } from "./pages/workspace/EvidencePolicyTab";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/claims" element={<ClaimsPage />} />
            <Route path="/claims/new" element={<NewClaimPage />} />
            <Route path="/claims/:runId" element={<ClaimWorkspaceLayout />}>
              <Route index element={<Navigate to="details" replace />} />
              <Route path="details" element={<EvidencePolicyTab />} />
              <Route path="ai-analysis" element={<AIAnalysisTab />} />
              <Route path="decision" element={<DecisionReviewTab />} />
            </Route>
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
