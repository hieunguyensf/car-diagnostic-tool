import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  use: { baseURL: "http://127.0.0.1:8765" },
  webServer: {
    command:
      'export PATH="$HOME/.local/bin:$PATH"; cd .. && OBD2APP_MODE=sim OBD2APP_SIM_CLASS=ford_maverick_2024_hybrid OBD2APP_SIM_SCENARIO=dtc_p0420 OBD2APP_DATA_DIR=/tmp/obd2-e2e uv run uvicorn obd2app.main:app --host 127.0.0.1 --port 8765',
    url: "http://127.0.0.1:8765/api/health",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
