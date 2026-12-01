// Central mock data: the ONLY place sample data is defined.
// Pages never read this directly; they go through Api (api.js), which reads the
// saved copy in Store (store.js). Bump `version` after editing this file so
// browsers drop their old saved copy and load the new data.
(function () {
  "use strict";

  const HOUR = 60 * 60 * 1000;
  const now = Date.now();
  // Dates are relative to the first time the demo is opened, so it never looks stale.
  const hoursAgo = (hours) => new Date(now - hours * HOUR).toISOString();

  // role: "admin"    → signs in to the web dashboard
  //       "employee" → uses the Telegram bot only (no password, cannot sign in here)
  // status: "active" | "inactive"
  const users = [
    {
      id: "u-001",
      fullName: "Abebe Kebede",
      username: "admin",
      password: "admin123", // mock only, never store real passwords in frontend code
      role: "admin",
      status: "active",
      telegram: { connected: true, handle: "@abebe_kebede" },
      createdAt: hoursAgo(24 * 320),
    },
    {
      id: "u-002",
      fullName: "Meron Tadesse",
      username: "meron",
      password: "meron123",
      role: "admin",
      status: "inactive",
      telegram: { connected: false, handle: null },
      createdAt: hoursAgo(24 * 298),
    },
    {
      id: "u-003",
      fullName: "Dawit Alemu",
      username: "dawit",
      role: "employee",
      status: "active",
      telegram: { connected: true, handle: "@dawit_store" },
      createdAt: hoursAgo(24 * 255),
    },
    {
      id: "u-004",
      fullName: "Selam Girma",
      username: "selam",
      role: "employee",
      status: "active",
      telegram: { connected: false, handle: null },
      createdAt: hoursAgo(24 * 12),
    },
    {
      id: "u-005",
      fullName: "Yonas Bekele",
      username: "yonas",
      role: "employee",
      status: "inactive",
      telegram: { connected: true, handle: "@yonas_b" },
      createdAt: hoursAgo(24 * 210),
    },
  ];

  const categories = [
    { id: "c-bev", name: "Beverages" },
    { id: "c-food", name: "Food & Grocery" },
    { id: "c-home", name: "Household" },
    { id: "c-care", name: "Personal Care" },
    { id: "c-stat", name: "Stationery" },
  ];

  // stock    = quantity on hand today (the single source of truth for every page)
  // minStock = low-stock threshold: at or below this, the product needs restocking
  // status   = "active" | "archived"
  const products = [
    { id: "p-001", sku: "BEV-001", name: "Sparkling Soda 500ml", categoryId: "c-bev", unit: "bottle", stock: 86, minStock: 40 },
    { id: "p-002", sku: "BEV-002", name: "Mineral Water 1L", categoryId: "c-bev", unit: "bottle", stock: 24, minStock: 50 },
    { id: "p-003", sku: "BEV-003", name: "Mango Juice 1L", categoryId: "c-bev", unit: "carton", stock: 0, minStock: 20 },
    { id: "p-004", sku: "BEV-004", name: "Ground Coffee 500g", categoryId: "c-bev", unit: "pack", stock: 35, minStock: 15 },
    { id: "p-005", sku: "FOD-001", name: "Teff Flour 5kg", categoryId: "c-food", unit: "bag", stock: 18, minStock: 10 },
    { id: "p-006", sku: "FOD-002", name: "Rice 5kg", categoryId: "c-food", unit: "bag", stock: 7, minStock: 12 },
    { id: "p-007", sku: "FOD-003", name: "Cooking Oil 3L", categoryId: "c-food", unit: "bottle", stock: 42, minStock: 20 },
    { id: "p-008", sku: "FOD-004", name: "Sugar 1kg", categoryId: "c-food", unit: "pack", stock: 0, minStock: 30 },
    { id: "p-009", sku: "FOD-005", name: "Pasta 500g", categoryId: "c-food", unit: "pack", stock: 130, minStock: 40 },
    { id: "p-010", sku: "HOM-001", name: "Laundry Detergent 1kg", categoryId: "c-home", unit: "pack", stock: 28, minStock: 15 },
    { id: "p-011", sku: "HOM-002", name: "Dish Soap 750ml", categoryId: "c-home", unit: "bottle", stock: 9, minStock: 12 },
    { id: "p-012", sku: "HOM-003", name: "Toilet Paper (10 rolls)", categoryId: "c-home", unit: "pack", stock: 54, minStock: 20 },
    { id: "p-013", sku: "CAR-001", name: "Bath Soap 150g", categoryId: "c-care", unit: "piece", stock: 160, minStock: 50 },
    { id: "p-014", sku: "CAR-002", name: "Toothpaste 120g", categoryId: "c-care", unit: "tube", stock: 14, minStock: 25 },
    { id: "p-015", sku: "CAR-003", name: "Shampoo 400ml", categoryId: "c-care", unit: "bottle", stock: 31, minStock: 15 },
    { id: "p-016", sku: "STA-001", name: "A4 Paper (500 sheets)", categoryId: "c-stat", unit: "ream", stock: 22, minStock: 10 },
    { id: "p-017", sku: "STA-002", name: "Ballpoint Pens (box of 50)", categoryId: "c-stat", unit: "box", stock: 3, minStock: 5 },
    { id: "p-018", sku: "STA-003", name: "Spiral Notebook A5", categoryId: "c-stat", unit: "piece", stock: 0, minStock: 0, status: "archived" },
  ].map((p, i) => ({ description: "", status: "active", createdAt: hoursAgo(24 * (200 - i * 5)), ...p }));

  // Stock history: [hours ago, type, product, quantity, user, note, reference]
  // quantity is always positive, except ADJUSTMENT where negative means stock removed.
  const movements = [
    [1.5, "STOCK_OUT", "p-001", 12, "u-003", "Sold to customer"],
    [3, "STOCK_OUT", "p-002", 18, "u-003", "Sold to customer"],
    [5, "STOCK_IN", "p-009", 60, "u-001", "Supplier delivery", "PO-1042"],
    [7, "ADJUSTMENT", "p-011", -2, "u-001", "Damaged bottles"],
    [22, "STOCK_OUT", "p-003", 15, "u-003", "Sold to customer"],
    [26, "STOCK_OUT", "p-014", 10, "u-003", "Sold to customer"],
    [28, "STOCK_IN", "p-007", 24, "u-001", "Supplier delivery", "PO-1041"],
    [30, "STOCK_OUT", "p-008", 20, "u-003", "Bulk order"],
    [50, "STOCK_OUT", "p-006", 8, "u-003", "Sold to customer"],
    [52, "STOCK_IN", "p-013", 100, "u-001", "Supplier delivery", "PO-1040"],
    [74, "STOCK_OUT", "p-012", 16, "u-003", "Sold to customer"],
    [76, "ADJUSTMENT", "p-005", 3, "u-001", "Stock count correction"],
    [98, "STOCK_OUT", "p-017", 7, "u-003", "Office supply order"],
    [100, "STOCK_IN", "p-001", 48, "u-001", "Supplier delivery", "PO-1039"],
    [124, "STOCK_OUT", "p-010", 6, "u-005", "Sold to customer"],
    [146, "STOCK_IN", "p-016", 20, "u-001", "Supplier delivery", "PO-1038"],
    [150, "STOCK_OUT", "p-015", 9, "u-005", "Sold to customer"],
    [170, "STOCK_OUT", "p-004", 5, "u-003", "Sold to customer"],
    [200, "STOCK_IN", "p-002", 30, "u-001", "Supplier delivery", "PO-1037"],
    [240, "STOCK_OUT", "p-009", 25, "u-005", "Bulk order"],
    [290, "STOCK_IN", "p-006", 12, "u-001", "Supplier delivery", "PO-1036"],
    [340, "STOCK_OUT", "p-013", 40, "u-003", "Bulk order"],
    [400, "STOCK_IN", "p-014", 18, "u-001", "Supplier delivery", "PO-1035"],
    [460, "ADJUSTMENT", "p-012", -4, "u-001", "Water damage"],
    [520, "STOCK_OUT", "p-011", 10, "u-005", "Sold to customer"],
    [600, "STOCK_IN", "p-008", 15, "u-001", "Supplier delivery", "PO-1034"],
    [650, "STOCK_OUT", "p-003", 12, "u-003", "Sold to customer"],
  ];

  // Turn the history into transactions with before/after balances that end
  // exactly at each product's current stock, so every page agrees.
  function buildTransactions() {
    const balance = {};
    products.forEach((p) => (balance[p.id] = p.stock));
    const roleOf = Object.fromEntries(users.map((u) => [u.id, u.role]));

    const newestFirst = [...movements].sort((a, b) => a[0] - b[0]);
    const count = newestFirst.length;

    return newestFirst.map(([hours, type, productId, qty, userId, note, reference], i) => {
      const delta = type === "STOCK_OUT" ? -qty : qty;
      const stockAfter = balance[productId];
      const stockBefore = stockAfter - delta;
      if (stockBefore < 0) throw new Error(`Mock data error: ${productId} would drop below zero.`);
      balance[productId] = stockBefore;

      return {
        id: "t-" + String(count - i).padStart(4, "0"),
        type, // "STOCK_IN" | "STOCK_OUT" | "ADJUSTMENT"
        productId,
        quantity: Math.abs(delta),
        delta,
        stockBefore,
        stockAfter,
        userId,
        source: roleOf[userId] === "admin" ? "web" : "telegram",
        note: note || "",
        reference: reference || "",
        createdAt: hoursAgo(hours),
      };
    });
  }

  window.MOCK_DATA = {
    version: 2,
    users,
    categories,
    products,
    transactions: buildTransactions(), // newest first
  };
})();
