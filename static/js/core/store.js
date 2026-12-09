// Store: keeps the working copy of the mock data in the browser (localStorage),
// so a change made on one page (e.g. a stock-in) is visible on every other page.
// Only api.js should use Store; pages call Api instead.
(function () {
  "use strict";

  const PREFIX = window.APP_CONFIG.storagePrefix;
  const DATA_KEY = PREFIX + "data";
  const SESSION_KEY = PREFIX + "session";

  // Fallback for private windows / blocked storage: data lasts until the page closes.
  const memory = {};

  function read(key) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return key in memory ? memory[key] : null;
    }
  }

  function write(key, value) {
    memory[key] = value;
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (e) {
      /* storage unavailable: memory copy is used */
    }
  }

  function remove(key) {
    delete memory[key];
    try {
      localStorage.removeItem(key);
    } catch (e) {
      /* ignore */
    }
  }

  const clone = (value) => JSON.parse(JSON.stringify(value));

  function load() {
    const saved = read(DATA_KEY);
    if (saved && saved.version === window.MOCK_DATA.version) return saved;
    const fresh = clone(window.MOCK_DATA);
    write(DATA_KEY, fresh);
    return fresh;
  }

  let data = load();

  window.Store = {
    // Returns a copy, so callers can't change saved data by accident.
    getCollection(name) {
      return clone(data[name] || []);
    },
    saveCollection(name, items) {
      data[name] = clone(items);
      write(DATA_KEY, data);
    },

    getSession() {
      return read(SESSION_KEY);
    },
    setSession(session) {
      write(SESSION_KEY, session);
    },
    clearSession() {
      remove(SESSION_KEY);
    },

    // Restore the original mock data (handy during demos).
    reset() {
      remove(DATA_KEY);
      data = load();
    },
  };
})();
