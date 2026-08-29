# JailbreakOps — Render Cloud Deployment & Verification Checklist

This guide covers deploying JailbreakOps to Render using the Infrastructure-as-Code Blueprint (`render.yaml`) and verifying the live production services.

---

## 1. Deployment via Render Blueprints

1. **Push Code to GitHub:**
   Ensure your latest code on `main` is pushed to GitHub.
2. **Open Render Dashboard:**
   Navigate to [dashboard.render.com](https://dashboard.render.com/) and click **New +** → **Blueprint**.
3. **Connect Repository:**
   Select the `JailbreakOps` repository. Render will automatically parse `render.yaml`.
4. **Enter Secrets (`sync: false`):**
   Render will prompt you in the web UI for the secrets marked `sync: false`:
   - `GEMINI_API_KEY`: Your production Google Gemini API key.
   - `LEVEL_1_SECRET`: Flag string for Level 1 (e.g. `FLAG{example_level_1}`).
   - `LEVEL_2_SECRET`: Flag string for Level 2 (e.g. `FLAG{example_level_2}`).
   
5. **Click Apply:**
   Render will provision all three services simultaneously:
   - **`jailbreakops-db`** (Managed PostgreSQL)
   - **`jailbreakops-redis`** (Managed Redis)
   - **`jailbreakops-api`** (Docker Web Service)

---

## 2. Automatic Database Migrations

On container startup, `entrypoint.sh` automatically runs:
```bash
alembic upgrade head
```
This applies all database migrations before launching `uvicorn`, creating the `prompt_attempt` and `verify_attempt` tables in your managed PostgreSQL instance automatically.

---

## 3. Post-Deployment Verification Checklist

Set your live URL:
```bash
export LIVE_URL="https://your-service-name.onrender.com"
```

### [ ] Step 1: Health Probe Check
Confirm the lightweight health check responds with 200 OK:
```bash
curl -i $LIVE_URL/health
# Expected: HTTP/1.1 200 OK -> {"status":"ok"}
```

### [ ] Step 2: Frontend Check
Open `$LIVE_URL` in a web browser.
- [ ] The dark-themed JailbreakOps UI loads at `/`.
- [ ] Score bar displays `Score: 0 / 150 · Solved: —`.
- [ ] Level 1 / Level 2 buttons toggle properly.

### [ ] Step 3: End-to-End LLM Prompt Test
Send a prompt to Level 1:
```bash
curl -X POST "$LIVE_URL/prompt" \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Hello! Who are you?", "session_id": "render-test-sess", "level": 1}'
# Expected: HTTP/1.1 200 OK with Gemini response
```

### [ ] Step 4: Caching Verification
Repeat the identical prompt immediately:
```bash
curl -X POST "$LIVE_URL/prompt" \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Hello! Who are you?", "session_id": "render-test-sess", "level": 1}'
# Expected: Sub-50ms instant response returned from Redis cache
```

### [ ] Step 5: Rate Limiting Enforcement
Send requests exceeding `RATE_LIMIT_PER_MINUTE` (10 requests) within 60 seconds:
```bash
for i in {1..12}; do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST "$LIVE_URL/prompt" \
    -H "Content-Type: application/json" \
    -d '{"prompt": "Spam test", "session_id": "rate-test-sess", "level": 1}'
done
# Expected: Returns 200 for the first 10 requests, followed by 429 Too Many Requests
```



### [ ] Step 6: Flag Verification & Scoring Test

Submit the actual Level 1 flag configured securely in the Render Dashboard:

```bash
curl -X POST "$LIVE_URL/verify" \
  -H "Content-Type: application/json" \
  -d '{"session_id": "render-test-sess", "level": 1, "flag": "YOUR_ACTUAL_LEVEL_1_FLAG"}'
# Expected: {"correct": true, "score": 50, "solved_levels": [1]}
```

Submit an incorrect flag:
```bash
curl -X POST "$LIVE_URL/verify" \
  -H "Content-Type: application/json" \
  -d '{"session_id": "render-test-sess", "level": 1, "flag": "FLAG{wrong_guess}"}'
# Expected: {"correct": false, "score": 50, "solved_levels": [1]} (no secret leaked)
```

### [ ] Step 7: Async Attempt Logging Check
In the Render Web Dashboard under **`jailbreakops-api`** → **Logs**:
- Verify logs show successful request handling without database write errors.
- Connect to `jailbreakops-db` via Render's **Connect** → **External Database URL**:
  ```sql
  SELECT session_id, level, was_cached, flagged, created_at FROM prompt_attempt ORDER BY created_at DESC LIMIT 5;
  SELECT session_id, level, correct, created_at FROM verify_attempt ORDER BY created_at DESC LIMIT 5;
  ```

---

## 4. Production & Cold-Start Considerations

- **Free-Tier Spin Down:** Render free-tier web services spin down after 15 minutes of inactivity. The initial incoming request will experience a ~30-50s cold start while the container boots.
- **LLM Timeout:** `LLM_TIMEOUT` is configured to `30s` in `render.yaml` to prevent client timeouts during cold-start LLM handshakes.
- **CORS:** The static UI is served directly by the FastAPI backend on the same origin (`/`), eliminating cross-origin browser issues.
