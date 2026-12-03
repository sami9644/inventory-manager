// Local practice PostgreSQL for development (PGlite: real PostgreSQL running inside Node).
// Data is kept in dev/pgdata/ so it survives restarts. Delete that folder to start fresh.
//   npm run db      → listens on 127.0.0.1:5433
import { fileURLToPath } from "node:url";
import { PGlite } from "@electric-sql/pglite";
import { pgcrypto } from "@electric-sql/pglite/contrib/pgcrypto";
import { PGLiteSocketServer } from "@electric-sql/pglite-socket";

const port = Number(process.env.DEV_DB_PORT || 5433);
const dataDir = fileURLToPath(new URL("./pgdata", import.meta.url));

const db = await PGlite.create(dataDir, { extensions: { pgcrypto } });
const server = new PGLiteSocketServer({ db, port, host: "127.0.0.1", maxConnections: 20 });
await server.start();

console.log(`Practice database running on 127.0.0.1:${port} (data in dev/pgdata). Press Ctrl+C to stop.`);

process.on("SIGINT", async () => {
  await server.stop();
  await db.close();
  process.exit(0);
});
