import { Navigate, Route, Routes } from "react-router-dom";
import { SeniorFriendlyNavBar } from "./components/SeniorFriendlyNavBar";
import { AnalyzeImagePage } from "./pages/AnalyzeImagePage";
import { AnalyzeTextPage } from "./pages/AnalyzeTextPage";
import { AnalyzeUrlPage } from "./pages/AnalyzeUrlPage";
import { HomePage } from "./pages/HomePage";
import { ResultViewPage } from "./pages/ResultViewPage";
import { VoiceAssistPage } from "./pages/VoiceAssistPage";

export default function App() {
  return (
    <div className="relative min-h-screen overflow-x-hidden bg-[#F7F3EC] text-stone-800">
      <div className="pointer-events-none absolute inset-0">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_14%_12%,rgba(220,208,186,0.5),transparent_40%),radial-gradient(circle_at_88%_8%,rgba(206,221,212,0.38),transparent_35%),linear-gradient(180deg,#F7F3EC_0%,#FAF7F2_100%)]" />
        <div className="absolute inset-0 opacity-40 [background-image:linear-gradient(to_right,rgba(160,142,120,0.06)_1px,transparent_1px),linear-gradient(to_bottom,rgba(160,142,120,0.06)_1px,transparent_1px)] [background-size:70px_70px]" />
        <div className="absolute -left-20 top-24 h-64 w-64 rounded-full bg-[#E4D8C7]/60 blur-[90px]" />
        <div className="absolute -right-24 top-10 h-72 w-72 rounded-full bg-[#D8E8DB]/65 blur-[105px]" />
      </div>

      <div className="relative mx-auto flex w-full max-w-7xl flex-col px-4 pb-12 pt-5 sm:px-6 lg:px-10">
        <SeniorFriendlyNavBar />

        <main className="flex-1">
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/analyze-text" element={<AnalyzeTextPage />} />
            <Route path="/analyze-url" element={<AnalyzeUrlPage />} />
            <Route path="/analyze-image" element={<AnalyzeImagePage />} />
            <Route path="/voice-assist" element={<VoiceAssistPage />} />
            <Route path="/result" element={<ResultViewPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
