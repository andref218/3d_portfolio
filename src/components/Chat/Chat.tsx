"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import {
  askPortfolioAI,
  getBackendReadiness,
  retryBackendWarmup,
  startBackendWarmup,
  subscribeToBackendReadiness,
} from "../../lib/api";

import ChatInput from "./ChatInput";
import ChatMessages, { Message } from "./ChatMessages";

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const readiness = useSyncExternalStore(
    subscribeToBackendReadiness,
    getBackendReadiness,
    getBackendReadiness,
  );
  const isBackendReady = readiness.status === "ready";
  const backendError = readiness.status === "unavailable";

  useEffect(() => {
    // The app entry point already started this request. The coordinator makes
    // this safe if StrictMode or a later mount calls it again.
    void startBackendWarmup();
  }, []);

  async function handleSendMessage(question: string) {
    if (!question.trim() || isLoading) return;

    const userMessage: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: question,
    };

    setMessages((previous) => [...previous, userMessage]);

    setIsLoading(true);

    try {
      const answer = await askPortfolioAI(question);

      const assistantMessage: Message = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: answer,
      };

      setMessages((previous) => [...previous, assistantMessage]);
    } catch (error) {
      console.error(error);

      const assistantMessage: Message = {
        id: crypto.randomUUID(),
        role: "assistant",
        content:
          error instanceof Error
            ? error.message
            : "Sorry, something went wrong while contacting the Portfolio AI.",
      };

      setMessages((previous) => [...previous, assistantMessage]);
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="flex w-full flex-col items-center justify-center gap-6 px-4 py-8">
      <div
        className="flex h-[700px] w-full max-w-4xl flex-col overflow-hidden rounded-3xl border 
    border-zinc-800 bg-zinc-950 shadow-2xl"
      >
        {/* Header */}
        <div className="border-b border-zinc-800 px-6 py-5">
          <h2 className="text-lg font-semibold text-white">AI Assistant</h2>

          <p className="mt-1 text-sm text-zinc-400">
            Ask me anything about André, his projects, experience, skills or AI
            journey.
          </p>
          {!isBackendReady && !backendError && (
            <p className="mt-2 flex items-center gap-2 text-xs text-zinc-500">
              <span className="h-2 w-2 animate-pulse rounded-full bg-blue-500"></span>
              {readiness.status === "retrying"
                ? `Still waking up AI assistant... Attempt ${readiness.attempt} of ${readiness.maxAttempts}.`
                : readiness.status === "checking"
                  ? `Waking up AI assistant... Attempt ${readiness.attempt} of ${readiness.maxAttempts}.`
                  : "Waking up AI assistant... This may take a little while."}
            </p>
          )}

          {backendError && (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-red-400">
              <p>AI assistant is currently unavailable.</p>
              <button
                type="button"
                onClick={() => void retryBackendWarmup()}
                className="text-blue-400 underline underline-offset-2 transition hover:text-blue-300"
              >
                Try again
              </button>
            </div>
          )}
        </div>

        {/* Messages */}
        <ChatMessages messages={messages} isLoading={isLoading} />

        {/* Input */}
        <div className="border-t border-zinc-800 p-4">
          <ChatInput
            onSendMessage={handleSendMessage}
            isLoading={isLoading}
            isBackendReady={isBackendReady}
          />
        </div>
      </div>
    </div>
  );
}
