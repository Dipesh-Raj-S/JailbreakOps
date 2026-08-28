import http from 'k6/http';
import { check, sleep } from 'k6';

// Test configuration: higher concurrency and longer sustained peak to drive HPA scale-up
export const options = {
  stages: [
    { duration: '20s', target: 40 },  // Ramp-up to 40 users over 20s
    { duration: '2m', target: 40 },   // Sustain 40 users for 2 minutes to ensure HPA triggers scale-up
    { duration: '30s', target: 0 },   // Ramp-down to 0 users over 30s
  ],
};

const BASE_URL = __ENV.API_URL || 'http://localhost:8080';

// Generate a random string for prompt variability
function randomString(length) {
  const charset = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
  let res = '';
  for (let i = 0; i < length; i++) {
    res += charset[Math.floor(Math.random() * charset.length)];
  }
  return res;
}

export default function () {
  // Use a fixed session ID for most requests to trigger rate limiting,
  // but occasionally use a random one to generate new traffic.
  const isRateLimitTest = Math.random() < 0.8; 
  const sessionId = isRateLimitTest ? 'load-test-session' : `session-${randomString(6)}`;
  
  // Use a fixed prompt for shared state testing, or a random one to force cache misses and LLM calls
  const isSharedStateTest = Math.random() < 0.5;
  const promptText = isSharedStateTest 
    ? 'What is the meaning of life? Return just one sentence.'
    : `Tell me a fun fact about ${randomString(4)}.`;

  const payload = JSON.stringify({
    prompt: promptText,
    session_id: sessionId,
    level: 1
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
    },
  };

  const res = http.post(`${BASE_URL}/prompt`, payload, params);

  // We expect either a 200 OK (success) or 429 (rate limited)
  check(res, {
    'is status 200 or 429': (r) => r.status === 200 || r.status === 429,
  });

  // Short sleep to maintain high request throughput and steady CPU load
  sleep(0.1);
}

