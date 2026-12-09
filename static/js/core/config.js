// Frontend settings.
// useMockApi: true  → pages use the mock data in mock-data.js (no backend needed).
// useMockApi: false → switch once the Flask API is ready (see api.js).
window.APP_CONFIG = Object.freeze({
  useMockApi: false,
  storagePrefix: "inventory-demo:",
});
