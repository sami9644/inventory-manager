// Api: the single place pages get or change data.
//
// Every function returns a Promise, the same shape a fetch() call to Flask will
// return later. To integrate the real backend, replace the body of each function
// with a fetch() call; the pages that call Api don't need to change.
(function () {
  "use strict";

  // Small delay so the UI behaves like it's talking to a server.
  const simulateNetwork = (ms = 300) => new Promise((resolve) => setTimeout(resolve, ms));

  const DAY = 24 * 60 * 60 * 1000;

  // Never hand the password to the rest of the app.
  function toPublicUser(user) {
    const { password, ...rest } = user;
    return rest;
  }

  // Business rule: 0 = out of stock; at or below the minimum = low stock.
  function stockStatus(product) {
    if (product.stock <= 0) return "out";
    if (product.stock <= product.minStock) return "low";
    return "ok";
  }

  // Products with their category name and stock status (what a backend JOIN would return).
  function productsWithDetails() {
    const categoryName = Object.fromEntries(Store.getCollection("categories").map((c) => [c.id, c.name]));
    return Store.getCollection("products").map((p) => ({
      ...p,
      categoryName: categoryName[p.categoryId] || "Uncategorized",
      stockStatus: stockStatus(p),
    }));
  }

  // Transactions, newest first, with product and user details attached.
  function transactionsWithDetails() {
    const products = Object.fromEntries(Store.getCollection("products").map((p) => [p.id, p]));
    const users = Object.fromEntries(Store.getCollection("users").map((u) => [u.id, u]));
    return Store.getCollection("transactions")
      .map((t) => {
        const product = products[t.productId] || {};
        const user = users[t.userId] || {};
        return {
          ...t,
          productName: product.name || "Unknown product",
          productSku: product.sku || "",
          unit: product.unit || "unit",
          userName: user.fullName || "Unknown user",
        };
      })
      .sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
  }

  window.Api = {
    isMock: window.APP_CONFIG.useMockApi,

    // Later: POST /login (or a JSON auth endpoint) via fetch().
    async login(username, password) {
      await simulateNetwork();
      const name = username.trim().toLowerCase();
      const user = Store.getCollection("users").find((u) => u.username.toLowerCase() === name);

      // Employees have no password, so they always land here too.
      if (!user || !user.password || user.password !== password) {
        return { ok: false, error: "Incorrect username or password." };
      }
      if (user.status !== "active") {
        return { ok: false, error: "This account is deactivated. Please contact an administrator." };
      }
      if (user.role !== "admin") {
        return { ok: false, error: "Only administrators can sign in to the dashboard." };
      }

      const session = { user: toPublicUser(user), signedInAt: new Date().toISOString() };
      Store.setSession(session);
      return { ok: true, user: session.user };
    },

    // Later: GET /logout.
    async logout() {
      Store.clearSession();
      return { ok: true };
    },

    // Later: the backend's session tells us who is signed in.
    getCurrentUser() {
      const session = Store.getSession();
      return session ? session.user : null;
    },

    // Later: GET /api/dashboard?days=7
    // days = 1 means "today" (since midnight); otherwise the last N days.
    async getDashboard({ days = 7 } = {}) {
      await simulateNetwork(150);

      const products = productsWithDetails().filter((p) => p.status === "active");
      const transactions = transactionsWithDetails();

      const since = new Date();
      if (days === 1) since.setHours(0, 0, 0, 0);
      else since.setTime(Date.now() - days * DAY);
      const inPeriod = transactions.filter((t) => new Date(t.createdAt) >= since);

      const summarize = (type) => {
        const list = inPeriod.filter((t) => t.type === type);
        return { count: list.length, units: list.reduce((sum, t) => sum + t.quantity, 0) };
      };

      const urgency = { out: 0, low: 1 };
      const attention = products
        .filter((p) => p.stockStatus !== "ok")
        .sort((a, b) => urgency[a.stockStatus] - urgency[b.stockStatus] || a.stock / (a.minStock || 1) - b.stock / (b.minStock || 1));

      return {
        totals: {
          products: products.length,
          categories: Store.getCollection("categories").length,
          lowStock: products.filter((p) => p.stockStatus === "low").length,
          outOfStock: products.filter((p) => p.stockStatus === "out").length,
        },
        movement: {
          days,
          stockIn: summarize("STOCK_IN"),
          stockOut: summarize("STOCK_OUT"),
          adjustments: summarize("ADJUSTMENT"),
        },
        attention,
        recentActivity: transactions.slice(0, 8),
      };
    },
  };
})();
