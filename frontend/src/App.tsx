import { Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "./components/Layout";
import TranslatePage from "./pages/TranslatePage";
import AnalyzePage from "./pages/AnalyzePage";
import ReviewPage from "./pages/ReviewPage";
import ProjectsPage from "./pages/ProjectsPage";
import SettingsPage from "./pages/SettingsPage";
import WritePage from "./pages/WritePage";

function App() {
  return (
    <Routes>
      <Route path="/" element={<AppLayout />}>
        <Route index element={<Navigate to="/translate" replace />} />
        <Route path="translate" element={<TranslatePage />} />
        <Route path="analyze" element={<AnalyzePage />} />
        <Route path="write" element={<WritePage />} />
        <Route path="review" element={<ReviewPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/translate" replace />} />
    </Routes>
  );
}

export default App;
