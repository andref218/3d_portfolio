import { createBackendReadiness } from "./backendReadiness.js";

/**
 * API client for communicating with the Portfolio AI backend.
 */

const API_URL = import.meta.env.VITE_API_URL;
const backendReadiness = createBackendReadiness({
  healthUrl: `${API_URL}/health`,
});

export const getBackendReadiness = backendReadiness.getSnapshot;
export const retryBackendWarmup = backendReadiness.retry;
export const startBackendWarmup = backendReadiness.start;
export const subscribeToBackendReadiness = backendReadiness.subscribe;

export interface ChatRequest {
  question: string;
}

export interface ChatResponse {
  answer: string;
}

export async function askPortfolioAI(question: string): Promise<string> {
  const response = await fetch(`${API_URL}/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      question,
    }),
  });

  if (response.status === 429) {
    throw new Error(
      "You've reached the limit of 20 questions per hour. Please try again later.",
    );
  }

  if (!response.ok) {
    throw new Error("Failed to get response from Portfolio AI.");
  }

  const data: ChatResponse = await response.json();

  return data.answer;
}
