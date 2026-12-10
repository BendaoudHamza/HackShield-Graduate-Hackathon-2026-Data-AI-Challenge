# VeriClaim frontend

From the repository root, run these commands with Node.js 22.12 or later.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open [the local app](http://127.0.0.1:5173). With both Supabase values blank, demo claims and files are stored in this browser. For shared persistence, apply [the migration](../supabase/migrations/202612100001_vericlaim_intake.sql) and [synthetic seed](../supabase/seed.sql), create an investigator account, and copy [.env.example](.env.example) to `.env.local` with your project URL and publishable key.

See [architecture and verification](docs/frontend-architecture.md) and [the Supabase and Python handoff](docs/integration-contracts.md).
