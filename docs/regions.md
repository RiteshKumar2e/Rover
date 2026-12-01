# Deployment regions

Every service is created in one region and stays there. Its deploys, redeploys and rollbacks run
in that region; moving a service means creating a new service in the other region.

## How a region becomes deployable
Rover does not create cloud machines itself. A region is deployable while at least one **Rover
worker** serving it is online:

1. Run a worker host (a Linux VM with Docker) in the region, e.g. an Azure VM in `centralindia`.
2. Start the worker with the same `DATABASE_URL`/`TURSO_AUTH_TOKEN` and `REDIS_URL` as the API, plus
   `ROVER_REGION=centralindia`.
3. The worker consumes only the queue `rover:queue:centralindia` and writes a heartbeat
   (`rover:worker:centralindia:<host>`, 90 s TTL) every 30 s.
4. While the heartbeat exists, the region shows **Worker online** in the selector and accepts deploys.
   Without it, deploys are refused with "No Rover worker is online in …"; nothing is ever sent
   to another region.

A worker also refuses any job whose deployment belongs to a different region, and its runtime
sweep only touches services in its own region.

## Regions in the catalog
Seeded once; administrators edit them on **Settings → Administration → Manage regions**
(`/dashboard/admin/regions`), or via `PATCH /api/admin/regions/{id}`.

| ID | Region | City | Group |
|---|---|---|---|
| `centralindia` | Central India | Pune | India (recommended, default) |
| `westindia` | West India | Mumbai | India |
| `southindia` | South India | Chennai | India |
| `indiasouthcentral` | India South Central | Hyderabad | India |
| `southeastasia` | Southeast Asia | Singapore | Asia Pacific |
| `japaneast` | Japan East | Tokyo | Asia Pacific |
| `eastasia` | East Asia | Hong Kong | Asia Pacific |
| `westeurope` | West Europe | Amsterdam | Europe |
| `eastus` | East US | Virginia | North America |
| `local` | Local worker | This machine | Self-hosted |

`provider` / `provider_region_id` record where the admin runs the worker hosts (Azure region names
are pre-filled). They are informational: availability comes only from live workers. Check in
the Azure portal that your subscription can create VMs of the size you need in that region.

## Default selection (India first)
`GET /api/regions?country=XX` returns all regions with live status and a `default_region`:
1. recommended available region in the visitor's country (from the browser timezone; India otherwise),
2. any available region in that country,
3. the admin default, then the recommended region, then any available region,
4. `null` when nothing is deployable (the UI then blocks "Create and deploy").

## API
| Method | Path | |
|---|---|---|
| GET | `/api/regions?country=IN` | Regions + live availability + suggested default |
| GET | `/api/regions/{id}/availability` | Availability of one region |
| GET | `/api/admin/regions` | Admin view |
| PATCH | `/api/admin/regions/{id}` | `enabled`, `recommended`, `is_default`, `provider`, `provider_region_id` |

Services store `region`; each deployment stores the `region` it ran in (migration `0004`).

## Local development
The `local` region is served by a worker started without `ROVER_REGION` (default `local`).
It needs Redis reachable by both API and worker; with Docker Compose that is automatic.
