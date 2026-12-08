import base from "./playwright.config";

export default {
  ...base,
  testDir: "./e2e/deterministic",
  testMatch: "**/*.spec.ts",
};
