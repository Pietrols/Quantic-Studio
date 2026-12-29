export default {
  testDir: "browser",
  outputDir: "test-results",
  webServer: {
    command: "python -m apps.solar",
    cwd: "../..",
    url: "http://127.0.0.1:8766/",
    timeout: 60000,
  },
  use: process.env.SOLAR_CHROMIUM
    ? { launchOptions: { executablePath: process.env.SOLAR_CHROMIUM } }
    : {},
};
