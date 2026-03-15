import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ResultCard } from "../components/ResultCard";
import { useI18n } from "../i18n";
import { analyzeText } from "../lib/api";
import { saveResult } from "../lib/resultStore";
import {
  createSpeechRecognition,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  speakText,
  stopSpeaking,
  type SpeechRecognitionController,
} from "../services/voice";
import type { WebAssistantResponse } from "../types";
import { buildFullSpokenResult, buildShortSpokenResult } from "../utils/buildSpokenResult";

type VoiceUiState = "idle" | "listening" | "processing" | "analyzing" | "done";

const MIC_PERMISSION_ERRORS = new Set(["not-allowed", "service-not-allowed", "audio-capture"]);

const stateStyles: Record<VoiceUiState, string> = {
  idle: "border-stone-300 bg-[#FFF8EE] text-stone-700",
  listening: "border-[#D27C56] bg-[#FFF0E8] text-[#8F453D]",
  processing: "border-[#D3B46E] bg-[#FFF7DF] text-[#8A6420]",
  analyzing: "border-[#6F8CA8] bg-[#EAF1F8] text-[#355571]",
  done: "border-[#6F947E] bg-[#EAF5EF] text-[#355B45]",
};

export function VoiceAssistPage() {
  const { t } = useI18n();
  const recognitionRef = useRef<SpeechRecognitionController | null>(null);
  const recognitionSupported = useMemo(() => isSpeechRecognitionSupported(), []);
  const synthesisSupported = useMemo(() => isSpeechSynthesisSupported(), []);

  const [isListening, setIsListening] = useState(false);
  const [isProcessingVoice, setIsProcessingVoice] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [interimTranscript, setInterimTranscript] = useState("");
  const [result, setResult] = useState<WebAssistantResponse | null>(null);
  const [error, setError] = useState("");
  const [hasStoppedRecording, setHasStoppedRecording] = useState(false);
  const [hasStoppedSpeaking, setHasStoppedSpeaking] = useState(false);
  const [lastSpokenText, setLastSpokenText] = useState("");

  const combinedTranscript = useMemo(
    () => `${transcript} ${interimTranscript}`.trim(),
    [interimTranscript, transcript],
  );

  const uiState: VoiceUiState = useMemo(() => {
    if (isAnalyzing) return "analyzing";
    if (isListening) return "listening";
    if (isProcessingVoice) return "processing";
    if (result) return "done";
    return "idle";
  }, [isAnalyzing, isListening, isProcessingVoice, result]);

  const statusText = useMemo(() => {
    if (isSpeaking) return t("voiceAssist.speaking");
    if (isAnalyzing) return t("voiceAssist.analyzing");
    if (isListening) return t("voiceAssist.listening");
    if (isProcessingVoice) return t("voiceAssist.processingVoice");
    if (result) return t("voiceAssist.analysisDone");
    if (combinedTranscript) return t("voiceAssist.voiceReady");
    if (hasStoppedRecording) return t("voiceAssist.recordingStopped");
    if (hasStoppedSpeaking) return t("voiceAssist.stoppedSpeaking");
    return t("voiceAssist.bigPrompt");
  }, [
    combinedTranscript,
    hasStoppedRecording,
    hasStoppedSpeaking,
    isAnalyzing,
    isListening,
    isProcessingVoice,
    isSpeaking,
    result,
    t,
  ]);

  function resolveRecognitionError(errorCode: string): string {
    if (MIC_PERMISSION_ERRORS.has(errorCode)) {
      return t("voiceAssist.micPermissionError");
    }
    if (errorCode === "no-speech") {
      return t("voiceAssist.emptyVoiceText");
    }
    return t("voiceAssist.micPermissionError");
  }

  useEffect(() => {
    if (!recognitionSupported) {
      return;
    }

    recognitionRef.current = createSpeechRecognition({
      lang: "zh-TW",
      interimResults: true,
      continuous: false,
      onStart: () => {
        setIsListening(true);
        setIsProcessingVoice(false);
        setHasStoppedRecording(false);
        setInterimTranscript("");
      },
      onInterimResult: (interim) => {
        setInterimTranscript(interim);
      },
      onFinalResult: (finalText) => {
        setTranscript(finalText);
      },
      onError: (errorCode) => {
        setIsListening(false);
        setIsProcessingVoice(false);
        setHasStoppedRecording(true);
        setInterimTranscript("");
        setError(resolveRecognitionError(errorCode));
      },
      onEnd: (finalText) => {
        setIsListening(false);
        setIsProcessingVoice(false);
        setHasStoppedRecording(true);
        setInterimTranscript("");
        if (finalText) {
          setTranscript(finalText);
        }
      },
    });

    return () => {
      recognitionRef.current?.abort();
      recognitionRef.current = null;
      stopSpeaking();
    };
  }, [recognitionSupported, t]);

  useEffect(() => {
    return () => {
      stopSpeaking();
    };
  }, []);

  function startRecording() {
    if (!recognitionRef.current) {
      return;
    }

    stopSpeaking();
    setIsSpeaking(false);
    setHasStoppedSpeaking(false);
    setError("");
    setResult(null);
    setTranscript("");
    setInterimTranscript("");
    setLastSpokenText("");
    setHasStoppedRecording(false);

    try {
      recognitionRef.current.start();
    } catch {
      setError(t("voiceAssist.micPermissionError"));
    }
  }

  function stopRecording() {
    if (!recognitionRef.current || !isListening) {
      return;
    }

    setIsProcessingVoice(true);
    try {
      recognitionRef.current.stop();
    } catch {
      setIsProcessingVoice(false);
      setError(t("voiceAssist.micPermissionError"));
    }
  }

  function resetRecording() {
    if (isListening) {
      stopRecording();
    }
    setTranscript("");
    setInterimTranscript("");
    setResult(null);
    setError("");
    setHasStoppedRecording(false);
  }

  function fillSampleTranscript() {
    if (isListening) {
      return;
    }
    setTranscript(t("voiceAssist.sampleVoiceText"));
    setInterimTranscript("");
    setError("");
    setResult(null);
    setHasStoppedRecording(true);
  }

  async function runAnalyze() {
    const payload = combinedTranscript.trim();
    if (!payload) {
      setError(t("voiceAssist.emptyVoiceText"));
      return;
    }

    setIsAnalyzing(true);
    setError("");
    setHasStoppedSpeaking(false);
    stopSpeaking();
    setIsSpeaking(false);

    try {
      const next = await analyzeText(payload);
      setResult(next);
      saveResult(next);
    } catch {
      setError(t("voiceAssist.apiConnectionError"));
    } finally {
      setIsAnalyzing(false);
    }
  }

  function speakResultText(text: string) {
    if (!result) {
      return;
    }
    if (!synthesisSupported) {
      setError(t("voiceAssist.synthesisUnsupported"));
      return;
    }

    const utterance = speakText(text, {
      lang: "zh-TW",
      rate: 0.9,
      pitch: 1.0,
      volume: 1.0,
      onStart: () => {
        setIsSpeaking(true);
        setHasStoppedSpeaking(false);
      },
      onEnd: () => {
        setIsSpeaking(false);
      },
      onError: () => {
        setIsSpeaking(false);
        setError(t("voiceAssist.synthesisUnsupported"));
      },
    });

    if (!utterance) {
      setError(t("voiceAssist.synthesisUnsupported"));
      return;
    }

    setLastSpokenText(text);
    setError("");
  }

  function speakShort() {
    if (!result) {
      return;
    }
    speakResultText(buildShortSpokenResult(result));
  }

  function speakFull() {
    if (!result) {
      return;
    }
    speakResultText(buildFullSpokenResult(result));
  }

  function replayLastResult() {
    if (!result) {
      return;
    }

    const text = lastSpokenText || buildFullSpokenResult(result);
    speakResultText(text);
  }

  function stopResultSpeech() {
    stopSpeaking();
    setIsSpeaking(false);
    setHasStoppedSpeaking(true);
  }

  return (
    <div className="space-y-8">
      <section className="rounded-3xl border border-stone-200 bg-white/85 p-7 shadow-[0_10px_30px_rgba(60,40,20,0.08)] sm:p-10">
        <h2 className="text-4xl font-bold tracking-tight text-stone-800 sm:text-5xl">{t("voiceAssist.pageTitle")}</h2>
        <p className="mt-4 max-w-4xl text-xl leading-relaxed text-stone-700">{t("voiceAssist.pageSubtitle")}</p>
      </section>

      {!recognitionSupported ? (
        <section className="rounded-3xl border border-[#E8C8AF] bg-[#FFF6EE] p-7 shadow-[0_10px_30px_rgba(80,55,35,0.08)] sm:p-9">
          <h3 className="text-3xl font-bold text-[#8F453D]">{t("voiceAssist.unsupportedTitle")}</h3>
          <p className="mt-4 text-xl leading-relaxed text-[#8F453D]">{t("voiceAssist.unsupportedSimple")}</p>
          <p className="mt-3 text-lg leading-relaxed text-stone-700">{t("voiceAssist.unsupportedBody")}</p>
          <Link
            to="/analyze-text"
            className="mt-6 inline-flex rounded-2xl border border-stone-300 bg-white px-7 py-4 text-xl font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
          >
            {t("voiceAssist.goToTextAnalyze")}
          </Link>
        </section>
      ) : (
        <section className="space-y-6 rounded-3xl border border-stone-200 bg-white/90 p-7 shadow-[0_14px_36px_rgba(60,40,20,0.10)] sm:p-10">
          <div className="space-y-3 text-center">
            <p className="text-3xl font-bold text-stone-800 sm:text-4xl">{t("voiceAssist.bigPrompt")}</p>
            <p className="text-xl leading-relaxed text-stone-600">{t("voiceAssist.helper")}</p>
          </div>

          <button
            type="button"
            onClick={isListening ? stopRecording : startRecording}
            className={[
              "mx-auto flex h-52 w-52 items-center justify-center rounded-full border-4 px-6 text-center text-3xl font-bold leading-tight shadow-[0_14px_30px_rgba(80,60,35,0.18)] transition",
              isListening
                ? "border-[#D27C56] bg-[#FFE8DC] text-[#8F453D] hover:bg-[#FFE1D1]"
                : "border-[#6C8A7A] bg-[#EAF5EE] text-[#355B45] hover:bg-[#DDF0E4]",
            ].join(" ")}
          >
            {isListening ? t("voiceAssist.stopRecording") : t("voiceAssist.startRecording")}
          </button>

          <div className={`rounded-2xl border px-6 py-4 text-center text-xl font-semibold ${stateStyles[uiState]}`}>{statusText}</div>

          <div className="flex flex-wrap justify-center gap-4">
            <button
              type="button"
              onClick={resetRecording}
              disabled={isAnalyzing}
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-xl font-semibold text-stone-700 transition hover:bg-[#F8F3EB] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {t("voiceAssist.retryRecording")}
            </button>
            <button
              type="button"
              onClick={fillSampleTranscript}
              disabled={isListening || isAnalyzing}
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-xl font-semibold text-stone-700 transition hover:bg-[#F8F3EB] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {t("voiceAssist.fillSample")}
            </button>
          </div>

          <section className="space-y-3 rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-8">
            <h3 className="text-2xl font-bold text-stone-800 sm:text-3xl">{t("voiceAssist.transcriptTitle")}</h3>
            <div className="min-h-[220px] rounded-2xl border border-stone-300 bg-white px-5 py-5 text-xl leading-relaxed text-stone-800">
              {combinedTranscript ? (
                <p className="whitespace-pre-wrap break-words">{combinedTranscript}</p>
              ) : (
                <p className="text-stone-500">{t("voiceAssist.transcriptPlaceholder")}</p>
              )}
            </div>

            <button
              type="button"
              onClick={runAnalyze}
              disabled={isListening || isProcessingVoice || isAnalyzing}
              className="w-full rounded-2xl border border-[#6F8CA8] bg-[#6F8CA8] px-7 py-5 text-2xl font-semibold text-white transition hover:bg-[#5C7893] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {isAnalyzing ? t("voiceAssist.analyzing") : t("voiceAssist.analyzeButton")}
            </button>
          </section>
        </section>
      )}

      {error ? <p className="rounded-2xl border border-[#E8BBB4] bg-[#FFF1EF] px-5 py-4 text-lg text-[#8F453D]">{error}</p> : null}

      {result ? (
        <section className="space-y-6 rounded-3xl border border-stone-200 bg-white/85 p-6 shadow-[0_10px_30px_rgba(60,40,20,0.08)] sm:p-8">
          <div className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
            <h3 className="text-3xl font-bold text-stone-800">{t("voiceAssist.readResult")}</h3>
            <div className="mt-4 grid gap-4 rounded-2xl bg-[#F5EFE6] p-4 text-lg text-stone-700 md:grid-cols-2">
              <p>
                <span className="font-semibold text-stone-800">{t("result.summary")}：</span>
                {result.summary || t("result.noSummary")}
              </p>
              <p>
                <span className="font-semibold text-stone-800">{t("result.riskLevel")}：</span>
                {t(`risk.${result.risk_level}`)}
              </p>
            </div>

            {synthesisSupported ? (
              <div className="mt-6 flex flex-wrap gap-4">
                <button
                  type="button"
                  onClick={speakShort}
                  className="rounded-2xl border border-[#6C8A7A] bg-[#6C8A7A] px-6 py-4 text-xl font-semibold text-white transition hover:bg-[#5D7D6D]"
                >
                  {t("voiceAssist.speakResultShort")}
                </button>
                <button
                  type="button"
                  onClick={speakFull}
                  className="rounded-2xl border border-[#6F8CA8] bg-[#6F8CA8] px-6 py-4 text-xl font-semibold text-white transition hover:bg-[#5C7893]"
                >
                  {t("voiceAssist.speakResultFull")}
                </button>
                <button
                  type="button"
                  onClick={replayLastResult}
                  className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-xl font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
                >
                  {t("voiceAssist.replayResult")}
                </button>
                <button
                  type="button"
                  onClick={stopResultSpeech}
                  className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-xl font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
                >
                  {t("voiceAssist.stopReading")}
                </button>
              </div>
            ) : (
              <p className="mt-5 rounded-2xl border border-[#E8C8AF] bg-[#FFF6EE] px-5 py-4 text-lg text-[#8F453D]">
                {t("voiceAssist.synthesisUnsupported")}
              </p>
            )}
          </div>

          <ResultCard result={result} />
        </section>
      ) : null}

      <section className="rounded-3xl border border-stone-200 bg-white/85 p-7 shadow-[0_10px_24px_rgba(60,40,20,0.06)]">
        <p className="text-xl leading-relaxed text-stone-700">{t("voiceAssist.supportiveHint")}</p>
      </section>
    </div>
  );
}

