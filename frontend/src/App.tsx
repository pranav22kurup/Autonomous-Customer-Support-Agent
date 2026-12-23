import React from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { DashboardPage } from "./pages/DashboardPage";
import { TicketsPage } from "./pages/TicketsPage";
import { TicketDetailPage } from "./pages/TicketDetailPage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { AgentRunDetailPage } from "./pages/AgentRunDetailPage";

export const App: React.FC = () => (
  <BrowserRouter>
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/tickets" element={<TicketsPage />} />
        <Route path="/tickets/:ticketId" element={<TicketDetailPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/agent-runs/:runId" element={<AgentRunDetailPage />} />
      </Route>
    </Routes>
  </BrowserRouter>
);

export default App;
